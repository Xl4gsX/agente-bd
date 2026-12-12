"""Integraciones de salida: archivos para Dia, MySQL Workbench y reporte."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Optional

from .er import ERDiagram
from .exporters import to_dia, to_dot, to_svg
from .model import LogicalModel, Project
from .report import build_report
from .sql import generate_all_sql

README_EXPORT = """Archivos generados por AgenteBD
================================

modelo.dia
    Diagrama E-R para Dia. Abrilo con Dia; si tu version no lo reconoce,
    importa modelo.svg.

modelo.svg
    Diagrama vectorial de respaldo. Dia, Inkscape y un navegador pueden abrirlo.

modelo.dot
    Fuente Graphviz. Util para generar imagenes con: dot -Tpng modelo.dot -o modelo.png

esquema_mysql.sql
    Script completo para MySQL (incluye CREATE DATABASE y USE).

esquema_postgresql.sql
    Script para PostgreSQL (esquema y comentarios).

esquema_sqlite.sql
    Script reducido para pruebas locales en SQLite.

modelo_mysql_workbench.sql
    Solo DDL, sin INSERT ni CREATE DATABASE. Usalo en MySQL Workbench con:
    File > Import > Reverse Engineer MySQL Create Script...

reporte.md
    Reporte con entidades, relaciones, modelo logico, validacion y rubrica.

resumen.json
    Datos del modelo en JSON para integraciones o revision automatica.

Recordatorio: el modelo es una propuesta automatica. Revisa cardinalidades,
claves y reglas antes de entregarlo.
"""


def export_all(
    project: Project,
    model: LogicalModel,
    validation: Dict[str, object],
    sql: Dict[str, str],
    diagram: ERDiagram,
    outdir: Path | str,
    project_name: str = "agente_bd",
    llm_info: Optional[Dict[str, object]] = None,
) -> Dict[str, str]:
    directory = Path(outdir)
    directory.mkdir(parents=True, exist_ok=True)

    if not sql:
        sql = generate_all_sql(model, project_name)

    files: Dict[str, Path] = {
        "dia": directory / "modelo.dia",
        "svg": directory / "modelo.svg",
        "dot": directory / "modelo.dot",
        "mysql": directory / "esquema_mysql.sql",
        "postgresql": directory / "esquema_postgresql.sql",
        "sqlite": directory / "esquema_sqlite.sql",
        "workbench": directory / "modelo_mysql_workbench.sql",
        "report": directory / "reporte.md",
        "summary": directory / "resumen.json",
        "readme": directory / "LEEME.txt",
    }

    files["dia"].write_bytes(to_dia(diagram))
    files["svg"].write_text(to_svg(diagram), encoding="utf-8")
    files["dot"].write_text(to_dot(diagram), encoding="utf-8")
    files["mysql"].write_text(sql.get("mysql", ""), encoding="utf-8")
    files["postgresql"].write_text(sql.get("postgresql", ""), encoding="utf-8")
    files["sqlite"].write_text(sql.get("sqlite", ""), encoding="utf-8")
    files["workbench"].write_text(sql.get("workbench", ""), encoding="utf-8")
    files["report"].write_text(
        build_report(project, model, validation, sql, project_name, llm_info),
        encoding="utf-8",
    )
    files["summary"].write_text(
        json.dumps(
            {
                "project_name": project_name,
                "requirement": project.requirement,
                "stats": project.stats(),
                "entities": [
                    {
                        "key": entity.key,
                        "name": entity.name,
                        "weak": entity.weak,
                        "owner": entity.owner,
                        "attributes": [
                            {
                                "key": attr.key,
                                "label": attr.label,
                                "kind": attr.kind,
                                "pk": attr.pk,
                                "multivalued": attr.multivalued,
                                "origin": attr.origin,
                            }
                            for attr in entity.attributes
                        ],
                    }
                    for entity in project.entities.values()
                ],
                "relations": [
                    {
                        "a": relation.a,
                        "b": relation.b,
                        "cardinality": relation.cardinality,
                        "label": relation.label,
                        "origin": relation.origin,
                    }
                    for relation in project.relations
                ],
                "rules": project.rules,
                "assumptions": project.assumptions,
                "logical": model.to_dict(),
                "validation": validation,
                "llm": llm_info or {},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    files["readme"].write_text(README_EXPORT, encoding="utf-8")

    return {key: str(path) for key, path in files.items()}


def workbench_instructions() -> str:
    return (
        "Abre MySQL Workbench y usa File > Import > Reverse Engineer MySQL "
        "Create Script... con el archivo modelo_mysql_workbench.sql."
    )
