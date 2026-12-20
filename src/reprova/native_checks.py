"""Compile reviewed positional calls into ordinary framework tests."""

import json
import re
from inspect import Parameter, Signature

from .domain import Blocked


def signatures(files, language):
    from .syntax import declarations

    targets = {}
    ambiguous = set()
    for path, raw in files.items():
        for target, count in declarations(path, raw):
            if target in targets:
                ambiguous.add(target)
            targets[target] = Signature(
                [Parameter(f"arg{i}", Parameter.POSITIONAL_ONLY) for i in range(count)]
            )
    return {k: v for k, v in targets.items() if k not in ambiguous}


def literal(value, language):
    if language in ("java", "go") and (isinstance(value, (list, dict)) or value is None):
        raise Blocked("Use a supplied test for non-scalar Java or Go arguments")
    if language == "java" and isinstance(value, int) and not -(2**31) <= value < 2**31:
        raise Blocked("Use a supplied Java test for large integer literals")
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def generate(case):
    nodes = {c.id: c.node for c in case.checks if c.node}
    calls = [c for c in case.checks if c.call]
    if not calls:
        return b"", nodes
    kind = case.adapter.image
    framework = case.test_framework
    body = []
    if kind == "go":
        package = calls[0].call.split(".")[0]
        body = [f"package {package}", 'import ("testing"; "encoding/json")']
    elif kind == "java":
        body = [
            "import org.junit.jupiter.api.Test;",
            "import static org.junit.jupiter.api.Assertions.assertEquals;",
            "public class ReprovaGeneratedTest {",
            r"""  static String json(Object v) {
    if (v instanceof Number || v instanceof Boolean || v == null) return String.valueOf(v);
    StringBuilder b = new StringBuilder("\"");
    for (char c : v.toString().toCharArray()) b.append(String.format("\\u%04x", (int)c));
    return b.append('"').toString();
  }""",
        ]
    else:
        if framework == "node":
            body.append('import { test } from "node:test";')
        body.append('import { deepStrictEqual } from "node:assert";')
    for c in calls:
        if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", c.call, re.ASCII):
            raise Blocked("Use a qualified function name")
        module, name = c.call.rsplit(".", 1)
        args = ", ".join(literal(x, case.language) for x in c.args)
        expected = literal(c.expected, case.language)
        test = "test_" + c.id
        if kind == "go":
            if module != package:
                raise Blocked("Generated Go checks require one root package")
            test = "TestReprova_" + c.id
            body.extend(
                [
                    f"func {test}(t *testing.T) {{",
                    f"  actual := {name}({args})",
                    f"  expected := {expected}",
                    "  if actual != expected {",
                    "    data, err := json.Marshal([]any{actual, expected})",
                    "    if err != nil { panic(err) }",
                    '    t.Errorf("reprova: expected output %s", data)',
                    "  }",
                    "}",
                ]
            )
        elif kind == "java":
            body.extend(
                [
                    f"  @Test void {test}() {{",
                    f"    var actual = {c.call}({args});",
                    f"    var expected = {expected};",
                    '    assertEquals(expected, actual, () -> "reprova: expected output [" + json(actual) + "," + json(expected) + "]");',
                    "  }",
                ]
            )
        else:
            candidates = [p for p in case.source if p.rsplit(".", 1)[0] == module.replace(".", "/")]
            if len(candidates) != 1:
                raise Blocked("A JavaScript call needs one matching registered source module")
            path = candidates[0]
            if path.endswith(".ts"):
                path = path[:-3]
            body.extend(
                [
                    f'import {{ {name} as fn_{c.id} }} from "./{path}";',
                    f'test("{test}", async () => {{',
                    f"  const actual = await fn_{c.id}({args});",
                    f"  const expected = {expected};",
                    '  deepStrictEqual(actual, expected, "reprova: expected output " + JSON.stringify([actual, expected]));',
                    "});",
                ]
            )
        nodes[c.id] = case.adapter.generated + "::" + test
    if kind == "java":
        body.append("}")
    return ("\n".join(body) + "\n").encode(), nodes
