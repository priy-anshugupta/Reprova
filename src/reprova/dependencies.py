"""Create local runner images from reviewed dependency manifests, outside verification."""

import json
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .domain import Blocked, canonical, digest
from .trees import hashes, materialize

MANAGERS = {
    "npm": ("package.json", "package-lock.json"),
    "go": ("go.mod", "go.sum"),
    "maven": ("pom.xml",),
    "gradle": ("gradle.lockfile",),
}


def coordinates(raw, manager):
    text = raw.decode("utf8")
    if manager == "gradle":
        values = [
            line.split("=", 1)[0].strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "empty="))
        ]
    else:
        if "<!DOCTYPE" in text:
            raise Blocked("Unsupported POM doctype")
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise Blocked("Invalid Maven POM") from exc
        for n in root.iter():
            n.tag = n.tag.split("}")[-1]
        if root.tag != "project" or any(
            root.find(k) is not None
            for k in ("parent", "profiles", "dependencyManagement", "modules", "repositories")
        ):
            raise Blocked(
                "Provide a flat POM with explicit versions and Maven Central dependencies"
            )
        values = []
        for dep in root.findall("dependencies/dependency"):
            if (
                dep.find("exclusions") is not None
                or dep.findtext("type", "jar") != "jar"
                or dep.find("classifier") is not None
            ):
                raise Blocked("Unsupported Maven dependency options")
            parts = [dep.findtext(k, "").strip() for k in ("groupId", "artifactId", "version")]
            if re.fullmatch(r"\$\{[\w.-]+\}", parts[-1]):
                parts[-1] = root.findtext("properties/" + parts[-1][2:-1], "").strip()
            values.append(":".join(parts))
    if not values or any(
        not re.fullmatch(r"[\w.-]+:[\w.-]+:[0-9][\w.-]*", x, re.ASCII) or "SNAPSHOT" in x.upper()
        for x in values
    ):
        raise Blocked("Expected fixed group:artifact:version coordinates")
    return sorted(set(values))


def recipe(manager, inputs, base):
    """Pass only the approved manifests or normalized Java coordinates to Docker."""
    if manager == "npm":
        lock = json.loads(inputs["package-lock.json"])
        manifest = json.loads(inputs["package.json"])
        if (
            not isinstance(lock, dict)
            or lock.get("lockfileVersion") not in (2, 3)
            or not isinstance(lock.get("packages"), dict)
        ):
            raise Blocked("Use an npm v2 or v3 lockfile")
        if not isinstance(manifest, dict) or manifest.get("workspaces"):
            raise Blocked("Prepare one npm package at a time")
        for key in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            group = manifest.get(key, {})
            if not isinstance(group, dict) or any(
                not isinstance(v, str) or not re.fullmatch(r"[\w.^~*|<>= -]+", v)
                for v in group.values()
            ):
                raise Blocked("Use npm registry versions only")
        for name, entry in lock["packages"].items():
            if name and (
                not isinstance(entry, dict)
                or not entry.get("integrity")
                or not isinstance(entry.get("resolved"), str)
                or not re.fullmatch(
                    r"https://registry\.npmjs\.org/[\w./@%+-]+", entry.get("resolved", "")
                )
            ):
                raise Blocked("npm requires integrity-pinned public registry tarballs")
        files = inputs
        stage = """FROM node:22-bookworm AS deps
WORKDIR /deps
COPY package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund && mkdir -p node_modules"""
        install = "COPY --from=deps /deps/node_modules /opt/project/node_modules"
    elif manager == "go":
        if re.search(rb"(?m)^\s*replace\b", inputs["go.mod"]):
            raise Blocked("Go module replacements are unsupported")
        files = inputs
        stage = f"""FROM {base} AS deps
USER root
WORKDIR /deps
COPY go.* ./
RUN cp go.sum /tmp/original && cp go.mod /tmp/module && mkdir -p /deps/mod && GOMODCACHE=/deps/mod GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org go mod download all && python -c "from pathlib import Path as P; assert P('go.sum').read_bytes()==P('/tmp/original').read_bytes() and P('go.mod').read_bytes()==P('/tmp/module').read_bytes()" && GOMODCACHE=/deps/mod go mod verify"""
        install = "COPY --from=deps /deps/mod /opt/go-modules\nENV GOMODCACHE=/opt/go-modules"
    elif manager == "maven":
        deps = []
        for value in coordinates(inputs["pom.xml"], manager):
            group, artifact, version = value.split(":")
            deps.append(
                f"<dependency><groupId>{group}</groupId><artifactId>{artifact}</artifactId><version>{version}</version></dependency>"
            )
        pom = (
            "<project><modelVersion>4.0.0</modelVersion><groupId>local</groupId><artifactId>reprova</artifactId><version>1</version><dependencies>"
            + "".join(deps)
            + "</dependencies></project>"
        )
        files = {"pom.xml": pom.encode()}
        stage = """FROM maven:3.9-eclipse-temurin-21 AS deps
WORKDIR /deps
COPY pom.xml ./
RUN mvn -B -ntp org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies -DoutputDirectory=/deps/jars"""
        install = "COPY --from=deps /deps/jars /opt/project/jars"
    else:
        values = coordinates(inputs["gradle.lockfile"], manager)
        build = "repositories { mavenCentral() }\nconfigurations { libraries { transitive = false } }\ndependencies {\n"
        build += "".join(f"    libraries '{x}'\n" for x in values)
        build += "}\ntasks.register('collectJars', Copy) { from configurations.libraries; into 'jars' }\n"
        files = {"build.gradle": build.encode()}
        stage = """FROM gradle:8.14-jdk21 AS deps
WORKDIR /home/gradle
COPY build.gradle ./
RUN gradle --no-daemon --max-workers=2 collectJars"""
        install = "COPY --from=deps /home/gradle/jars /opt/project/jars"
    return files, f"{stage}\nFROM {base}\n{install}\n"


def plan(case, files):
    matches = [key for key, names in MANAGERS.items() if set(names) <= files.keys()]
    if len(matches) != 1:
        raise Blocked("Declare exactly one supported dependency manifest set in files")
    manager = matches[0]
    inputs = {name: files[name] for name in MANAGERS[manager]}
    base = f"reprova-{case.adapter.image}:local"
    context, dockerfile = recipe(manager, inputs, base)
    key = digest(canonical([manager, hashes(inputs), dockerfile, hashes(context)]))
    label = "org.reprova.dependencies=" + key
    context = {**context, "Dockerfile": (dockerfile + f"LABEL {label}\n").encode()}
    return dict(
        manager=manager, inputs=hashes(inputs), key=key, image="reprova-deps:" + key[:24], base=base
    ), context


def prepare(case, files, build):
    spec, context = plan(case, files)
    if build:
        with tempfile.TemporaryDirectory(prefix="reprova-deps-") as tmp:
            materialize(Path(tmp), context)
            import sys

            subprocess.run(
                ["docker", "build", "--tag", spec["image"], "."],
                cwd=tmp,
                timeout=900,
                check=True,
                stdout=sys.stderr,
            )
        spec["image_id"] = subprocess.check_output(
            ["docker", "image", "inspect", spec["image"], "--format", "{{.Id}}"],
            timeout=20,
            text=True,
        ).strip()
    return spec


def check_profile(case, files, backend):
    if not any(
        p in case.files for p in ("gradle.lockfile", "pom.xml", "package-lock.json")
    ) and not ("go.sum" in case.files and "go.mod" in case.files and files["go.sum"].strip()):
        return
    spec, _ = plan(case, files)
    actual = subprocess.check_output(
        [
            "docker",
            "image",
            "inspect",
            backend["image"],
            "--format",
            '{{index .Config.Labels "org.reprova.dependencies"}}',
        ],
        text=True,
        timeout=20,
    ).strip()
    if actual != spec["key"]:
        raise Blocked(
            "Dependency snapshot changed. Build and select the matching image with reprova prepare"
        )
    backend["dependencies"] = spec["key"]
