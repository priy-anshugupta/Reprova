"""Produce offline illustrations of unstable evidence and a preservation-only review."""

from pathlib import Path

from reprova import engine
from reprova.demo import fixture
from reprova.domain import Case, Check


def generate():
    case = Case(
        id="unstable",
        issue="Synthetic check for an unstable result. The runtime hostname changes between fresh containers.",
        files=["source.py"],
        source=["source.py"],
        checks=[
            Check(
                id="host",
                role="primary",
                call="source.host",
                args=[],
                rule="Return a stable worker name",
                expected="constant",
                observed="different",
            ),
            Check(
                id="control",
                role="control",
                call="source.constant",
                args=[],
                rule="Return the same control on every run",
                expected=1,
            ),
        ],
    )
    unstable = engine.run(
        case,
        {
            "source.py": b"import socket\ndef host(): return socket.gethostname()\ndef constant(): return 1\n"
        },
    )
    if unstable["rows"][0]["base"] != "FLAKY" or unstable["decision"] != "INCONCLUSIVE":
        raise ValueError("Expected varying host names")
    case, files, patches = fixture("coupons")
    case.id = "unknown-intent"
    case.issue = "Only preservation was requested. How should repeated coupons affect the total?"
    case.checks = [c for c in case.checks if c.role in ("control", "preserve")]
    review = engine.run(case, files, patch=patches["correct"])
    if review["decision"] != "NO_REGRESSION_OBSERVED":
        raise ValueError("Unknown intent cannot certify a fix")
    for r in [unstable, review]:
        (Path("docs/examples") / (r["case"] + ".html")).write_text(
            engine.render(r), encoding="utf8"
        )
        print(r["run_id"], r["decision"])


if __name__ == "__main__":
    generate()
