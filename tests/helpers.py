"""Utilidades compartidas por las pruebas."""

from __future__ import annotations

import sqlite3
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent import Agent  # noqa: E402

EXAMPLES = ("biblioteca", "hospital", "ventas")


def example_text(name: str) -> str:
    return (ROOT / "examples" / f"{name}.txt").read_text(encoding="utf-8")


def analyzed_agent(name: str, engine: str = "sqlite") -> Agent:
    agent = Agent()
    agent.analyze(example_text(name), use_llm=False, engine=engine)
    return agent


@lru_cache(maxsize=None)
def snapshot_of(name: str) -> Dict[str, Any]:
    return analyzed_agent(name).snapshot()


def relation_map(snapshot: Dict[str, Any]) -> Dict[frozenset, str]:
    """Relaciones como {frozenset({a, b}): cardinalidad}."""
    return {frozenset((r["a"], r["b"])): r["cardinality"] for r in snapshot["relations"]}


def oriented_cardinality(snapshot: Dict[str, Any], one: str, many: str) -> str:
    """Cardinalidad leída desde `one` hacia `many` ('1:N' si un `one` tiene varios `many`)."""
    for rel in snapshot["relations"]:
        if (rel["a"], rel["b"]) == (one, many):
            return rel["cardinality"]
        if (rel["a"], rel["b"]) == (many, one):
            return {"1:N": "N:1", "N:1": "1:N"}.get(rel["cardinality"], rel["cardinality"])
    return ""


def sqlite_connection(script: str) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(script)
    return conn


def user_tables(conn: sqlite3.Connection) -> List[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name <> 'sqlite_sequence'"
    )
    return [row[0] for row in rows]


def foreign_keys(conn: sqlite3.Connection) -> List[Tuple[str, str, str, str]]:
    """Lista de (tabla, columna, tabla_referida, columna_referida)."""
    result = []
    for table in user_tables(conn):
        for row in conn.execute(f'PRAGMA foreign_key_list("{table}")'):
            result.append((table, row[3], row[2], row[4]))
    return result


def primary_key(conn: sqlite3.Connection, table: str) -> set:
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")') if row[5]}
