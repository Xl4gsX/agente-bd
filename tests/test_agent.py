"""API pública de Agent (app/agent.py), según la bitácora de COORDINACION.md."""

from __future__ import annotations

import unittest

from helpers import EXAMPLES, Agent, analyzed_agent, example_text, snapshot_of

SNAPSHOT_KEYS = {
    "requirement", "engine", "project_name", "stats", "entities", "relations",
    "rules", "assumptions", "trace", "questions", "answered", "logical", "sql",
    "validation", "suggestions", "llm",
}
ENTITY_KEYS = {"key", "name", "weak", "owner", "origin", "pk", "attributes"}
RELATION_KEYS = {"a", "b", "a_name", "b_name", "cardinality", "label", "origin", "weak", "attributes"}
CARDINALITIES = {"1:1", "1:N", "N:1", "M:N"}


class SnapshotShapeTest(unittest.TestCase):
    def test_keys(self) -> None:
        for name in EXAMPLES:
            with self.subTest(example=name):
                self.assertEqual(set(snapshot_of(name)), SNAPSHOT_KEYS)

    def test_entities_and_relations(self) -> None:
        for name in EXAMPLES:
            snap = snapshot_of(name)
            with self.subTest(example=name):
                self.assertGreaterEqual(len(snap["entities"]), 3)
                self.assertGreaterEqual(len(snap["relations"]), 2)
                keys = {e["key"] for e in snap["entities"]}
                for entity in snap["entities"]:
                    self.assertTrue(ENTITY_KEYS <= set(entity))
                for rel in snap["relations"]:
                    self.assertTrue(RELATION_KEYS <= set(rel))
                    self.assertIn(rel["cardinality"], CARDINALITIES)
                    self.assertIn(rel["a"], keys)
                    self.assertIn(rel["b"], keys)

    def test_stats_match_lists(self) -> None:
        snap = snapshot_of("ventas")
        self.assertEqual(snap["stats"]["entities"], len(snap["entities"]))
        self.assertEqual(snap["stats"]["relations"], len(snap["relations"]))

    def test_rule_mode_without_llm(self) -> None:
        llm = snapshot_of("ventas")["llm"]
        self.assertFalse(llm["enabled"])
        self.assertEqual(llm["kind"], "reglas")


class AgentFlowTest(unittest.TestCase):
    def test_set_requirement_equals_analyze(self) -> None:
        agent = Agent(engine="sqlite")
        agent.set_requirement(example_text("ventas"))
        via_set = {e["key"] for e in agent.snapshot()["entities"]}
        via_analyze = {e["key"] for e in snapshot_of("ventas")["entities"]}
        self.assertEqual(via_set, via_analyze)

    def test_set_engine_changes_selected_sql(self) -> None:
        agent = analyzed_agent("ventas", engine="mysql")
        self.assertIn("`", agent.selected_sql())
        agent.set_engine("postgresql")
        self.assertEqual(agent.snapshot()["engine"], "postgresql")
        self.assertEqual(agent.selected_sql(), agent.sql()["postgresql"])

    def test_sql_has_all_targets(self) -> None:
        self.assertEqual(
            set(analyzed_agent("ventas").sql()),
            {"mysql", "postgresql", "sqlite", "workbench"},
        )

    def test_answer_unknown_question_raises(self) -> None:
        agent = analyzed_agent("ventas")
        with self.assertRaises(ValueError):
            agent.answer("no-existe", "x")

    def test_answering_a_question_is_recorded(self) -> None:
        agent = analyzed_agent("ventas")
        question = next(q for q in agent.snapshot()["questions"] if q["options"])
        snap = agent.apply_answers({question["id"]: question["options"][0]})
        self.assertIn(question["id"], snap["answered"])

    def test_reset_clears_everything(self) -> None:
        agent = analyzed_agent("ventas")
        snap = agent.reset()
        self.assertEqual(snap["requirement"], "")
        self.assertEqual(snap["entities"], [])
        self.assertEqual(snap["relations"], [])
        self.assertEqual(snap["answered"], {})

    def test_explain_is_empty_without_llm(self) -> None:
        self.assertEqual(analyzed_agent("ventas").explain("¿Qué es una FK?"), "")


if __name__ == "__main__":
    unittest.main()
