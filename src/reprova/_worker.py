"""Copied into each worker. No dependencies on the coordinator package."""

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path.cwd().resolve()
request = json.loads((ROOT / "request.json").read_text(encoding="utf-8"))
sys.path[:0] = [str(ROOT / request["import_root"]), str(ROOT)]
events = []
errors = []


def json_value(value):
    """Avoid turning tuples into lists or integer keys into strings in failure evidence."""
    if type(value) is list:
        return all(json_value(v) for v in value)
    if type(value) is dict:
        return all(type(k) is str and json_value(v) for k, v in value.items())
    return value is None or type(value) in (bool, int, float, str)


class Capture:
    def pytest_collectreport(self, report):
        if report.failed:
            errors.append(str(report.longrepr)[-700:])

    def pytest_runtest_makereport(self, item, call):
        event = {"node": item.nodeid, "phase": call.when, "duration": round(call.duration, 6)}
        if call.excinfo:
            exc = call.excinfo
            event["exception"] = exc.typename
            event["error"] = str(exc.value)[:600]
            frame = exc.traceback[-1]
            path = Path(str(frame.path)).resolve()
            event["where"] = f"{path.name}:{frame.lineno + 1}"
            event["test_file"] = (
                path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else "<external>"
            )
            if call.when == "call" and item.nodeid.startswith("test_reprova_generated.py::"):
                for name in ("actual", "expected"):
                    if name in frame.frame.f_locals:
                        value = frame.frame.f_locals[name]
                        try:
                            if len(json.dumps(value, allow_nan=False)) <= 2048 and json_value(
                                value
                            ):
                                event[name] = value
                        except (TypeError, ValueError, RecursionError):
                            pass
        events.append(event)

    def pytest_runtest_logreport(self, report):
        if not events or events[-1]["node"] != report.nodeid or events[-1]["phase"] != report.when:
            errors.append("unexpected phase")
            return
        events[-1]["outcome"] = "xfail" if hasattr(report, "wasxfail") else report.outcome


def main():
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    args = [
        "-q",
        "-p",
        "no:cacheprovider",
        "--disable-warnings",
        "--confcutdir=.",
        "--color=no",
        *request["nodes"],
    ]
    code = pytest.main(args, plugins=[Capture()])
    for name in request["modules"]:
        path = getattr(sys.modules.get(name), "__file__", None)
        if not path or not Path(path).resolve().is_relative_to(ROOT):
            errors.append(f"Wrong or missing import root for {name}")
    print(
        "REPROVA_RESULT="
        + json.dumps(dict(exit=int(code), events=events, errors=errors[:3]), allow_nan=False)
    )


if __name__ == "__main__":
    main()
