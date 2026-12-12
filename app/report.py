"""Reporte en Markdown del estado de un proyecto de modelado.

Dos entradas:
- ``build_report``: usado por los exportadores (proyecto, modelo, validacion).
- ``render``: usado por la API web a partir del snapshot del agente.
Ambas comparten el mismo formato.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

def build_report(
    project,
    model,
    validation: Dict[str, Any],
    sql: Dict[str, str],
    project_name: str = "agente_bd",
    llm_info: Optional[Dict[str, Any]] = None,
) -> str:
    """Adapta el estado del proyecto al mismo formato que ``render``."""
    snapshot: Dict[str, Any] = {
        "requirement": project.requirement,
        "engine": project.engine,
        "project_name": project_name,
        "stats": project.stats(),
        "entities": [_entity(entity) for entity in project.entities.values()],
        "relations": [_relation(project, relation) for relation in project.relations],
        "rules": list(project.rules),
        "assumptions": list(project.assumptions),
        "trace": [entry.to_dict() for entry in project.trace],
        "logical": model.to_dict(),
        "sql": dict(sql or {}),
        "validation": validation or {},
        "llm": llm_info or {"enabled": False, "provider": "local"},
    }
    return render(snapshot)


def _entity(entity) -> Dict[str, Any]:
    return {
        "key": entity.key,
        "name": entity.name,
        "weak": entity.weak,
        "owner": entity.owner,
        "origin": entity.origin,
        "pk": entity.pk_key,
        "attributes": [
            {
                "key": attr.key,
                "label": attr.label,
                "kind": attr.kind,
                "pk": attr.pk,
                "nullable": attr.nullable,
                "multivalued": attr.multivalued,
                "origin": attr.origin,
                "evidence": attr.evidence,
            }
            for attr in entity.attributes
        ],
    }


def _relation(project, relation) -> Dict[str, Any]:
    a = project.entities.get(relation.a)
    b = project.entities.get(relation.b)
    return {
        "a": relation.a,
        "b": relation.b,
        "a_name": a.name if a else relation.a,
        "b_name": b.name if b else relation.b,
        "cardinality": relation.cardinality,
        "label": relation.label,
        "origin": relation.origin,
        "weak": relation.weak,
        "attributes": [attr.label for attr in relation.attributes],
    }


LEVEL_LABEL = {
    "ok": "OK",
    "info": "Info",
    "warning": "Aviso",
    "error": "Error",
}

ORIGIN_LABEL = {
    "explicit": "explicito",
    "inferred": "inferido",
    "assumption": "supuesto",
}


def render(snapshot: Dict[str, Any]) -> str:
    """Genera el informe completo a partir del snapshot del agente."""
    lines: List[str] = []
    stats = snapshot.get("stats") or {}
    llm = snapshot.get("llm") or {}
    validation = snapshot.get("validation") or {}
    rubric = validation.get("rubric") or {}

    lines.append("# Informe de modelado de datos")
    lines.append("")
    lines.append("## Requerimiento")
    lines.append("")
    requirement = (snapshot.get("requirement") or "").strip()
    lines.append(requirement if requirement else "_Sin requerimiento._")
    lines.append("")

    lines.append("## Resumen")
    lines.append("")
    lines.append(f"- Entidades: **{stats.get('entities', 0)}**")
    lines.append(f"- Atributos: **{stats.get('attributes', 0)}**")
    lines.append(f"- Relaciones: **{stats.get('relations', 0)}** "
                 f"({stats.get('resolved_relations', 0)} con cardinalidad definida)")
    lines.append(f"- Reglas de negocio: **{stats.get('rules', 0)}**")
    lines.append(f"- Supuestos: **{stats.get('assumptions', 0)}**")
    lines.append(f"- Motor del script: **{snapshot.get('engine', 'mysql')}**")
    lines.append(
        f"- LLM: **{'activo (' + str(llm.get('provider')) + ')' if llm.get('enabled') else 'modo local por reglas'}**"
    )
    lines.append("")

    lines.append("## Modelo entidad-relacion")
    lines.append("")
    entities = snapshot.get("entities") or []
    if not entities:
        lines.append("_No se detectaron entidades._")
        lines.append("")
    for entity in entities:
        flags = []
        if entity.get("weak"):
            flags.append(f"debil, depende de `{entity.get('owner')}`")
        if entity.get("origin") != "explicit":
            flags.append(ORIGIN_LABEL.get(entity.get("origin", ""), entity.get("origin")))
        suffix = f" _({', '.join(flags)})_" if flags else ""
        lines.append(f"### {entity.get('name')}{suffix}")
        lines.append("")
        attributes = entity.get("attributes") or []
        if not attributes:
            lines.append("_Sin atributos: el agente propone una clave._")
            lines.append("")
            continue
        lines.append("| Atributo | Tipo | Clave | Nulo | Origen |")
        lines.append("| --- | --- | --- | --- | --- |")
        for attr in attributes:
            keys = []
            if attr.get("pk"):
                keys.append("PK")
            if attr.get("multivalued"):
                keys.append("multivaluado")
            lines.append(
                "| {label} (`{key}`) | {kind} | {keys} | {nullable} | {origin} |".format(
                    label=attr.get("label", ""),
                    key=attr.get("key", ""),
                    kind=attr.get("kind", ""),
                    keys=", ".join(keys) or "-",
                    nullable="si" if attr.get("nullable") else "no",
                    origin=ORIGIN_LABEL.get(attr.get("origin", ""), attr.get("origin", "")),
                )
            )
        lines.append("")

    relations = snapshot.get("relations") or []
    lines.append("## Relaciones")
    lines.append("")
    if not relations:
        lines.append("_No se detectaron relaciones._")
    else:
        lines.append("| Origen | Cardinalidad | Destino | Etiqueta | Origen del dato |")
        lines.append("| --- | --- | --- | --- | --- |")
        for relation in relations:
            lines.append(
                "| {a} | {card} | {b} | {label} | {origin} |".format(
                    a=relation.get("a"),
                    card=relation.get("cardinality"),
                    b=relation.get("b"),
                    label=relation.get("label"),
                    origin=ORIGIN_LABEL.get(relation.get("origin", ""), relation.get("origin")),
                )
            )
    lines.append("")

    rules = snapshot.get("rules") or []
    if rules:
        lines.append("## Reglas de negocio")
        lines.append("")
        for rule in rules:
            lines.append(f"- {rule}")
        lines.append("")

    assumptions = snapshot.get("assumptions") or []
    if assumptions:
        lines.append("## Supuestos a confirmar")
        lines.append("")
        for item in assumptions:
            lines.append(f"- {item}")
        lines.append("")

    logical = snapshot.get("logical") or {}
    lines.append("## Modelo relacional")
    lines.append("")
    tables = logical.get("tables") or []
    if not tables:
        lines.append("_Sin tablas generadas._")
        lines.append("")
    for table in tables:
        lines.append(f"### `{table.get('name')}` ({table.get('source')})")
        lines.append("")
        lines.append("| Columna | Tipo | PK | FK | Nulo | Unico |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for column in table.get("columns") or []:
            fk = (
                f"{column.get('fk_table')}.{column.get('fk_column')}"
                if column.get("fk_table")
                else "-"
            )
            lines.append(
                "| `{name}` | {kind} | {pk} | {fk} | {nullable} | {unique} |".format(
                    name=column.get("name"),
                    kind=column.get("kind"),
                    pk="si" if column.get("pk") else "-",
                    fk=fk,
                    nullable="si" if column.get("nullable") else "no",
                    unique="si" if column.get("unique") else "-",
                )
            )
        for note in table.get("notes") or []:
            lines.append("")
            lines.append(f"> {note}")
        lines.append("")

    lines.append(f"## Script SQL ({snapshot.get('engine', 'mysql')})")
    lines.append("")
    lines.append("```sql")
    lines.append(_selected_sql(snapshot))
    lines.append("```")
    lines.append("")

    lines.append("## Validacion")
    lines.append("")
    summary = validation.get("summary") or {}
    lines.append(
        "- Errores: **{e}** | Avisos: **{w}** | Correctos: **{o}**".format(
            e=summary.get("errors", 0),
            w=summary.get("warnings", 0),
            o=summary.get("ok", 0),
        )
    )
    lines.append("")
    for finding in validation.get("findings") or []:
        lines.append(
            f"- **[{LEVEL_LABEL.get(finding.get('level', ''), '?')}]** {finding.get('message')}"
        )
    lines.append("")

    lines.append("## Rubrica estimada")
    lines.append("")
    lines.append("| Criterio | Puntaje | Maximo | Retroalimentacion |")
    lines.append("| --- | --- | --- | --- |")
    for item in rubric.get("items") or []:
        lines.append(
            "| {label} | {score} | {max_score} | {feedback} |".format(
                label=item.get("label"),
                score=item.get("score"),
                max_score=item.get("max_score"),
                feedback=item.get("feedback", ""),
            )
        )
    lines.append("")
    lines.append(
        f"**Total estimado: {rubric.get('total', 0)} / {rubric.get('max', 28)}.** "
        f"{rubric.get('note', '')}"
    )
    lines.append("")

    trace = snapshot.get("trace") or []
    if trace:
        lines.append("## Trazabilidad")
        lines.append("")
        for entry in trace:
            lines.append(
                "- [{stage}] {message} _({origin})_".format(
                    stage=entry.get("stage", ""),
                    message=entry.get("message", ""),
                    origin=ORIGIN_LABEL.get(entry.get("origin", ""), entry.get("origin", "")),
                )
            )
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(
        "Generado por AgenteBD. Es una propuesta automatica: revisa el modelo, "
        "ejecuta el script en tu motor y justifica tus decisiones."
    )
    lines.append("")
    return "\n".join(lines)


def _selected_sql(snapshot: Dict[str, Any]) -> str:
    engine = snapshot.get("engine") or "mysql"
    sql = snapshot.get("sql") or {}
    if engine in sql:
        return sql[engine].rstrip()
    return (sql.get("mysql") or "").rstrip()
