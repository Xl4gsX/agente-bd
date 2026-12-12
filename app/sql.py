"""Generacion y verificacion de scripts DDL para MySQL, PostgreSQL y SQLite."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from typing import Dict, List, Sequence, Tuple

from .model import LogicalColumn, LogicalModel, LogicalTable

TYPE_MAP: Dict[str, Dict[str, str]] = {
    "mysql": {
        "id": "INT",
        "code": "VARCHAR(40)",
        "text": "VARCHAR(150)",
        "longtext": "TEXT",
        "int": "INT",
        "decimal": "DECIMAL(12,2)",
        "money": "DECIMAL(12,2)",
        "date": "DATE",
        "time": "TIME",
        "datetime": "DATETIME",
        "bool": "TINYINT(1)",
        "email": "VARCHAR(150)",
        "phone": "VARCHAR(30)",
        "url": "VARCHAR(255)",
    },
    "postgresql": {
        "id": "INTEGER",
        "code": "VARCHAR(40)",
        "text": "VARCHAR(150)",
        "longtext": "TEXT",
        "int": "INTEGER",
        "decimal": "NUMERIC(12,2)",
        "money": "NUMERIC(12,2)",
        "date": "DATE",
        "time": "TIME",
        "datetime": "TIMESTAMP",
        "bool": "BOOLEAN",
        "email": "VARCHAR(150)",
        "phone": "VARCHAR(30)",
        "url": "VARCHAR(255)",
    },
    "sqlite": {
        "id": "INTEGER",
        "code": "TEXT",
        "text": "TEXT",
        "longtext": "TEXT",
        "int": "INTEGER",
        "decimal": "REAL",
        "money": "REAL",
        "date": "TEXT",
        "time": "TEXT",
        "datetime": "TEXT",
        "bool": "INTEGER",
        "email": "TEXT",
        "phone": "TEXT",
        "url": "TEXT",
    },
}

NUMERIC_KINDS = {"id", "int", "decimal", "money"}
TEXT_KINDS = {"code", "text", "longtext", "email", "phone", "url"}
TEMPORAL_KINDS = {"date", "datetime", "time"}


def quote(name: str, engine: str) -> str:
    if engine == "mysql":
        return "`" + name.replace("`", "``") + "`"
    return '"' + name.replace('"', '""') + '"'


def sql_type(column: LogicalColumn, engine: str) -> str:
    mapping = TYPE_MAP.get(engine, TYPE_MAP["mysql"])
    return mapping.get(column.kind, mapping["text"])


def generate_all_sql(
    model: LogicalModel, project_name: str, include_database: bool = True
) -> Dict[str, str]:
    return {
        "mysql": generate_sql(model, "mysql", project_name, include_database=True),
        "postgresql": generate_sql(
            model, "postgresql", project_name, include_database=True
        ),
        "sqlite": generate_sql(model, "sqlite", project_name, include_database=False),
        "workbench": generate_sql(
            model,
            "mysql",
            project_name,
            include_database=False,
            include_drops=False,
            workbench=True,
        ),
    }


def generate_sql(
    model: LogicalModel,
    engine: str,
    project_name: str,
    include_database: bool = True,
    include_drops: bool = True,
    workbench: bool = False,
) -> str:
    engine = engine.lower()
    if engine not in TYPE_MAP:
        engine = "mysql"
    lines: List[str] = []
    lines.extend(_header(engine, project_name, workbench))

    if engine == "mysql" and include_database:
        db = _database_name(project_name)
        lines.append(f"CREATE DATABASE IF NOT EXISTS {quote(db, engine)}")
        lines.append("  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
        lines.append(f"USE {quote(db, engine)};")
        lines.append("")
    elif engine == "postgresql" and include_database:
        schema = _database_name(project_name)
        lines.append(f"CREATE SCHEMA IF NOT EXISTS {quote(schema, engine)};")
        lines.append(f"SET search_path TO {quote(schema, engine)};")
        lines.append("")
    elif engine == "sqlite":
        lines.append("PRAGMA foreign_keys = ON;")
        lines.append("")

    if include_drops and engine == "mysql":
        lines.append("SET FOREIGN_KEY_CHECKS = 0;")
        lines.append("")

    ordered = _dependency_order(model.tables)
    if include_drops:
        for table in reversed(ordered):
            suffix = " CASCADE" if engine == "postgresql" else ""
            lines.append(
                f"DROP TABLE IF EXISTS {quote(table.name, engine)}{suffix};"
            )
        if ordered:
            lines.append("")

    for table in ordered:
        lines.extend(_create_table(table, engine))
        lines.append("")

    if include_drops and engine == "mysql":
        lines.append("SET FOREIGN_KEY_CHECKS = 1;")
        lines.append("")

    if engine == "postgresql":
        lines.extend(_postgres_comments(model))
    lines.append("-- Fin del script generado por AgenteBD.")
    return "\n".join(lines).strip() + "\n"


def _header(engine: str, project_name: str, workbench: bool) -> List[str]:
    labels = {
        "mysql": "MySQL",
        "postgresql": "PostgreSQL",
        "sqlite": "SQLite",
    }
    lines = [
        "-- ============================================================",
        f"-- AgenteBD - Modelo fisico para {labels.get(engine, engine)}",
        f"-- Proyecto: {project_name or 'Sin titulo'}",
        f"-- Generado: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "-- ADVERTENCIA: propuesta automatica; requiere revision del estudiante.",
    ]
    if workbench:
        lines.extend(
            [
                "-- Integracion con MySQL Workbench:",
                "--   1) File > Import > Reverse Engineer MySQL Create Script...",
                "--   2) Selecciona este archivo para generar el diagrama EER.",
                "--   3) Revisa cardinalidades y claves antes de exportar.",
            ]
        )
    elif engine == "mysql":
        lines.extend(
            [
                "-- MySQL Workbench:",
                "--   Archivo > Abrir script SQL, ejecutar y luego",
                "--   Database > Reverse Engineer para obtener el diagrama EER.",
            ]
        )
    lines.append("-- ============================================================")
    return lines


def _create_table(table: LogicalTable, engine: str) -> List[str]:
    lines: List[str] = []
    label = table.label or table.name
    lines.append(f"-- Tabla {table.name}: {label}")
    for note in table.notes:
        lines.append(f"--   {note}")
    lines.append(f"CREATE TABLE {quote(table.name, engine)} (")

    definitions: List[str] = []
    inline_pk = _inline_primary_key(table, engine)
    for column in table.columns:
        definitions.append("  " + _column_definition(table, column, engine))

    if table.pk and not inline_pk:
        cols = ", ".join(quote(name, engine) for name in table.pk)
        definitions.append(f"  PRIMARY KEY ({cols})")

    for column in table.columns:
        if column.unique and not column.pk:
            definitions.append(f"  UNIQUE ({quote(column.name, engine)})")

    for column in table.columns:
        if not column.fk_table:
            continue
        constraint = _fk_constraint(table, column, engine)
        if constraint:
            definitions.append("  " + constraint)

    lines.append(",\n".join(definitions))
    if engine == "mysql":
        lines.append(
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"
        )
    else:
        lines.append(");")
    return lines


def _inline_primary_key(table: LogicalTable, engine: str) -> bool:
    return (
        engine == "sqlite"
        and len(table.pk) == 1
        and table.column(table.pk[0]) is not None
        and table.column(table.pk[0]).autoincrement
    )


def _column_definition(
    table: LogicalTable, column: LogicalColumn, engine: str
) -> str:
    parts = [quote(column.name, engine), sql_type(column, engine)]
    is_pk = column.name in table.pk

    if engine == "sqlite" and is_pk and column.autoincrement and len(table.pk) == 1:
        parts = [quote(column.name, engine), "INTEGER", "PRIMARY KEY AUTOINCREMENT"]
        return " ".join(parts)

    if column.autoincrement and is_pk and len(table.pk) == 1 and column.kind == "id":
        if engine == "mysql":
            parts = [quote(column.name, engine), "INT", "NOT NULL", "AUTO_INCREMENT"]
            return " ".join(parts)
        if engine == "postgresql":
            parts = [quote(column.name, engine), "SERIAL", "NOT NULL"]
            return " ".join(parts)

    if is_pk or not column.nullable:
        parts.append("NOT NULL")
    if column.unique and not is_pk:
        parts.append("UNIQUE")
    return " ".join(parts)


def _fk_constraint(
    table: LogicalTable, column: LogicalColumn, engine: str
) -> str:
    name = _constraint_name("fk", table.name, column.name)
    action = _delete_action(table, column)
    return (
        f"CONSTRAINT {quote(name, engine)} FOREIGN KEY ({quote(column.name, engine)}) "
        f"REFERENCES {quote(column.fk_table, engine)} ({quote(column.fk_column, engine)}) "
        f"ON UPDATE CASCADE ON DELETE {action}"
    )


def _delete_action(table: LogicalTable, column: LogicalColumn) -> str:
    if column.pk or table.source in {"associative", "multivalued"}:
        return "CASCADE"
    if column.nullable:
        return "SET NULL"
    return "RESTRICT"


def _postgres_comments(model: LogicalModel) -> List[str]:
    lines: List[str] = ["-- Comentarios de columnas (opcional para PostgreSQL)"]
    for table in model.tables:
        lines.append(
            f"COMMENT ON TABLE {quote(table.name, 'postgresql')} IS "
            f"'{_escape_sql(table.label)}';"
        )
        for column in table.columns:
            if column.label:
                lines.append(
                    f"COMMENT ON COLUMN {quote(table.name, 'postgresql')}."
                    f"{quote(column.name, 'postgresql')} IS "
                    f"'{_escape_sql(column.label)}';"
                )
    lines.append("")
    return lines


def _escape_sql(text: str) -> str:
    return (text or "").replace("'", "''")


def _constraint_name(prefix: str, table: str, column: str) -> str:
    name = re.sub(r"[^a-zA-Z0-9_]+", "_", f"{prefix}_{table}_{column}").lower()
    if len(name) > 60:
        name = name[:60].rstrip("_")
    return name


def _database_name(project_name: str) -> str:
    name = re.sub(r"[^a-zA-Z0-9_]+", "_", (project_name or "agente_bd").lower())
    name = re.sub(r"_+", "_", name).strip("_")
    if not name or not name[0].isalpha():
        name = "agente_bd_" + name
    return name[:50]


def _dependency_order(tables: Sequence[LogicalTable]) -> List[LogicalTable]:
    by_name = {t.name: t for t in tables}
    dependencies = {
        t.name: {c.fk_table for c in t.columns if c.fk_table and c.fk_table in by_name}
        for t in tables
    }
    ordered: List[LogicalTable] = []
    pending = list(tables)
    created: set = set()
    while pending:
        progressed = False
        for table in list(pending):
            if dependencies[table.name] <= created:
                ordered.append(table)
                created.add(table.name)
                pending.remove(table)
                progressed = True
        if not progressed:
            ordered.extend(pending)
            break
    return ordered


def validate_sqlite(model: LogicalModel, project_name: str = "agente_bd") -> Tuple[bool, str]:
    """Ejecuta el DDL equivalente en SQLite en memoria para comprobar sintaxis."""
    sql = generate_sql(
        model, "sqlite", project_name, include_database=False, include_drops=True
    )
    try:
        connection = sqlite3.connect(":memory:")
        connection.execute("PRAGMA foreign_keys = ON;")
        connection.executescript(sql)
        connection.close()
        return True, ""
    except sqlite3.Error as exc:
        return False, str(exc)


def static_sql_checks(sql: str, engine: str) -> List[str]:
    problems: List[str] = []
    if sql.count("(") != sql.count(")"):
        problems.append("Los parentesis no estan balanceados.")
    if "CREATE TABLE" not in sql:
        problems.append("El script no contiene ninguna instruccion CREATE TABLE.")
    if engine == "mysql" and "SERIAL" in sql.upper():
        problems.append("MySQL no admite el tipo SERIAL; usa INT AUTO_INCREMENT.")
    if engine == "postgresql" and "AUTO_INCREMENT" in sql.upper():
        problems.append("PostgreSQL no admite AUTO_INCREMENT; usa SERIAL o IDENTITY.")
    if engine == "postgresql" and "`" in sql:
        problems.append("PostgreSQL no admite identificadores con backticks.")
    if engine == "mysql" and '"' in sql:
        problems.append("MySQL no admite comillas dobles para identificadores.")
    if re.search(r"CREATE TABLE\s+\S+\s*\(\s*\)", sql, flags=re.IGNORECASE):
        problems.append("Hay una tabla sin columnas.")
    return problems


def kinds_compatible(a: str, b: str) -> bool:
    if a == b:
        return True
    groups = [NUMERIC_KINDS, TEXT_KINDS, TEMPORAL_KINDS]
    return any(a in group and b in group for group in groups)
