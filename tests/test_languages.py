"""Offline contracts, plus a real image matrix when REPROVA_TEST_LANGUAGES=1."""

import os
from pathlib import Path

import pytest

from reprova import engine
from reprova.domain import Blocked, Case, compile_checks
from reprova.runner import runtime, trial
from reprova.trees import apply, snapshot

EXAMPLES = Path(__file__).parents[1] / "docs/examples/languages"
MATRIX = [
    (lang, fw) for lang in ("javascript", "typescript") for fw in ("node", "jest", "vitest")
] + [("go", "go"), ("java", "junit")]
docker = pytest.mark.skipif(
    os.getenv("REPROVA_TEST_LANGUAGES") != "1", reason="requires native runner images"
)


def example(language, framework):
    root = EXAMPLES / language
    contract = Case.load(root / "case.json").model_dump(exclude_unset=True)
    c = Case.model_validate({**contract, "framework": framework})
    return root, c, snapshot(c, root)


@pytest.mark.parametrize("language,framework", MATRIX)
def test_contract(language, framework):
    root, c, files = example(language, framework)
    body, nodes = compile_checks(c)
    assert body and len(set(nodes.values())) == 3
    assert c.adapter.generated not in files
    assert all(node.startswith(c.adapter.generated + "::") for node in nodes.values())
    assert Case.model_validate(c.model_dump(exclude_unset=True)).runner_image == c.runner_image
    assert c.image == f"reprova-{c.adapter.image}:local"
    with pytest.raises(Blocked, match="Docker"):
        runtime(c, True)
    for variant in ("correct", "partial", "broken"):
        assert apply(files, (root / (variant + ".diff")).read_bytes(), c.source) != files


@pytest.mark.parametrize("language,framework", MATRIX)
def test_protects_test_sources(language, framework):
    _, case, _ = example(language, framework)
    contract = case.model_dump(exclude_unset=True)
    test = case.adapter.generated.replace("reprova_generated", "other").replace(
        "ReprovaGenerated", "Other"
    )
    with pytest.raises(ValueError, match="patch targets"):
        Case.model_validate({**contract, "source": [test], "files": [test]})
    with pytest.raises(ValueError, match="framework"):
        Case.model_validate({**contract, "framework": "pytest"})


def verify_examples(language, framework):
    root, case, files = example(language, framework)
    patch = (root / "correct.diff").read_bytes()
    result = engine.run(case, files, patch=patch)
    assert result["reproduction"] == "REPRODUCED" and result["decision"] == "VERIFIED_FOR_SCOPE", (
        result["rows"]
    )
    assert result["backend"]["framework"] == framework
    folder = engine.stored(result["run_id"])
    assert (folder / case.adapter.generated).is_file()
    body, nodes = compile_checks(case)

    def attempt(variant):
        tree = apply(files, (root / (variant + ".diff")).read_bytes(), case.source)
        tree[case.adapter.generated] = body
        return trial(case, tree, nodes, result["backend"])

    partial = attempt("partial")
    assert [partial[k]["status"] for k in ("fee", "zero", "other")] == ["PASS", "PASS", "FAIL"]
    with pytest.raises(Blocked, match="Collection or import failure"):
        attempt("broken")
    return result["run_id"]


@docker
@pytest.mark.parametrize("language,framework", MATRIX)
def test_docker_comparison(language, framework, tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path))
    run_id = verify_examples(language, framework)
    root, case, _ = example(language, framework)
    if framework == case.adapter.frameworks[0]:
        replay = engine.rerun(
            engine.stored(run_id), root, (root / "correct.diff").read_bytes(), False
        )
        assert replay["decision"] == "VERIFIED_FOR_SCOPE"


def supplied(language, framework):
    _, case, files = example(language, framework)
    if language == "go":
        path = "billing_test.go"
        source = """package billing
import "testing"
func TestFee(t *testing.T) { if Total(10,2)!=12 { t.Errorf("fee missing") } }
func TestZero(t *testing.T) { if Total(5,0)!=5 { t.Errorf("zero fee") } }
"""
    elif language == "java":
        path = "BillingTest.java"
        source = """import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.assertEquals;
class BillingTest {
    @Test void TestFee() { assertEquals(12, Billing.total(10,2), "fee missing"); }
    @Test void TestZero() { assertEquals(5, Billing.total(5,0)); }
}
"""
    else:
        path = "billing.test." + ("ts" if language == "typescript" else "js")
        source = 'import { test } from "node:test";\n' if framework == "node" else ""
        source += """import { strictEqual } from "node:assert";
import { total } from "./billing.js";
test("TestFee", () => strictEqual(total(10,2),12,"fee missing"));
test("TestZero", () => strictEqual(total(5,0),5));
"""
    files[path] = source.encode()
    c = Case.model_validate(
        {
            **case.model_dump(exclude_unset=True),
            "files": list(files),
            "checks": [
                dict(
                    id="fee",
                    node=path + "::TestFee",
                    rule="add fee",
                    role="primary",
                    failure="fee missing",
                ),
                dict(id="zero", node=path + "::TestZero", rule="zero charge", role="control"),
            ],
        }
    )
    return c, files


@docker
@pytest.mark.parametrize("language,framework", MATRIX)
def test_existing_tests(language, framework):
    c, files = supplied(language, framework)
    body, nodes = compile_checks(c)
    assert not body
    row = trial(c, files, nodes, runtime(c, False))
    assert row["fee"]["status"] == "FAIL" and row["zero"]["status"] == "PASS"


@pytest.mark.parametrize("language,framework", MATRIX)
def test_native_discovery_and_impact(language, framework):
    from reprova.impact import nearby
    from reprova.native_checks import signatures
    from reprova.trees import impact

    root, case, files = example(language, framework)
    targets = signatures(files, language)
    fn = targets[case.checks[0].call]
    fn.bind(10, 2)
    with pytest.raises(TypeError):
        fn.bind(10)
    updated = apply(files, (root / "correct.diff").read_bytes(), case.source)
    assert impact(files, updated)[0]["hunks"]
    registered, inventory = supplied(language, framework)
    test = registered.checks[0].node.split("::")[0]
    links, missing = nearby(inventory, ".", set(case.source), {test}, language)
    assert links[test] == [case.source[0], test] and not missing


def test_reject_mixed_framework_and_non_source_edits():
    _, case, _ = example("javascript", "node")
    raw = case.model_dump(exclude_unset=True)
    for forbidden in (
        "package.json",
        "src/__tests__/cart.js",
        "vitest.config.js",
        "jest.config.js",
        "reprova_generated.test.js",
        "worker.py",
    ):
        with pytest.raises(ValueError):
            Case.model_validate({**raw, "files": [forbidden], "source": [forbidden]})


def test_go_and_java_reject_non_scalar_calls():
    for language, fw in (("go", "go"), ("java", "junit")):
        _, case, _ = example(language, fw)
        case.checks[0].args = [{"x": 10}, 2]
        with pytest.raises(Blocked, match="non-scalar"):
            compile_checks(case)


@docker
@pytest.mark.parametrize("language,framework", MATRIX)
def test_runtime_exception_is_not_reproduction(language, framework):
    _, case, files = example(language, framework)
    source = case.source[0]
    if language == "go":
        files[source] = files[source].replace(b"return value", b'panic("unexpected")')
    else:
        error = (
            b'new RuntimeException("unexpected")'
            if language == "java"
            else b'new Error("unexpected")'
        )
        files[source] = files[source].replace(b"return value", b"throw " + error)
    test, nodes = compile_checks(case)
    files[case.adapter.generated] = test
    backend = runtime(case, False)
    with pytest.raises(Blocked, match="Collection or import failure"):
        trial(case, files, nodes, backend)
