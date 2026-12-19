"""Regression tests for duplicate definitions and empty first-party source files.

Only inspect project-owned Python source. Virtual environments and installed
packages live inside the project folder on some developer machines and must not
be treated as application source.
"""
import ast
import pathlib
import tokenize
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP_DIRS = {
    ".git",
    "__pycache__",
    "tests",
    "chroma_db",
    ".venv",
    ".venv313",
    ".tox",
    ".nox",
    ".mypy_cache",
    ".pytest_cache",
    "venv",
    "env",
    "site-packages",
    "dist-packages",
    "node_modules",
    "build",
    "dist",
}


def _is_excluded(path: pathlib.Path) -> bool:
    relative_parts = path.relative_to(ROOT).parts[:-1]
    for part in relative_parts:
        name = part.casefold()
        if name in SKIP_DIRS:
            return True
        if name.startswith(".venv") or name.startswith("venv"):
            return True
    return False


def source_files():
    for path in ROOT.rglob("*.py"):
        if not _is_excluded(path):
            yield path


def _read_source(path: pathlib.Path) -> str:
    # Respect Python encoding declarations rather than forcing UTF-8.
    with tokenize.open(path) as source_file:
        return source_file.read()


class TestNoDuplicateDefinitions(unittest.TestCase):
    def test_top_level_names_unique(self):
        problems = []
        for path in source_files():
            tree = ast.parse(_read_source(path), filename=str(path))
            seen = set()
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if node.name in seen:
                        problems.append(f"{path.relative_to(ROOT)}: {node.name}")
                    seen.add(node.name)
        self.assertEqual(problems, [], "Duplicate top-level definitions found")

    def test_no_empty_source_files(self):
        empty = [
            str(path.relative_to(ROOT))
            for path in source_files()
            if path.name != "__init__.py" and not _read_source(path).strip()
        ]
        self.assertEqual(empty, [])


if __name__ == "__main__":
    unittest.main()
