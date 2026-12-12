"""Exportación de archivos (Dia, SVG, DOT, SQL, reporte)."""

from __future__ import annotations

import gzip
import json
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from helpers import analyzed_agent

EXPORT_KEYS = {"dia", "svg", "dot", "mysql", "postgresql", "sqlite", "workbench", "report", "summary", "readme"}
DIA_NS = "http://www.lysator.liu.se/~alla/dia/"
DIA_EXE = Path(r"C:\Program Files (x86)\Dia\bin\dia.exe")


class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.mkdtemp(prefix="agente_bd_test_")
        cls.files = {k: Path(v) for k, v in analyzed_agent("biblioteca").export(cls.tmp).items()}

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_exports_ten_files_in_target_dir(self) -> None:
        self.assertEqual(set(self.files), EXPORT_KEYS)
        for key, path in self.files.items():
            with self.subTest(file=key):
                self.assertTrue(path.is_file())
                self.assertGreater(path.stat().st_size, 0)
                self.assertEqual(path.parent.resolve(), Path(self.tmp).resolve())

    def test_dia_is_gzip_xml(self) -> None:
        ET.fromstring(gzip.decompress(self.files["dia"].read_bytes()))

    def test_svg_is_valid_xml(self) -> None:
        root = ET.fromstring(self.files["svg"].read_text(encoding="utf-8"))
        self.assertTrue(root.tag.endswith("svg"))

    def test_dot_is_a_graph(self) -> None:
        text = self.files["dot"].read_text(encoding="utf-8")
        self.assertRegex(text, r"^\s*(strict\s+)?(di)?graph\b")
        self.assertEqual(text.count("{"), text.count("}"))

    def test_summary_is_json_snapshot(self) -> None:
        data = json.loads(self.files["summary"].read_text(encoding="utf-8"))
        self.assertIn("entities", data)
        self.assertIn("validation", data)

    def test_report_mentions_every_entity(self) -> None:
        report = self.files["report"].read_text(encoding="utf-8")
        for entity in analyzed_agent("biblioteca").snapshot()["entities"]:
            with self.subTest(entity=entity["name"]):
                self.assertIn(entity["name"], report)

    def test_dia_uses_dia_namespace(self) -> None:
        # Dia exige <dia:diagram xmlns:dia="http://www.lysator.liu.se/~alla/dia/">.
        root = ET.fromstring(gzip.decompress(self.files["dia"].read_bytes()))
        self.assertEqual(root.tag, f"{{{DIA_NS}}}diagram")

    @unittest.skipUnless(DIA_EXE.is_file(), "Dia no está instalado")
    def test_dia_opens_the_file(self) -> None:
        png = Path(self.tmp) / "dia_check.png"
        subprocess.run(
            [str(DIA_EXE), "-n", "-e", str(png), "-t", "png", str(self.files["dia"])],
            capture_output=True,
            timeout=60,
        )
        self.assertTrue(png.is_file(), "Dia no pudo abrir modelo.dia")


if __name__ == "__main__":
    unittest.main()
