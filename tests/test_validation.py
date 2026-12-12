"""Hallazgos y rúbrica de 7 criterios (app/validation.py)."""

from __future__ import annotations

import unittest

from helpers import EXAMPLES, Agent, snapshot_of

RUBRIC_KEYS = {"entidades", "atributos", "cardinalidades", "normalizacion", "claves", "sql", "justificacion"}
LEVELS = {"error", "warning", "info", "ok"}


def empty_validation() -> dict:
    return Agent(engine="sqlite").reset()["validation"]


def rubric_item(validation: dict, key: str) -> dict:
    return next(i for i in validation["rubric"]["items"] if i["key"] == key)


class RubricTest(unittest.TestCase):
    def test_seven_criteria_out_of_28(self) -> None:
        for name in EXAMPLES:
            rubric = snapshot_of(name)["validation"]["rubric"]
            with self.subTest(example=name):
                self.assertEqual({i["key"] for i in rubric["items"]}, RUBRIC_KEYS)
                self.assertEqual(rubric["max"], 28)
                for item in rubric["items"]:
                    self.assertEqual(item["max_score"], 4.0)
                    self.assertTrue(0 <= item["score"] <= 4)
                    self.assertTrue(item["feedback"])

    def test_total_is_sum_of_items(self) -> None:
        for name in EXAMPLES:
            rubric = snapshot_of(name)["validation"]["rubric"]
            with self.subTest(example=name):
                self.assertAlmostEqual(rubric["total"], sum(i["score"] for i in rubric["items"]), places=1)

    def test_summary_counts_findings(self) -> None:
        for name in EXAMPLES:
            validation = snapshot_of(name)["validation"]
            levels = [f["level"] for f in validation["findings"]]
            with self.subTest(example=name):
                self.assertTrue(set(levels) <= LEVELS)
                self.assertEqual(validation["summary"]["errors"], levels.count("error"))
                self.assertEqual(validation["summary"]["warnings"], levels.count("warning"))
                self.assertTrue(validation["summary"]["sql_ok"])

    def test_empty_model_reports_error(self) -> None:
        validation = empty_validation()
        self.assertGreaterEqual(validation["summary"]["errors"], 1)
        self.assertIn("modelo.vacio", {f["code"] for f in validation["findings"]})


class KnownRubricBugsTest(unittest.TestCase):
    """Regresiones de la rúbrica corregidas en 2026-12-11."""

    def test_empty_model_gets_no_points_for_keys_or_normalization(self) -> None:
        # Un modelo vacio no debe recibir puntos por claves ni normalizacion.
        validation = empty_validation()
        self.assertEqual(rubric_item(validation, "claves")["score"], 0)
        self.assertEqual(rubric_item(validation, "normalizacion")["score"], 0)

    def test_keys_score_is_full_without_self_referencing_fks(self) -> None:
        # Con las FK de la PK hacia si misma corregidas, no hay penalizacion.
        for name in ("hospital", "ventas"):
            with self.subTest(example=name):
                self.assertEqual(
                    rubric_item(snapshot_of(name)["validation"], "claves")["score"], 4
                )

    def test_rubric_labels_have_accents(self) -> None:
        labels = {i["key"]: i["label"] for i in snapshot_of("ventas")["validation"]["rubric"]["items"]}
        self.assertEqual(labels["entidades"], "Identificación de entidades")
        self.assertEqual(labels["sql"], "Generación de script SQL (DDL)")


if __name__ == "__main__":
    unittest.main()
