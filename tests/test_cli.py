"""Modo consola (run.py)."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import EXAMPLES, ROOT


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "run.py"), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


class CliTest(unittest.TestCase):
    def test_help(self) -> None:
        result = run_cli("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--web", result.stdout)

    def test_list_examples(self) -> None:
        result = run_cli("--list-examples")
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in EXAMPLES:
            self.assertIn(name, result.stdout)

    def test_examples_export_without_llm(self) -> None:
        for name in EXAMPLES:
            out = tempfile.mkdtemp(prefix=f"agente_bd_{name}_")
            try:
                with self.subTest(example=name):
                    result = run_cli("--example", name, "--no-llm", "--no-interactive", "--export", "--out", out)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertTrue((Path(out) / "esquema_sqlite.sql").is_file())
                    self.assertTrue((Path(out) / "modelo_mysql_workbench.sql").is_file())
            finally:
                shutil.rmtree(out, ignore_errors=True)

    def test_unknown_example_fails(self) -> None:
        self.assertNotEqual(run_cli("--example", "no_existe", "--no-llm", "--no-interactive").returncode, 0)


if __name__ == "__main__":
    unittest.main()
