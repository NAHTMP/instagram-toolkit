"""Check package structure, static imports and independent execution."""

import ast
import subprocess
import sys
import unittest
from importlib import import_module
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "instagram_toolkit"
AGENTS = ("a01", "a02", "a03", "a04", "a06", "e03", "e04")


def imports(path: Path) -> set[str]:
    package = ".".join(path.parent.relative_to(ROOT).parts)
    targets = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            targets.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            name = "." * node.level + (node.module or "")
            base = resolve_name(name, package)
            targets.update(f"{base}.{alias.name}" for alias in node.names)
    return targets


def run_agent(agent: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", f"instagram_toolkit.agents.{agent}", *args],
        cwd=ROOT, capture_output=True, text=True, timeout=10,
    )


class ArchitectureTests(unittest.TestCase):
    def test_packages(self) -> None:
        for name in ("", "core", "agents", *(f"agents.{a}" for a in AGENTS)):
            with self.subTest(package=name):
                module = import_module(f"instagram_toolkit.{name}".rstrip("."))
                expected = PACKAGE.joinpath(*name.split(".")) / "__init__.py"
                self.assertEqual(Path(module.__file__).resolve(), expected)

    def test_import_boundaries(self) -> None:
        for path in sorted(PACKAGE.rglob("*.py")):
            parts = path.relative_to(PACKAGE).parts
            owner = parts[1] if parts[0] == "agents" and len(parts) > 2 else None
            for target in sorted(imports(path)):
                with self.subTest(source=path, target=target):
                    root, _, rest = target.partition(".")
                    if root != PACKAGE.name:
                        self.assertIn(root, sys.stdlib_module_names)
                    elif rest.split(".")[0] == "agents":
                        self.assertIsNotNone(owner)
                        self.assertEqual(rest.split(".")[1:2], [owner])

    def test_help(self) -> None:
        for agent in AGENTS:
            with self.subTest(agent=agent):
                result = run_agent(agent, "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(agent.upper(), result.stdout)
                self.assertIn("--log-level", result.stdout)

    def test_per_run_logging(self) -> None:
        for agent in AGENTS:
            with self.subTest(agent=agent):
                result = run_agent(agent, "--log-level", "INFO")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(
                    f"INFO instagram_toolkit.agents.{agent}", result.stderr
                )
                self.assertEqual(result.stdout, "")
        default = run_agent("a01")
        self.assertEqual(default.returncode, 0)
        self.assertEqual(default.stderr, "")
