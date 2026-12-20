"""Replay pinned Git objects without running repository build scripts."""

import io
import json
import subprocess
import sys
import tarfile
import traceback
from pathlib import Path

from cases import CASES

from reprova import engine
from reprova.domain import Case, digest
from reprova.trees import apply, hashes

ROOT = Path(".reprova/p2")
LOCK = Path(__file__).with_name("sources.json")
REPOS = dict(
    javascript="npm/node-semver",
    go="shopspring/decimal",
    python="python-semver/python-semver",
    java="stleary/JSON-java",
    typescript="date-fns/date-fns",
)


def testfile(lang, checks):
    roles = ["Primary", "Adjacent", "Control"]
    if len(checks) == (5 if lang == "typescript" else 4):
        roles.append("Preserve")
    if lang == "go":
        path = "proof_test.go"
        text = """package decimal
import "testing"
func valid(input,want string) bool { x,err:=NewFromString(input); return err==nil && x.String()==want }
func d(input string) Decimal { x,err:=NewFromString(input); if err!=nil {panic(err)};return x }
"""
        pattern = 'func %s(t *testing.T) { if !(%s) { t.Error("contract %s") } }\n'
        names = ["Test" + r for r in roles]
    elif lang == "java":
        path = "ProofTest.java"
        text = """import org.json.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
class ProofTest {
interface Op {Object run();}
static boolean rejects(Op f) {try {f.run();return false;} catch(JSONException ex){return true;}}
static boolean decodes(String a, String b) {try {return XML.unescape(a).equals(b);} catch(JSONException ex){return false;}}
"""
        pattern = '@Test void %s() { assertTrue(%s, "contract %s"); }\n'
        names = roles
    elif lang == "python":
        path = "test_proof.py"
        text = """from semver import Version as V
class Sub(V): pass
def raises(kind, fn):
    try: fn()
    except kind: return True
    return False
"""
        pattern = 'def %s():\n    assert %s, "contract %s"\n'
        if "same_hash" in checks[0]:
            text += "def same_hash(x,y): return hash(x)==hash(y)\n"
        if "lambda:" in checks[0]:
            pattern = 'def %s():\n    passed = %s\n    assert passed, "contract %s"\n'
        names = ["test_" + r for r in roles]
    else:
        ext = "ts" if lang == "typescript" else "js"
        path = "proof.test." + ext
        text = "const test=require('node:test'), assert=require('node:assert/strict');\n"
        if lang == "javascript":
            text += "const s=require('./index.js'), opt={includePrerelease:true};\n"
        else:
            text += checks[0] + "\n"
            checks = checks[1:]
        pattern = "test('%s',()=>assert.ok(%s,'contract %s'));\n"
        names = roles
    rows = []
    for name, role, expr in zip(names, roles, checks, strict=True):
        text += pattern % (name, expr, role)
        rows.append(
            dict(
                id=role.lower(),
                role="companion" if role == "Adjacent" else role.lower(),
                node=path + "::" + name,
                rule=expr,
                failure="contract " + role,
            )
        )
    if lang == "java":
        text += "}\n"
    return path, text.encode(), rows


def prepare(key):
    lang, num, ref, rule, checks = CASES[key]
    repo = REPOS[lang]
    folder = ROOT / repo.replace("/", "-")

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "core.autocrlf=false", "-C", str(folder), *args], timeout=90
        )

    lock = json.loads(LOCK.read_bytes())[key]
    fix = git("rev-parse", lock["fix"]).decode().strip()
    if not fix.startswith(ref):
        raise ValueError("Unexpected fix for " + key)
    base = git("rev-parse", fix + "^1").decode().strip()
    prefix = dict(python="src/semver/", java="src/main/java/", typescript="src/").get(lang, "")
    ext = dict(python=".py", java=".java", typescript=".ts", go=".go", javascript=".js")[lang]

    def accept(p):
        if not p.startswith(prefix) or not p.endswith(ext):
            return False
        if lang == "javascript":
            return p == "index.js" or p.split("/")[0] in (
                "classes",
                "functions",
                "internal",
                "ranges",
            )
        if lang == "go":
            return "/" not in p and not p.endswith("_test.go")
        return not p.endswith("/test.ts")

    paths = [p for p in git("diff", "--name-only", base, fix).decode().splitlines() if accept(p)]
    if not paths:
        raise ValueError("Empty production diff")
    with tarfile.open(
        fileobj=io.BytesIO(git("archive", base, *([prefix] if prefix else [])))
    ) as tar:
        files = {f.name: tar.extractfile(f).read() for f in tar if f.isfile() and accept(f.name)}
    if lang == "typescript":
        from ts_sources import select

        files, paths = select(files, paths, checks[0], git, fix)
    patch = git(
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--no-renames",
        "--abbrev=9" if lang == "typescript" else "--abbrev=7",
        base,
        fix,
        "--",
        *paths,
    )
    test, body, rows = testfile(lang, checks)
    if test in files:
        raise ValueError("Test path collision")
    files[test] = body
    after = apply(files, patch, paths)
    for p in paths:
        if after[p] != git("show", fix + ":" + p):
            raise ValueError("Patch does not recreate " + p)
    case = Case(
        id=key,
        language=lang,
        framework="node" if lang == "typescript" else None,
        issue=f"https://github.com/{repo}/issues/{num} {rule}",
        files=sorted(files),
        source=paths,
        import_root="src" if lang == "python" else ".",
        checks=rows,
        timeout=100,
        **({"typescript_strict": True} if key == "typescript-3730" else {}),
    )
    metadata = dict(
        repo=repo,
        issue=num,
        base=base,
        fix=fix,
        paths=paths,
        patch=digest(patch),
        files=hashes(files),
    )
    if lock != metadata:
        raise ValueError("Snapshot drift: " + key)
    return case, files, patch, metadata


def main(key):
    case, files, patch, meta = prepare(key)
    out = ROOT / key
    out.mkdir(exist_ok=True)
    (out / "metadata.json").write_text(json.dumps(meta))
    result = engine.run(case, files, patch=patch)
    (out / "run.json").write_text(json.dumps(result))
    print(
        key,
        result["run_id"],
        result["reproduction"],
        result["decision"],
        [(r["base"], r["candidate"]) for r in result["rows"]],
        flush=True,
    )
    expected = [("FAIL", "PASS"), ("FAIL", "PASS"), ("PASS", "PASS")]
    if (
        result["decision"] != "VERIFIED_FOR_SCOPE"
        or result["reproduction"] != "REPRODUCED"
        or [(r["base"], r["candidate"]) for r in result["rows"]] != expected
    ):
        raise ValueError("Unexpected verdict or check states")


if __name__ == "__main__":
    unknown = set(sys.argv[1:]) - set(CASES) - set(REPOS)
    if unknown:
        sys.exit(f"Unknown cases: {unknown}")
    failed = []
    for key in CASES:
        if len(sys.argv) > 1 and key not in sys.argv[1:] and key.split("-")[0] not in sys.argv[1:]:
            continue
        try:
            main(key)
        except Exception:
            traceback.print_exc()
            failed.append(key)
    if failed:
        sys.exit("Failed: " + str(failed))
