"""Standalone Docker worker. Only standard library imports are available here."""

import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path("/tmp/project")
OBSERVATIONS = Path("/tmp/reprova-observations")
REQUEST = json.loads(Path("/case/request.json").read_bytes())
FRAMEWORK = REQUEST["framework"]
NODES = set(REQUEST["nodes"])
TESTS = sorted({n.split("::")[0] for n in NODES})
FILES = REQUEST["files"]


def command(args, allowed=(0,), cwd=ROOT):
    with open("/tmp/output.log", "wb") as log:
        process = subprocess.run(
            args, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        )
    output = Path("/tmp/output.log")
    if output.stat().st_size > 2_000_000:
        raise ValueError("Tool output limit exceeded")
    text = output.read_text(errors="replace")
    if process.returncode not in allowed:
        raise ValueError(f"{Path(args[0]).name} failed ({process.returncode}): {text[-450:]}")
    return process.returncode, text


def java():
    jar = "/usr/share/java/junit-platform-console-standalone.jar"
    deps = sorted(Path("/opt/project/jars").glob("*.jar"))
    classpath = ":".join(map(str, deps))
    command(
        [
            "javac",
            "-J-Xmx256m",
            "-proc:none",
            "-encoding",
            "UTF-8",
            "-d",
            "/tmp/classes",
            "-cp",
            jar + (":" + classpath if deps else ""),
            *(f for f in FILES if f.endswith(".java")),
        ]
    )
    classes = {}
    for path in TESTS:
        match = re.search(r"(?m)^\s*package\s+([\w.]+)\s*;", (ROOT / path).read_text())
        classes[(match[1] + "." if match else "") + Path(path).stem] = path
    selects = []
    for node in sorted(NODES):
        path, method = node.split("::")
        cls = next(k for k, v in classes.items() if v == path)
        selects.extend(["--select-method", cls + "#" + method])
    code, _ = command(
        [
            "java",
            "-Xmx256m",
            "-jar",
            jar,
            "--class-path",
            "/tmp/classes" + (":" + classpath if deps else ""),
            "--disable-ansi-colors",
            "--include-engine",
            "junit-jupiter",
            "--reports-dir=/tmp/reports",
            "--fail-if-no-tests",
            *selects,
        ],
        (0, 1),
    )
    xml = ET.parse("/tmp/reports/TEST-junit-jupiter.xml")
    rows = []
    for item in xml.iter("testcase"):
        node = classes[item.attrib["classname"]] + "::" + item.attrib["name"].removesuffix("()")
        failure = item.find("failure")
        if item.find("skipped") is not None or item.find("error") is not None:
            raise ValueError("JUnit skipped a test or reported an exception")
        if failure is not None and failure.get("type") not in (
            "org.opentest4j.AssertionFailedError",
            "java.lang.AssertionError",
            "org.opentest4j.MultipleFailuresError",
        ):
            raise ValueError("JUnit non-assertion failure")
        rows.append((node, None if failure is None else failure.get("message", "")))
    return code, rows


def golang():
    if Path("/opt/go-cache").exists():
        shutil.copytree("/opt/go-cache", "/tmp/cache")
    os.environ["GOCACHE"] = "/tmp/cache"
    if "go.mod" not in FILES:
        (ROOT / "go.mod").write_text("module reprova.local/example\n\ngo 1.22\n")
    rows = []
    failed = 0
    for parent in sorted({Path(path).parent for path in TESTS}):
        tests = {}
        for node in NODES:
            path, name = node.split("::")
            if Path(path).parent != parent:
                continue
            if not re.search(
                r"(?m)^func\s+" + re.escape(name) + r"\s*\(", (ROOT / path).read_text()
            ):
                raise ValueError("Go test missing from registered file")
            tests[name] = node
        pattern = "^(" + "|".join(map(re.escape, sorted(tests))) + ")$"
        code, text = command(
            ["go", "test", "-json", "-count=1", "-vet=off", "-run", pattern, "."],
            (0, 1),
            ROOT / parent,
        )
        failed |= code
        output = {k: "" for k in tests}
        for line in text.splitlines():
            data = json.loads(line)
            name = data.get("Test")
            if name not in tests:
                continue
            action = data["Action"]
            if action == "output":
                output[name] += data["Output"]
            if action == "pass":
                rows.append((tests[name], None))
            elif action == "fail":
                path = Path(tests[name].split("::")[0])
                message = output[name]
                if "panic:" in message or "fatal error:" in message:
                    raise ValueError("Go test panicked")
                match = re.search(r"(?m)^\s*" + re.escape(path.name) + r":\d+: (.+)$", message)
                if not match:
                    raise ValueError("Go failure has no matching test diagnostic")
                rows.append((tests[name], match[1]))
            elif action == "skip":
                raise ValueError("Skipped Go test")
        if code and not any(
            event.get("Action") == "fail" and event.get("Test") in tests
            for event in map(json.loads, text.splitlines())
        ):
            raise ValueError("Go build or setup failed: " + text[-350:])
    return failed, rows


NODE_REPORTER = """
export default async function* report(source) {
  for await (const {type, data} of source) {
    if (!['test:pass','test:fail'].includes(type)) continue;
    const error = data.details?.error?.cause ?? data.details?.error;
    yield JSON.stringify({file:data.file,name:data.name,failed:type==='test:fail',
      skipped:!!(data.skip||data.todo),code:error?.code,message:error?.message})+'\\n';
  }
}
"""


def node():
    modules = Path("/opt/reprova/node_modules")
    Path("/tmp/node_modules").symlink_to(modules, target_is_directory=True)
    binaries = modules / ".bin"
    extra = Path("/opt/project/node_modules")
    if extra.is_dir():
        (ROOT / "node_modules").symlink_to(extra, target_is_directory=True)
    files = [p for p in FILES if p not in ("package.json", "package-lock.json")]
    paths = {p: p for p in TESTS}
    cwd = ROOT
    if REQUEST["language"] == "typescript" or FRAMEWORK == "jest":
        types = {"vitest": "node,vitest/globals", "jest": "node,jest", "node": "node"}[FRAMEWORK]
        args = [
            str(binaries / "tsc"),
            "--target",
            "ES2022",
            "--module",
            "commonjs",
            "--skipLibCheck",
            "--types",
            types,
            "--allowJs",
            "--esModuleInterop",
            "--rootDir",
            ".",
            "--outDir",
            "/tmp/built",
        ]
        if REQUEST.get("typescript_strict"):
            args.append("--strict")
        if REQUEST["language"] == "javascript":
            args.append("--noCheck")
        if FRAMEWORK == "vitest":
            args.append("--noEmit")
        command(args + files)
        if FRAMEWORK != "vitest":
            cwd = Path("/tmp/built")
            if extra.is_dir():
                (cwd / "node_modules").symlink_to(extra, target_is_directory=True)
            paths = {re.sub(r"\.ts$", ".js", p): p for p in TESTS}

    def identify(path, name):
        rel = Path(path).relative_to(cwd).as_posix()
        return paths[rel] + "::" + name

    rows = []
    if FRAMEWORK == "node":
        Path("/tmp/report.mjs").write_text(NODE_REPORTER)
        code, text = command(
            ["node", "--test", "--test-concurrency=1", "--test-reporter=/tmp/report.mjs", *paths],
            (0, 1),
            cwd,
        )
        for line in text.splitlines():
            record = json.loads(line)
            node_id = identify(record["file"], record["name"])
            if record["skipped"] or (record["failed"] and record.get("code") != "ERR_ASSERTION"):
                raise ValueError(
                    "Node test skipped or crashed: " + str(record.get("message", ""))[:240]
                )
            rows.append((node_id, record["message"] if record["failed"] else None))
        return code, rows
    report = "/tmp/results.json"
    if FRAMEWORK == "jest":
        config = json.dumps({"rootDir": str(cwd), "transform": {}, "testEnvironment": "node"})
        args = [
            "--config",
            config,
            "--runInBand",
            "--no-cache",
            "--json",
            "--outputFile",
            report,
            "--runTestsByPath",
        ]
    else:
        args = [
            "run",
            "--globals",
            "--maxWorkers=1",
            "--no-file-parallelism",
            "--reporter=json",
            "--outputFile",
            report,
        ]
    code, text = command([str(binaries / FRAMEWORK), *args, *paths], (0, 1), cwd)
    if not Path(report).is_file():
        raise ValueError("No test report: " + text[-350:])
    data = json.loads(Path(report).read_bytes())
    if (
        data.get("numRuntimeErrorTestSuites")
        or data.get("numPendingTests")
        or data.get("numTodoTests")
    ):
        raise ValueError("Test collection failed or tests were skipped")
    for suite in data["testResults"]:
        if not suite["assertionResults"]:
            raise ValueError("No assertions: " + suite.get("message", "")[:350])
        for test in suite["assertionResults"]:
            node_id = identify(suite["name"], test["fullName"].strip())
            failure = None
            if test["status"] == "failed":
                failure = "\n".join(test["failureMessages"])
                if not re.match(
                    r"(?:AssertionError\b|assert\.\w+\(|(?:Error: )?expect\(|reprova: expected output)",
                    failure,
                ):
                    raise ValueError("Non-assertion failure: " + failure[:240])
            elif test["status"] != "passed":
                raise ValueError("Test was not executed")
            rows.append((node_id, failure))
    return code, rows


def run():
    ROOT.mkdir()
    OBSERVATIONS.mkdir()
    os.environ["REPROVA_OBSERVATIONS"] = str(OBSERVATIONS)
    for path in FILES:
        dst = ROOT / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path("/case") / path, dst)
    code, rows = {"go": golang, "junit": java, "node": node, "vitest": node, "jest": node}[
        FRAMEWORK
    ]()
    if len(rows) != len(NODES) or {name for name, _ in rows} != NODES:
        raise ValueError(f"Expected exact test inventory, received {[n for n, _ in rows][:10]}")
    events = []
    for name, failure in rows:
        events.append(dict(node=name, phase="setup", outcome="passed"))
        event = dict(node=name, phase="call", outcome="passed")
        if failure is not None:
            path = name.split("::")[0]
            event.update(
                outcome="failed", exception="AssertionError", test_file=path, error=failure[:2000]
            )
        if name in REQUEST["expected"]:
            # Never recover values from a framework's formatted assertion string.
            record = OBSERVATIONS / name.split("::")[1]
            if record.is_symlink() or not record.is_file() or record.stat().st_size > 65536:
                raise ValueError("Missing or oversized observation for " + name)
            event.update(actual=json.loads(record.read_bytes()), expected=REQUEST["expected"][name])
            if failure is not None:
                event["error"] = "reprova: expected output"
        events.append(event)
        events.append(dict(node=name, phase="teardown", outcome="passed"))
    return dict(exit=code, events=events, errors=[])


if __name__ == "__main__":
    try:
        result = run()
    except Exception as exc:
        result = dict(exit=2, events=[], errors=[f"{type(exc).__name__}: {str(exc)[:600]}"])
    print("REPROVA_RESULT=" + json.dumps(result, allow_nan=False))
