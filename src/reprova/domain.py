"""Validated case format. Cases contain data and exact test identifiers, never shell commands."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from .adapters import ADAPTERS


class Blocked(Exception):
    """Evidence cannot be trusted or a prerequisite is missing."""


def canonical(value) -> bytes:
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_json(data):
    """Reject ambiguous contracts, including duplicate keys at any depth."""

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key!r}")
            result[key] = value
        return result

    try:
        value = json.loads(data, object_pairs_hook=unique)
        canonical(value)  # Also rejects infinities, including overflow from 1e999.
    except RecursionError as exc:
        raise ValueError("JSON nesting exceeds the supported depth") from exc
    return value


def safe(name: str) -> str:
    parts = name.split("/")
    if not all(
        re.fullmatch(r"[A-Za-z0-9_][\w.-]*", p)
        and not p.endswith(".")
        and not PurePosixPath(p).is_absolute()
        and not re.fullmatch(r"(?i)(con|aux|nul|prn|com\d|lpt\d)(\..*)?", p)
        for p in parts
    ):
        raise ValueError(f"Unsupported relative file name {name!r}")
    return name


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Check(Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,59}$")
    role: Literal["primary", "companion", "control", "preserve"]
    rule: str = Field(min_length=3, max_length=500)
    property_id: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    node: str | None = None
    failure: str | None = None
    call: str | None = Field(default=None, pattern=r"^[a-zA-Z_]\w*(\.[a-zA-Z_]\w*)+$")
    args: list[JsonValue] = Field(default_factory=list)
    kwargs: dict[str, JsonValue] = Field(default_factory=dict)
    # Absent in the frozen alpha-1 check schema. Keep the original identity
    # when no explicit order policy is supplied.
    input_order: Literal["canonical", "preserve"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    expected: JsonValue = None
    observed: JsonValue = None

    @model_validator(mode="after")
    def complete(self):
        if bool(self.node) == bool(self.call):
            raise ValueError(f"{self.id}: choose call or node")
        if self.node:
            safe(self.node.split("::")[0])
            if "::" not in self.node:
                raise ValueError("Supply an exact test ID")
            if self.role != "control" and not (self.failure or "").strip():
                raise ValueError("Specify an assertion failure substring for supplied nodes")
            if self.model_fields_set & {"expected", "observed", "args", "kwargs", "input_order"}:
                raise ValueError("A test node defines its own inputs and assertions")
        else:
            if self.failure is not None or "expected" not in self.model_fields_set:
                raise ValueError("A call needs an expected JSON value")
            if self.role == "primary" and (
                "observed" not in self.model_fields_set
                or canonical(self.observed) == canonical(self.expected)
            ):
                raise ValueError("NEEDS_INFO: what different result was actually observed?")
        return self

    def arguments(self, language):
        values = dict(args=self.args, kwargs=self.kwargs)
        if language == "python" and self.input_order != "preserve":
            return json.loads(canonical(values))
        return values


class Case(Strict):
    language: Literal["python", "typescript", "javascript", "go", "java"] = "python"
    framework: str | None = None
    typescript_strict: bool = False

    @property
    def adapter(self):
        return ADAPTERS[self.language]

    @property
    def test_framework(self):
        return self.framework or self.adapter.frameworks[0]

    @property
    def runner_image(self):
        return self.image

    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    issue: str = Field(min_length=5, max_length=16000)
    repo_path: str = "."
    proposal: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    proposal_kind: Literal["model", "rule", "history"] = "model"
    approved: bool = False
    base_sha: str = Field(default="snapshot", pattern=r"^(snapshot|[a-f0-9]{40})$")
    files: list[str] = Field(min_length=1, max_length=5000)
    source: list[str] = Field(min_length=1, max_length=5000)
    import_root: str = "."
    checks: list[Check] = Field(min_length=2, max_length=200)
    timeout: int = Field(default=45, ge=3, le=180)
    image: str = Field(
        default_factory=lambda data: (
            f"reprova-{ADAPTERS[data.get('language', 'python')].image}:local"
        ),
        pattern=r"^[a-z0-9][a-z0-9./:@_-]{0,240}$",
    )

    @model_validator(mode="after")
    def validate_inputs(self):
        for path in self.files:
            safe(path)
        self.adapter.validate(self)
        for i, check in enumerate(self.checks):
            if check.input_order and self.language != "python":
                raise ValueError("input_order is only for Python calls")
            if self.adapter.image == "node" and check.call:
                from .native_checks import js_value

                fields = {
                    key: js_value(getattr(check, key), f"{check.id}.{key}")
                    for key in ("args", "expected", "observed")
                    if key in check.model_fields_set
                }
                updated = check.model_copy(update=fields)
                if updated.role == "primary" and canonical(updated.observed) == canonical(
                    updated.expected
                ):
                    raise ValueError("JavaScript observed and expected values must differ")
                self.checks[i] = updated
        if self.typescript_strict and self.language != "typescript":
            raise ValueError("typescript_strict requires a TypeScript case")
        if self.import_root != ".":
            safe(self.import_root)
        if len({p.lower() for p in self.files}) != len(self.files) or not set(self.source) <= set(
            self.files
        ):
            raise ValueError("Check file names for duplicates and unregistered source")
        nodes = [c.node for c in self.checks if c.node]
        if len(set(nodes)) != len(nodes) or len({c.id for c in self.checks}) != len(self.checks):
            raise ValueError("Duplicate check ID or test node")
        if any(n.split("::")[0] not in set(self.files) - set(self.source) for n in nodes):
            raise ValueError("Declare node files as immutable test files")
        if sum(c.role == "primary" for c in self.checks) > 1 or not any(
            c.role == "control" for c in self.checks
        ):
            raise ValueError("At most one primary and at least one known good control required")
        if not any(c.role in ("primary", "preserve") for c in self.checks):
            raise ValueError("NEEDS_INFO: declare a primary symptom or a preservation rule")
        return self

    def validate_order(self):
        if self.language == "python":
            for c in self.checks:
                if (
                    c.call
                    and not c.input_order
                    and json.dumps(c.arguments("python"))
                    != json.dumps(dict(args=c.args, kwargs=c.kwargs))
                ):
                    raise ValueError(
                        f"{c.id}: Python would reorder your input keys. Set input_order to "
                        "'preserve' for supplied order or 'canonical' for sorted keys."
                    )

    @property
    def preservation(self):
        return not any(c.role == "primary" for c in self.checks)

    @classmethod
    def decode(cls, data: bytes, *, toml=False):
        if len(data) > 512000:
            raise ValueError("Case too large")
        return cls.model_validate(
            tomllib.loads(data.decode("utf-8-sig")) if toml else parse_json(data)
        )

    @classmethod
    def load(cls, path: Path):
        with path.open("rb") as stream:
            return cls.decode(stream.read(512001), toml=path.suffix == ".toml")


GENERATED = ADAPTERS["python"].generated

# Keep this helper self-contained so a single exported regression test runs with pytest.
_EQUALITY = """def _reprova_equal(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(
            _reprova_equal(a, e) for a, e in zip(actual, expected)
        )
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            _reprova_equal(actual[key], value) for key, value in expected.items()
        )
{float_check}    return actual == expected

"""

_FLOAT_CHECK = """    if isinstance(expected, float):
        return actual.hex() == expected.hex()
"""


def _has_float(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return any(_has_float(v) for v in value)
    return type(value) is float


def compile_checks(case: Case) -> tuple[bytes, dict[str, str]]:
    """Compile reviewed JSON values into standalone pytest, without executing model text."""
    if case.language != "python":
        from .native_checks import generate

        return generate(case)
    nodes = {}
    # Keep generated bytes stable for older non-float checks. Signed zeros
    # must compare the same way as in the recorded symptom and seal.
    float_check = _FLOAT_CHECK if any(_has_float(c.expected) for c in case.checks) else ""
    body = [_EQUALITY.format(float_check=float_check)] if any(c.call for c in case.checks) else []
    for check in case.checks:
        if check.node:
            nodes[check.id] = check.node
            continue
        module, fn = check.call.rsplit(".", 1)
        if any(not t.isidentifier() or t.startswith("__") for t in check.call.split(".")):
            raise ValueError("Invalid public target")
        inputs = check.arguments("python")
        args, kwargs = inputs["args"], inputs["kwargs"]
        expected = json.loads(canonical(check.expected))
        body.extend(
            [
                f"def test_{check.id}():",
                f"    from {module} import {fn} as target",
                f"    actual = target(*{args!r}, **{kwargs!r})",
                f"    expected = {expected!r}",
                "    assert _reprova_equal(actual, expected), 'reprova: expected output'",
                "",
                "",
            ]
        )
        nodes[check.id] = f"{GENERATED}::test_{check.id}"
    source = "\n".join(body).encode()
    compile(source, GENERATED, "exec")
    return source, nodes
