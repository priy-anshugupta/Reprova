"""Compile reviewed positional calls into ordinary framework tests."""

import json
import math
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


def js_value(value, path):
    """Map JSON numbers to the one JS Number domain without losing integer identity."""
    if isinstance(value, dict):
        return {k: js_value(v, f"{path}.{k}") for k, v in value.items()}
    if isinstance(value, list):
        return [js_value(v, f"{path}[{i}]") for i, v in enumerate(value)]
    if type(value) is float:
        if not math.isfinite(value) or (value == 0 and math.copysign(1, value) < 0):
            raise ValueError(
                f"{path}: non-finite numbers and negative zero need a supplied JS test"
            )
        if value.is_integer():
            value = int(value)
    if type(value) is int and abs(value) > 2**53 - 1:
        raise ValueError(f"{path}: integer outside the JavaScript safe range. Use a supplied test.")
    return value


def literal(value, language):
    if language in ("java", "go") and (isinstance(value, (list, dict)) or value is None):
        raise Blocked("Use a supplied test for non-scalar Java or Go arguments")
    if language == "java" and type(value) is int and not -(2**31) <= value < 2**31:
        raise Blocked("Use a supplied Java test for large integer literals")
    if language == "go":
        if type(value) is int and not -(2**63) <= value < 2**63:
            raise Blocked("Use a supplied Go test outside the signed 64-bit integer range")
        if type(value) is float and value == 0 and math.copysign(1, value) < 0:
            return "math.Copysign(0, -1)"
        # Avoid untyped constants being silently rounded by a narrower parameter.
        if type(value) in (int, float):
            kind = "int" if type(value) is int else "float64"
            return f"{kind}({json.dumps(value, allow_nan=False)})"
    if language in ("javascript", "typescript"):
        value = js_value(value, "literal")
        # Object literals can treat "__proto__" as a prototype setter.
        if isinstance(value, (list, dict)):
            return "JSON.parse(" + json.dumps(json.dumps(value, allow_nan=False)) + ")"
        return json.dumps(value, allow_nan=False)
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


# Reject values that cannot round-trip faithfully (holes, undefined, dates,
# non-finite numbers, signed zero, etc.). The standalone exported test
# still works when no worker observation directory is present.
JS_EVIDENCE = """
import { writeFileSync } from "node:fs";
import { isDeepStrictEqual } from "node:util";
function rvRecord(name@STRING@, actual@VALUE@) {
  const encoded = JSON.stringify(actual, (_key, v) => {
    if (typeof v === "number" && Number.isInteger(v) && !Number.isSafeInteger(v))
      throw new TypeError("Reprova: unsafe integer result");
    return v;
  });
  if (encoded === undefined || !isDeepStrictEqual(actual, JSON.parse(encoded)))
    throw new TypeError("Reprova: result cannot round-trip through JSON");
  if (process.env.REPROVA_OBSERVATIONS)
    writeFileSync(process.env.REPROVA_OBSERVATIONS + "/" + name, encoded, {flag:"wx"});
}
"""


GO_EVIDENCE = """import ("testing"; "encoding/json"; "math"; "os"; "strconv"; "unicode/utf8")
func rvEncode(v any) string {
  switch x := v.(type) {
  case float64:
    if math.IsNaN(x) || math.IsInf(x,0) { panic("non-finite Go result") }
    return strconv.FormatFloat(x, 'e', -1, 64)
  case string:
    if !utf8.ValidString(x) { panic("invalid UTF-8 result") }
  case int, bool:
  default:
    panic("unsupported Go result type")
  }
  data, err := json.Marshal(v)
  if err != nil { panic(err) }
  return string(data)
}
func rvRecord(name, data string) {
  if dir := os.Getenv("REPROVA_OBSERVATIONS"); dir != "" {
    f, err := os.OpenFile(dir+"/"+name, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
    if err != nil { panic(err) }
    if _, err := f.WriteString(data); err != nil { panic(err) }
    if err := f.Close(); err != nil { panic(err) }
  }
}"""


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
        body = [f"package {package}", GO_EVIDENCE]
    elif kind == "java":
        body = [
            "import org.junit.jupiter.api.Test;",
            "import static org.junit.jupiter.api.Assertions.assertEquals;",
            "public class ReprovaGeneratedTest {",
            r"""  static void record(String name, Object value) throws java.io.IOException {
    String data = json(value);
    String dir = System.getenv("REPROVA_OBSERVATIONS");
    if (dir != null) java.nio.file.Files.writeString(java.nio.file.Path.of(dir, name),
        data, java.nio.file.StandardOpenOption.CREATE_NEW);
  }
  static String json(Object v) {
    if (v instanceof Integer || v instanceof Boolean ||
        (v instanceof Double && Double.isFinite((Double)v))) return String.valueOf(v);
    if (!(v instanceof String) ||
        !java.nio.charset.StandardCharsets.UTF_8.newEncoder().canEncode((String)v))
        throw new IllegalArgumentException("Unsupported Java result");
    StringBuilder b = new StringBuilder("\"");
    for (char c : v.toString().toCharArray()) b.append(String.format("\\u%04x", (int)c));
    return b.append('"').toString();
  }""",
        ]
    else:
        if framework == "node":
            body.append('import { test } from "node:test";')
        body.append('import { deepStrictEqual } from "node:assert";')
        ts = case.language == "typescript"
        body.append(
            JS_EVIDENCE.replace("@STRING@", ": string" if ts else "").replace(
                "@VALUE@", ": unknown" if ts else ""
            )
        )
    for c in calls:
        if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", c.call, re.ASCII):
            raise Blocked("Use a qualified function name")
        module, name = c.call.rsplit(".", 1)
        args = ", ".join(literal(x, case.language) for x in c.args)
        expected = literal(c.expected, case.language)
        if kind in ("go", "java") and c.role == "primary":
            literal(c.observed, case.language)
        test = "test_" + c.id
        if kind == "go":
            if module != package:
                raise Blocked("Generated Go checks require one root package")
            test = "TestReprova_" + c.id
            body.extend(
                [
                    f"func {test}(t *testing.T) {{",
                    f"  actual := rvEncode({name}({args}))",
                    f"  expected := rvEncode({expected})",
                    f'  rvRecord("{test}", actual)',
                    "  if actual != expected {",
                    '    t.Error("reprova: expected output")',
                    "  }",
                    "}",
                ]
            )
        elif kind == "java":
            body.extend(
                [
                    f"  @Test void {test}() throws java.io.IOException {{",
                    f"    Object actual = {c.call}({args});",
                    f"    Object expected = {expected};",
                    f'    record("{test}", actual);',
                    '    assertEquals(expected, actual, "reprova: expected output");',
                    "  }",
                ]
            )
        else:
            js_value(c.observed, c.id + ".observed")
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
                    f'  rvRecord("{test}", actual);',
                    '  deepStrictEqual(actual, expected, "reprova: expected output");',
                    "});",
                ]
            )
        nodes[c.id] = case.adapter.generated + "::" + test
    if kind == "java":
        body.append("}")
    return ("\n".join(body) + "\n").encode(), nodes
