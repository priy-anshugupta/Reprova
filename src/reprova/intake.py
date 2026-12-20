"""Bind clarifications to the original report and inventory before generation."""

import json
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace

from .domain import Blocked, canonical, digest
from .runner import WORKER, execute, runtime
from .trees import hashes, materialize


def clarify(issue, files, out, answer=None):
    version = digest(canonical([issue, hashes(files)]))
    if answer:
        data = json.loads(answer.read_bytes())
        if (
            data.get("revision") != version
            or not isinstance(data.get("answer"), str)
            or not data["answer"].strip()
        ):
            raise Blocked("Answer must match this report and source revision")
        issue += "\nMaintainer clarification\n" + data["answer"]
    if len(issue) > 16000:
        raise ValueError("Shorten the report to 16000 characters")
    if re.search(
        r"(?im)^(?:diff --git |@@ |[+]{3} |--- [ab]/)|github\.com/[^/\s]+/[^/\s]+/(?:pull|commit)/|^\s*\x60{3}(diff|patch)",
        issue,
    ):
        raise Blocked("Remove solution hints, patches and PR links before drafting")
    if not re.search(
        r"(?i)\b(expect\w*|should|must|instead of|correct result|require\w*)\b", issue
    ):
        question(out, version, "What should the reported input return instead?")
    return issue, version


def question(out, version, message):
    path = out.with_suffix(".question.json")
    data = dict(revision=version, question=message, answer="")
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(json.dumps(data, indent=2).encode())
    raise Blocked(
        f"NEEDS_INFO: {message} Fill in 'answer' in {path} and rerun with --answer {path}."
    )


def probe(files, image):
    from .domain import Case

    if not re.fullmatch(Case.model_fields["image"].metadata[0].pattern, image):
        raise ValueError("Invalid runner image")
    backend = runtime(SimpleNamespace(language="python", runner_image=image), False)
    modules = [name[:-3].replace("/", ".").removesuffix(".__init__") for name in files]
    if any(not all(part.isidentifier() for part in m.split(".")) for m in modules):
        raise ValueError("Use importable Python paths")
    if any(name in ("worker.py", "test_probe.py") for name in files):
        raise ValueError("Reserved file name")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        root.chmod(0o755)
        materialize(root, files)
        (root / "worker.py").write_bytes(WORKER.read_bytes())
        (root / "test_probe.py").write_text(
            "def test_import():\n    import importlib\n    for name in "
            + repr(modules)
            + ":\n        importlib.import_module(name)\n",
            encoding="utf8",
        )
        (root / "request.json").write_bytes(
            canonical(dict(nodes=["test_probe.py::test_import"], modules=modules, import_root="."))
        )
        result = execute(root, backend, 45)
        if result["errors"] or result["exit"] or not result["events"]:
            raise Blocked(
                "ENV_BLOCKED: source import failed. Check dependencies, image and import root."
            )
    return backend
