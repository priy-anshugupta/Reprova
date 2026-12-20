import os
from pathlib import Path

import pytest

from reprova import dependencies, draft, engine, intake, syntax
from reprova.analysis import strength
from reprova.domain import Blocked, Case, Check
from reprova.native_checks import signatures
from reprova.trees import apply, snapshot

EXAMPLES = Path(__file__).parents[1] / "docs/examples"
LANGUAGES = ["typescript", "javascript", "java", "go"]


def load(group, name):
    root = EXAMPLES / group / name
    case = Case.load(root / "case.json")
    return case, snapshot(case, root), (root / "correct.diff").read_bytes()


@pytest.mark.parametrize("language", LANGUAGES)
def test_parser_mutations_and_evidence(language):
    case, files, patch = load("languages", language)
    path = case.source[0]
    raw = apply(files, patch, case.source)[path] + b"// + ignored < \n"
    [(info, body)] = syntax.mutants(path, raw)
    assert info["operator"] == "+" and body == raw.replace(b"value + fee", b"value - fee")
    result = draft.context({path: raw}, case.checks[0].call + " fee", adaptive=True)
    assert (
        result["roles_covered"] == ["operation"]
        and result["snippets"][0]["provider"] == "local_ast"
    )


@pytest.mark.parametrize("manager", list(dependencies.MANAGERS))
def test_manifest_only_profile(manager):
    case, files, _ = load("dependencies", manager)
    spec, context = dependencies.plan(case, files)
    assert set(context).isdisjoint(case.source)
    assert spec["manager"] == manager and spec["key"].encode() in context["Dockerfile"]
    assert dependencies.prepare(case, files, False) == spec
    files[case.source[0]] += b"\n"
    assert dependencies.plan(case, files)[0]["key"] == spec["key"]
    files[next(iter(spec["inputs"]))] += b"\n"
    assert dependencies.plan(case, files)[0]["key"] != spec["key"]


@pytest.mark.parametrize(
    "invalid", [b"x:y:1.0-SNAPSHOT=default", b"x:y:latest.release=test", b"x:y:1+ =runtime", b"bad"]
)
def test_gradle_requires_pinned_coordinates(invalid):
    with pytest.raises(Blocked):
        dependencies.coordinates(invalid, "gradle")


def test_profile_is_bound_to_exact_files(monkeypatch):
    c, f, _ = load("dependencies", "go")
    spec, _ = dependencies.plan(c, f)
    monkeypatch.setattr(dependencies.subprocess, "check_output", lambda *a, **kw: spec["key"])
    backend = {"image": "sha256:test"}
    dependencies.check_profile(c, f, backend)
    assert backend["dependencies"] == spec["key"]
    with pytest.raises(Blocked, match="snapshot"):
        dependencies.check_profile(c, {**f, "go.sum": f["go.sum"] + b"\n"}, backend)
    with pytest.raises(Blocked, match="replacement"):
        dependencies.plan(c, {**f, "go.mod": f["go.mod"] + b"replace foo => ./foo\n"})


def test_registry_and_context():
    c, f, _ = load("dependencies", "npm")
    context = draft.context(f, "total fee")
    assert context["excluded_manifests"] == ["package-lock.json", "package.json"]
    assert {s["path"] for s in context["snippets"]} == {"billing.js"}
    with pytest.raises(Blocked, match="registry"):
        dependencies.plan(
            c,
            {
                **f,
                "package-lock.json": f["package-lock.json"].replace(
                    b"registry.npmjs.org", b"invalid.local"
                ),
            },
        )


def test_tree_sitter_skips_comments_and_overloaded_targets():
    f = {"a.ts": b"// export function ghost(x) {}\nexport const sum=(a:number,b:number)=>a+b"}
    assert list(signatures(f, "typescript")) == ["a.sum"]
    f = {
        "Helpers.java": b"class Helpers { public static int f(int x){return x;} public static int f(){return 0;} }"
    }
    assert signatures(f, "java") == {}
    with pytest.raises(Blocked, match="mutation"):
        list(syntax.mutants("src.ts", b"let x = (3 +"))


def test_grounded_numbers():
    c = Check(
        id="one", role="primary", rule="sum fields", call="a.sum", args=[7], expected=1, observed=3
    )
    with pytest.raises(ValueError, match="Input"):
        draft.validate_grounding([c], "17 returned 3")
    with pytest.raises(ValueError, match="observed"):
        draft.validate_grounding([c], "7 returned 13")
    draft.validate_grounding([c], "7 returned 3")


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="requires Docker")
def test_import_preflight():
    result = intake.probe({"billing.py": b"def total(x): return x\n"}, "reprova-runner:local")
    assert result["kind"] == "docker"


@pytest.mark.skipif(os.getenv("REPROVA_TEST_LANGUAGES") != "1", reason="requires native runners")
@pytest.mark.parametrize("language", LANGUAGES)
def test_mutation_end_to_end(language):
    case, files, patch = load("languages", language)
    result = strength(case, files, patch, False, 3)
    assert result["killed"] == result["eligible"] == 1 and result["unresolved"] == 0


@pytest.mark.skipif(
    os.getenv("REPROVA_TEST_DEPENDENCIES") != "1", reason="requires prepared images"
)
@pytest.mark.parametrize("manager", list(dependencies.MANAGERS))
def test_dependency_runtime(manager, monkeypatch, tmp_path):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path))
    case, files, patch = load("dependencies", manager)
    spec = dependencies.prepare(case, files, False)
    case.image = spec["image"]
    result = engine.run(case, files, patch=patch)
    assert result["decision"] == "VERIFIED_FOR_SCOPE"
    assert result["backend"]["dependencies"] == spec["key"]


def test_changed_worker_is_blocked():
    from reprova.runner import trial

    case, files, _ = load("languages", "java")
    with pytest.raises(Blocked, match="Worker changed"):
        trial(case, files, {}, {"worker": "stale"})


def test_repeated_search_matches_reference():
    from rank_bm25 import BM25Okapi

    files = {f"src/{i}.py": ("price " * i + "billing " * (14 - i)).encode() for i in range(15)}
    names = sorted(files)
    docs = [draft.terms(name + " " + files[name].decode()) for name in names]
    query = "billing price price price unrelated"
    reference = BM25Okapi(docs + [["__padding__"]] * (len(docs) + 1))
    scores = reference.get_scores(draft.terms(query))
    ranked = sorted(range(len(names)), key=lambda i: (-scores[i], i))
    assert draft.lexical(files, query) == [(names[i], 1, 1) for i in ranked[:10]]


def test_maven_properties_and_invalid_versions():
    pom = b"""<project><properties><lib.version>1.2</lib.version></properties>
    <dependencies><dependency><groupId>example</groupId><artifactId>lib</artifactId>
    <version>${lib.version}</version></dependency></dependencies></project>"""
    assert dependencies.coordinates(pom, "maven") == ["example:lib:1.2"]
    for invalid in (
        pom.replace(b"1.2", b"LATEST"),
        pom.replace(b"1.2", b"1.2-SNAPSHOT"),
        b"<project>",
    ):
        with pytest.raises(Blocked):
            dependencies.coordinates(invalid, "maven")


def test_doctor_detects_wrong_profile(monkeypatch):
    from reprova import cli

    monkeypatch.setattr(cli, "runtime", lambda *args: {"image": "sha256:demo"})
    monkeypatch.setattr(dependencies.subprocess, "check_output", lambda *a, **kw: "stale")
    with pytest.raises(Blocked, match="Dependency snapshot"):
        cli.doctor(False, True, EXAMPLES / "dependencies/npm/case.json")


@pytest.mark.parametrize(
    "payload",
    [
        "{",
        "[]",
        '{"exit":false,"errors":[],"events":[]}',
        '{"exit":1,"errors":[],"events":[{"node":"x","phase":"call","outcome":"failed"}]}',
    ],
)
def test_malformed_reports_block(payload):
    from reprova.runner import parse_report

    with pytest.raises(Blocked, match="Malformed"):
        parse_report(payload)


def test_java_string_concatenation_preserves_numeric_sites():
    case, files, patch = load("dependencies", "gradle")
    path = case.source[0]
    raw = apply(files, patch, case.source)[path]
    [(info, body)] = syntax.mutants(path, raw)
    assert info["operator"] == "+" and body == raw.replace(b")+fee", b")-fee")


@pytest.mark.parametrize(
    ("message", "hint"),
    [
        ("No such image: test", "Missing runner"),
        ("failed to connect to the Docker API", "Docker engine"),
    ],
)
def test_docker_inspection_diagnosis(monkeypatch, message, hint):
    from subprocess import CompletedProcess

    from reprova import runner

    case, _, _ = load("languages", "java")
    monkeypatch.setattr(
        runner.subprocess, "run", lambda *a, **kw: CompletedProcess([], 1, "", message)
    )
    with pytest.raises(Blocked, match=hint):
        runner.runtime(case, False)
