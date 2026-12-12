"""DDL generado: ejecución en SQLite, orden de creación y claves foráneas."""

from __future__ import annotations

import re
import unittest

from helpers import (
    EXAMPLES,
    analyzed_agent,
    foreign_keys,
    primary_key,
    sqlite_connection,
    user_tables,
)

CREATE_RE = re.compile(r'CREATE TABLE\s+[`"]?(\w+)[`"]?', re.IGNORECASE)
REFERENCES_RE = re.compile(r'REFERENCES\s+[`"]?(\w+)[`"]?', re.IGNORECASE)


def sql_of(name: str) -> dict:
    return analyzed_agent(name).sql()


class SqliteExecutionTest(unittest.TestCase):
    def test_sqlite_script_runs_with_foreign_keys(self) -> None:
        for name in EXAMPLES:
            with self.subTest(example=name):
                conn = sqlite_connection(sql_of(name)["sqlite"])
                self.assertGreaterEqual(len(user_tables(conn)), 3)
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_every_table_has_primary_key(self) -> None:
        for name in EXAMPLES:
            conn = sqlite_connection(sql_of(name)["sqlite"])
            for table in user_tables(conn):
                with self.subTest(example=name, table=table):
                    self.assertTrue(primary_key(conn, table))


class ScriptContentTest(unittest.TestCase):
    def test_all_dialects_create_the_same_tables(self) -> None:
        for name in EXAMPLES:
            scripts = sql_of(name)
            expected = set(CREATE_RE.findall(scripts["sqlite"]))
            for dialect in ("mysql", "postgresql", "workbench"):
                with self.subTest(example=name, dialect=dialect):
                    self.assertEqual(set(CREATE_RE.findall(scripts[dialect])), expected)

    def test_workbench_script_is_ddl_only(self) -> None:
        for name in EXAMPLES:
            with self.subTest(example=name):
                self.assertNotRegex(sql_of(name)["workbench"].upper(), r"\bINSERT\b")


class ForeignKeyQualityTest(unittest.TestCase):
    """Las FK deben quedar en el lado N y respetar el orden de creación."""

    def test_tables_created_in_topological_order(self) -> None:
        # PostgreSQL rechaza un REFERENCES a una tabla que aún no existe.
        for name in EXAMPLES:
            for dialect in ("mysql", "postgresql", "sqlite"):
                script = sql_of(name)[dialect]
                created: set = set()
                for block in re.split(r"(?=CREATE TABLE)", script, flags=re.IGNORECASE):
                    match = CREATE_RE.match(block)
                    if not match:
                        continue
                    table = match.group(1)
                    for ref in REFERENCES_RE.findall(block):
                        with self.subTest(example=name, dialect=dialect, table=table, ref=ref):
                            self.assertTrue(ref == table or ref in created)
                    created.add(table)

    def test_no_foreign_key_from_primary_key_to_itself(self) -> None:
        # Ninguna PK debe generar una FK hacia su propia columna.
        for name in EXAMPLES:
            conn = sqlite_connection(sql_of(name)["sqlite"])
            for table, column, ref_table, ref_column in foreign_keys(conn):
                with self.subTest(example=name, table=table):
                    self.assertFalse(
                        table == ref_table and column == ref_column,
                        f"{table}.{column} se referencia a sí misma",
                    )

    def test_one_to_many_fk_goes_on_the_many_side(self) -> None:
        # "Un producto pertenece a una categoría": la FK va en producto.
        conn = sqlite_connection(sql_of("ventas")["sqlite"])
        pairs = {(t, rt) for t, _, rt, _ in foreign_keys(conn)}
        self.assertIn(("producto", "categoria"), pairs)
        self.assertNotIn(("categoria", "producto"), pairs)

    def test_cita_references_medico(self) -> None:
        # "Cada cita atiende a un solo médico": la FK va en cita, no en médico.
        conn = sqlite_connection(sql_of("hospital")["sqlite"])
        pairs = {(t, rt) for t, _, rt, _ in foreign_keys(conn)}
        self.assertIn(("cita", "medico"), pairs)
        self.assertNotIn(("medico", "cita"), pairs)


if __name__ == "__main__":
    unittest.main()
