"""Fixed language profiles. Case files select a profile, never a shell command."""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass(frozen=True)
class Adapter:
    image: str
    frameworks: tuple[str, ...]
    extensions: tuple[str, ...]
    generated: str
    companion: tuple[str, ...] = ()

    def is_test(self, path):
        name = PurePosixPath(path).name
        if self.image == "node":
            return bool(
                re.search(r"\.(test|spec)\.[cm]?[jt]s$", name)
            ) or "__tests__" in path.split("/")
        if self.image == "go":
            return name.endswith("_test.go")
        if self.image == "java":
            return name.endswith(("Test.java", "Tests.java", "TestCase.java")) or name.startswith(
                "Test"
            )
        return name.startswith("test_") or name.endswith("_test.py")

    def validate(self, case):
        if case.framework is not None and case.framework not in self.frameworks:
            raise ValueError(f"Choose a framework for {case.language}: {self.frameworks}")
        if self.image != "runner" and case.import_root != ".":
            raise ValueError("Use repository-relative paths for this adapter")
        for path in case.files:
            if path.lower() in ("worker.py", "request.json", self.generated.lower()):
                raise ValueError("Reserved filename")
            if not path.endswith(self.extensions) and path not in self.companion:
                raise ValueError(f"Unsupported {case.language} file: {path}")
            if self.image == "node":
                if "node_modules" in path.split("/"):
                    raise ValueError("Supply dependencies in the runner image")
                if re.match(r"^(vitest|vite|jest)\.config\.", PurePosixPath(path).name):
                    raise ValueError("The test framework configuration is fixed by the worker")
                if self.generated.endswith(".ts") and path in ("reprova_generated.test.js",):
                    raise ValueError("Reserved emitted test path")
        for name in case.source:
            if (
                name in self.companion
                or self.is_test(name)
                or any(
                    p in ("test", "tests", "__tests__", "conftest.py")
                    for p in name.lower().split("/")
                )
            ):
                raise ValueError("Tests and runtime configuration cannot be patch targets")
        for check in case.checks:
            if self.image == "runner":
                if check.node and not re.fullmatch(
                    r"[\w./-]+\.py(?:::\w+)+(\[[\w.-]+\])?", check.node
                ):
                    raise ValueError("Supply an exact pytest node ID")
            elif check.node:
                path, _, name = check.node.partition("::")
                if not self.is_test(path) or not re.fullmatch(r"[\w][\w ._-]{0,199}", name):
                    raise ValueError("Use an exact test file and test name separated by ::")
                if self.image == "go" and not re.fullmatch(r"Test[A-Z0-9_]\w*", name):
                    raise ValueError("Expected a top-level Go Test name")
                if self.image == "java" and not name.isidentifier():
                    raise ValueError("Expected a JUnit method name")
            elif check.kwargs:
                raise ValueError("Native checks require positional arguments")


ADAPTERS = {
    "python": Adapter("runner", ("pytest",), (".py",), "test_reprova_generated.py"),
    "javascript": Adapter(
        "node",
        ("node", "vitest", "jest"),
        (".js", ".cjs", ".mjs"),
        "reprova_generated.test.js",
        ("package.json", "package-lock.json"),
    ),
    "typescript": Adapter(
        "node",
        ("vitest", "jest", "node"),
        (".ts", ".js"),
        "reprova_generated.test.ts",
        ("package.json", "package-lock.json"),
    ),
    "go": Adapter("go", ("go",), (".go",), "reprova_generated_test.go", ("go.mod", "go.sum")),
    "java": Adapter(
        "java", ("junit",), (".java",), "ReprovaGeneratedTest.java", ("pom.xml", "gradle.lockfile")
    ),
}
