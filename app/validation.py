"""Validacion del modelo logico y estimacion con la rubrica de la investigacion.

Las comprobaciones combinan reglas estructurales (claves, integridad referencial,
nombres), heuristicas de normalizacion (1FN, 2FN, 3FN) y la ejecucion real del
DDL equivalente en SQLite. La rubrica de 7 criterios (0 a 4, maximo 28 puntos)
es una estimacion automatica, no una calificacion oficial.
"""

from __future__ import annotations

from typing import Dict, List, Sequence

from .lexicon import MULTIVALUED_ATTRIBUTES, SQL_RESERVED
from .model import Finding, LogicalColumn, LogicalModel, LogicalTable, Project, RubricItem
from .sql import (
    generate_sql,
    kinds_compatible,
    static_sql_checks,
    validate_sqlite,
)

GENERIC_DUPLICATES = {
    "fecha",
    "estado",
    "activo",
    "observaciones",
    "comentarios",
    "descripcion",
    "tipo",
    "creado_en",
    "actualizado_en",
}

RUBRIC_LABELS = [
    ("entidades", "Identificación de entidades"),
    ("atributos", "Definición de atributos"),
    ("cardinalidades", "Cardinalidades y relaciones"),
    ("normalizacion", "Cumplimiento de normalización"),
    ("claves", "Definición de claves PK/FK"),
    ("sql", "Generación de script SQL (DDL)"),
    ("justificacion", "Explicación y justificación"),
]


def validate(
    project: Project, model: LogicalModel, engine: str = "mysql"
) -> Dict[str, object]:
    findings: List[Finding] = []

    _structural_checks(project, model, findings)
    _normalization_checks(project, model, findings)
    _naming_checks(model, findings)

    sql_mysql = generate_sql(model, "mysql", "validacion", include_database=False)
    sql_pg = generate_sql(model, "postgresql", "validacion", include_database=False)
    sql_ok, sql_error = validate_sqlite(model, "validacion")
    if sql_ok:
        findings.append(
            Finding(
                "ok",
                "sql.ejecucion",
                "El DDL equivalente se ejecuto correctamente en SQLite en memoria.",
                "sql",
            )
        )
    else:
        findings.append(
            Finding(
                "error",
                "sql.ejecucion",
                f"El DDL equivalente fallo al ejecutarse: {sql_error}",
                "sql",
            )
        )
    for problem in static_sql_checks(sql_mysql, "mysql"):
        findings.append(Finding("warning", "sql.mysql", problem, "sql"))
    for problem in static_sql_checks(sql_pg, "postgresql"):
        findings.append(Finding("warning", "sql.postgresql", problem, "sql"))

    findings.append(
        Finding(
            "info",
            "sql.alcance",
            "La validacion en SQLite comprueba la estructura; ejecuta el script en "
            "MySQL o PostgreSQL para confirmar el dialecto y las restricciones.",
            "sql",
        )
    )

    rubric = _rubric(project, model, findings, sql_ok)
    total = sum(item.score for item in rubric)
    summary = {
        "errors": sum(1 for f in findings if f.level == "error"),
        "warnings": sum(1 for f in findings if f.level == "warning"),
        "infos": sum(1 for f in findings if f.level == "info"),
        "ok": sum(1 for f in findings if f.level == "ok"),
        "sql_ok": sql_ok,
        "sql_error": sql_error,
        "total_score": round(total, 2),
        "max_score": 28,
    }
    return {
        "engine": engine,
        "findings": [f.to_dict() for f in findings],
        "summary": summary,
        "rubric": {
            "items": [item.to_dict() for item in rubric],
            "total": round(total, 2),
            "max": 28,
            "note": "Estimacion automatica basada en el modelo generado; no sustituye la rubrica docente.",
        },
    }


# ---------------------------------------------------------------------------
# Comprobaciones estructurales
# ---------------------------------------------------------------------------
def _structural_checks(
    project: Project, model: LogicalModel, findings: List[Finding]
) -> None:
    if not model.tables:
        findings.append(
            Finding("error", "modelo.vacio", "No hay tablas en el modelo logico.", "modelo")
        )
        return

    names = [t.name for t in model.tables]
    for duplicate in sorted({n for n in names if names.count(n) > 1}):
        findings.append(
            Finding("error", "tabla.duplicada", f"La tabla '{duplicate}' esta repetida.", duplicate)
        )

    for table in model.tables:
        if not table.columns:
            findings.append(
                Finding("error", "tabla.vacia", f"La tabla '{table.name}' no tiene columnas.", table.name)
            )
        if not table.pk:
            findings.append(
                Finding(
                    "error",
                    "pk.ausente",
                    f"La tabla '{table.name}' no tiene clave primaria.",
                    table.name,
                )
            )
        else:
            for pk in table.pk:
                column = table.column(pk)
                if column is None:
                    findings.append(
                        Finding(
                            "error",
                            "pk.invalida",
                            f"La clave primaria '{pk}' no existe en '{table.name}'.",
                            table.name,
                        )
                    )
                elif column.nullable:
                    findings.append(
                        Finding(
                            "error",
                            "pk.nula",
                            f"La columna de clave primaria '{pk}' permite NULL.",
                            table.name,
                        )
                    )
        seen: set = set()
        for column in table.columns:
            if column.name in seen:
                findings.append(
                    Finding(
                        "error",
                        "columna.duplicada",
                        f"La columna '{column.name}' esta repetida en '{table.name}'.",
                        table.name,
                    )
                )
            seen.add(column.name)
            if column.autoincrement and column.kind not in {"id", "int"}:
                findings.append(
                    Finding(
                        "warning",
                        "autoincremento.tipo",
                        f"La columna '{column.name}' usa autoincremento con tipo no entero.",
                        table.name,
                    )
                )

    by_name = {t.name: t for t in model.tables}
    for table in model.tables:
        for column in table.columns:
            if not column.fk_table:
                continue
            parent = by_name.get(column.fk_table)
            if parent is None:
                findings.append(
                    Finding(
                        "error",
                        "fk.tabla",
                        f"La FK '{column.name}' de '{table.name}' apunta a una tabla inexistente "
                        f"('{column.fk_table}').",
                        table.name,
                    )
                )
                continue
            parent_col = parent.column(column.fk_column)
            if parent_col is None:
                findings.append(
                    Finding(
                        "error",
                        "fk.columna",
                        f"La FK '{column.name}' de '{table.name}' apunta a la columna inexistente "
                        f"'{column.fk_column}' en '{parent.name}'.",
                        table.name,
                    )
                )
                continue
            if parent_col.name not in parent.pk:
                findings.append(
                    Finding(
                        "warning",
                        "fk.no_pk",
                        f"La FK '{column.name}' referencia una columna que no es clave primaria "
                        f"en '{parent.name}'.",
                        table.name,
                    )
                )
            if not kinds_compatible(column.kind, parent_col.kind):
                findings.append(
                    Finding(
                        "warning",
                        "fk.tipo",
                        f"La FK '{column.name}' ({column.kind}) y la columna referenciada "
                        f"'{parent.name}.{parent_col.name}' ({parent_col.kind}) tienen tipos "
                        "posiblemente incompatibles.",
                        table.name,
                    )
                )

    for relation in project.relations:
        if relation.cardinality == "?":
            findings.append(
                Finding(
                    "warning",
                    "cardinalidad.pendiente",
                    f"La relacion {relation.a}-{relation.b} no tiene cardinalidad confirmada.",
                    f"{relation.a}:{relation.b}",
                )
            )


# ---------------------------------------------------------------------------
# Normalizacion
# ---------------------------------------------------------------------------
def _normalization_checks(
    project: Project, model: LogicalModel, findings: List[Finding]
) -> None:
    table_names = {t.name for t in model.tables}

    # 1FN: atributos multivaluados
    for entity in project.entities.values():
        for attr in entity.attributes:
            if not attr.multivalued:
                continue
            expected = f"{entity.key}_{attr.key}"
            if not any(name.startswith(expected) for name in table_names):
                findings.append(
                    Finding(
                        "warning",
                        "1fn.multivaluado",
                        f"El atributo '{attr.label}' de {entity.name} parece multivaluado y "
                        "no tiene tabla hija; revisa la 1FN.",
                        entity.key,
                    )
                )
    for table in model.tables:
        for column in table.columns:
            if _looks_multivalued(column, table, model):
                findings.append(
                    Finding(
                        "warning",
                        "1fn.posible",
                        f"La columna '{table.name}.{column.name}' parece contener varios valores; "
                        "si es asi, se requiere una tabla hija para cumplir la 1FN.",
                        table.name,
                    )
                )

    # 2FN: dependencias parciales en tablas con PK compuesta
    for table in model.tables:
        if len(table.pk) < 2:
            continue
        referenced = {
            c.fk_table: c for c in table.columns if c.fk_table and c.fk_table in table_names
        }
        for column in table.columns:
            if column.name in table.pk or column.fk_table:
                continue
            for parent_name in referenced:
                if _depends_on_part(column.name, parent_name):
                    findings.append(
                        Finding(
                            "warning",
                            "2fn.dependencia_parcial",
                            f"En '{table.name}', la columna '{column.name}' parece depender solo "
                            f"de '{parent_name}', no de toda la clave compuesta (2FN).",
                            table.name,
                        )
                    )

    # 3FN: dependencias transitivas y redundancia
    column_owners: Dict[str, List[str]] = {}
    for table in model.tables:
        for column in table.columns:
            if column.name in table.pk or column.fk_table:
                continue
            if column.name in GENERIC_DUPLICATES:
                continue
            column_owners.setdefault(column.name, []).append(table.name)
    for name, owners in column_owners.items():
        if len(owners) > 1:
            findings.append(
                Finding(
                    "warning",
                    "3fn.redundancia",
                    f"La columna '{name}' aparece en varias tablas ({', '.join(sorted(set(owners)))}); "
                    "revisa si hay redundancia (3FN).",
                    name,
                )
            )

    for table in model.tables:
        referenced = {c.fk_table for c in table.columns if c.fk_table}
        for column in table.columns:
            if column.name in table.pk or column.fk_table:
                continue
            for parent_name in referenced:
                if _depends_on_part(column.name, parent_name):
                    findings.append(
                        Finding(
                            "warning",
                            "3fn.transitiva",
                            f"La columna '{table.name}.{column.name}' parece repetir un dato de "
                            f"'{parent_name}'; usa la clave foranea en lugar de copiar el atributo.",
                            table.name,
                        )
                    )

    if not findings:
        findings.append(
            Finding(
                "ok",
                "normalizacion",
                "No se detectaron problemas evidentes de 1FN, 2FN o 3FN con las heuristicas.",
                "normalizacion",
            )
        )


def _looks_multivalued(
    column: LogicalColumn, table: LogicalTable, model: LogicalModel
) -> bool:
    singular = column.name[:-1] if column.name.endswith("s") else column.name
    if column.name.endswith("s") and singular in MULTIVALUED_ATTRIBUTES:
        child = any(
            t.name.startswith(f"{table.name}_{singular}") for t in model.tables
        )
        return not child
    if column.name.startswith("lista_") or column.name.endswith("_lista"):
        return True
    return False


def _depends_on_part(column_name: str, parent_name: str) -> bool:
    parent = parent_name.lower()
    if len(parent) < 3:
        return False
    if column_name.startswith(parent + "_") or column_name.endswith("_" + parent):
        return True
    return f"_{parent}_" in f"_{column_name}_"


# ---------------------------------------------------------------------------
# Nombres
# ---------------------------------------------------------------------------
def _naming_checks(model: LogicalModel, findings: List[Finding]) -> None:
    for table in model.tables:
        if not _valid_identifier(table.name):
            findings.append(
                Finding(
                    "warning",
                    "nombre.tabla",
                    f"El nombre de tabla '{table.name}' no esta en snake_case ASCII.",
                    table.name,
                )
            )
        if table.name in SQL_RESERVED:
            findings.append(
                Finding(
                    "warning",
                    "nombre.reservado",
                    f"El nombre de tabla '{table.name}' es una palabra reservada de SQL.",
                    table.name,
                )
            )
        if len(table.name) > 63:
            findings.append(
                Finding(
                    "warning",
                    "nombre.largo",
                    f"El nombre de tabla '{table.name}' supera 63 caracteres.",
                    table.name,
                )
            )
        for column in table.columns:
            if not _valid_identifier(column.name):
                findings.append(
                    Finding(
                        "warning",
                        "nombre.columna",
                        f"La columna '{table.name}.{column.name}' no esta en snake_case ASCII.",
                        table.name,
                    )
                )
            if column.name in SQL_RESERVED:
                findings.append(
                    Finding(
                        "warning",
                        "nombre.reservado",
                        f"La columna '{table.name}.{column.name}' es una palabra reservada de SQL.",
                        table.name,
                    )
                )


def _valid_identifier(name: str) -> bool:
    import re

    return bool(re.fullmatch(r"[a-z][a-z0-9_]*", name or ""))


# ---------------------------------------------------------------------------
# Rubrica
# ---------------------------------------------------------------------------
def _rubric(
    project: Project,
    model: LogicalModel,
    findings: Sequence[Finding],
    sql_ok: bool,
) -> List[RubricItem]:
    items: List[RubricItem] = []
    scores: Dict[str, float] = {}

    entity_count = len(project.entities)
    entities_with_attrs = sum(1 for e in project.entities.values() if e.attributes)
    if entity_count == 0:
        scores["entidades"] = 0.0
        feedback = "No se identificaron entidades."
    else:
        penalty = sum(1 for e in project.entities.values() if not e.attributes)
        scores["entidades"] = max(0.0, 4.0 - penalty)
        feedback = (
            f"{entities_with_attrs} de {entity_count} entidades tienen atributos explicitos."
        )
    items.append(RubricItem("entidades", RUBRIC_LABELS[0][1], scores["entidades"], feedback=feedback))

    if entity_count == 0:
        scores["atributos"] = 0.0
        feedback = "Sin entidades no se pueden evaluar atributos."
    else:
        rich = sum(1 for e in project.entities.values() if len(e.attributes) >= 2)
        scores["atributos"] = round(4.0 * rich / entity_count, 2)
        feedback = f"{rich} de {entity_count} entidades tienen al menos dos atributos."
    items.append(RubricItem("atributos", RUBRIC_LABELS[1][1], scores["atributos"], feedback=feedback))

    total_rel = len(project.relations)
    resolved = sum(1 for r in project.relations if r.cardinality != "?")
    if total_rel == 0:
        scores["cardinalidades"] = 0.0
        feedback = "No se identificaron relaciones."
    else:
        scores["cardinalidades"] = round(4.0 * resolved / total_rel, 2)
        feedback = f"{resolved} de {total_rel} relaciones tienen cardinalidad definida."
    items.append(
        RubricItem("cardinalidades", RUBRIC_LABELS[2][1], scores["cardinalidades"], feedback=feedback)
    )

    has_model = bool(model.tables)
    normalization = [f for f in findings if f.code.startswith(("1fn", "2fn", "3fn"))]
    if not has_model:
        scores["normalizacion"] = 0.0
        feedback = "No hay un modelo logico que evaluar."
    else:
        score_norm = 4.0
        for finding in normalization:
            score_norm -= 1.5 if finding.level == "error" else 1.0
        scores["normalizacion"] = max(0.0, round(score_norm, 2))
        feedback = (
            "Sin alertas de normalizacion."
            if not normalization
            else f"{len(normalization)} alerta(s) de normalizacion por revisar."
        )
    items.append(
        RubricItem("normalizacion", RUBRIC_LABELS[3][1], scores["normalizacion"], feedback=feedback)
    )

    key_issues = [
        f
        for f in findings
        if f.code.startswith(("pk.", "fk.")) and f.level in {"error", "warning"}
    ]
    if not has_model:
        scores["claves"] = 0.0
        feedback = "No hay tablas con claves que evaluar."
    else:
        scores["claves"] = max(0.0, round(4.0 - len(key_issues), 2))
        feedback = (
            "Todas las tablas tienen PK y las FK son consistentes."
            if not key_issues
            else f"{len(key_issues)} problema(s) de claves por corregir."
        )
    items.append(RubricItem("claves", RUBRIC_LABELS[4][1], scores["claves"], feedback=feedback))

    sql_problems = [f for f in findings if f.code.startswith("sql.") and f.level in {"error", "warning"}]
    if not sql_ok:
        scores["sql"] = 0.0
        feedback = "El script no se pudo ejecutar en el motor de prueba."
    elif sql_problems:
        scores["sql"] = 2.0
        feedback = "El script se ejecuta, pero hay advertencias de dialecto o estructura."
    else:
        scores["sql"] = 4.0
        feedback = "El DDL se ejecuto sin errores en la prueba estructural."
    items.append(RubricItem("sql", RUBRIC_LABELS[5][1], scores["sql"], feedback=feedback))

    decisions = len(project.trace)
    assumptions = len(project.assumptions)
    rules = len(project.rules)
    score_just = min(4.0, 1.0 + 0.35 * decisions + 0.3 * assumptions + 0.35 * rules)
    scores["justificacion"] = round(score_just, 2)
    items.append(
        RubricItem(
            "justificacion",
            RUBRIC_LABELS[6][1],
            scores["justificacion"],
            feedback=(
                f"Se documentaron {decisions} decisiones, {assumptions} supuestos y "
                f"{rules} reglas de negocio. El estudiante debe justificar con sus palabras."
            ),
        )
    )

    return items


def suggestions(findings: Sequence[Finding], limit: int = 5) -> List[str]:
    priority = {"error": 0, "warning": 1, "info": 2, "ok": 3}
    ordered = sorted(findings, key=lambda f: priority.get(f.level, 9))
    return [f.message for f in ordered if f.level in {"error", "warning"}][:limit]
