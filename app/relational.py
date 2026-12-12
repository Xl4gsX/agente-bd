"""Transformacion del modelo conceptual a un modelo relacional normalizado.

Reglas aplicadas:
- cada entidad fuerte se convierte en una tabla con clave primaria;
- las relaciones 1:N agregan una clave foranea en el lado N;
- las relaciones 1:1 agregan una clave foranea con restriccion UNIQUE;
- las relaciones M:N se convierten en una entidad asociativa con clave compuesta;
- los atributos multivaluados se trasladan a una tabla hija (1FN);
- las entidades debiles reciben una clave compuesta por la del propietario.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from .lexicon import ENTITY_TERMS
from .model import (
    Attribute,
    Entity,
    LogicalColumn,
    LogicalModel,
    LogicalTable,
    Project,
    Relation,
)
from .text import display_term, humanize_column, snake

LABEL_TABLE = {
    "inscribe": "inscripcion",
    "cursa": "inscripcion",
    "estudia": "inscripcion",
    "presta": "prestamo",
    "compra": "compra",
    "vende": "venta",
    "reserva": "reservacion",
    "paga": "pago",
    "atiende": "atencion",
    "factura": "factura",
    "agenda": "cita",
    "alquila": "renta",
    "renta": "renta",
}


def build_logical(project: Project) -> LogicalModel:
    model = LogicalModel()
    entity_tables: Dict[str, LogicalTable] = {}

    for entity in project.entities.values():
        table = _entity_table(project, entity)
        table.name = _unique_table_name(model, table.name)
        model.tables.append(table)
        entity_tables[entity.key] = table

    _handle_weak_entities(project, model, entity_tables)
    _resolve_fk_like_columns(project, entity_tables)

    for entity in project.entities.values():
        parent = entity_tables.get(entity.key)
        if parent is None:
            continue
        for attr in entity.attributes:
            if attr.multivalued:
                _multivalued_table(project, model, parent, attr)

    for relation in project.relations:
        if relation.a not in entity_tables or relation.b not in entity_tables:
            project.assume(
                f"No se pudo convertir la relacion {relation.a}-{relation.b}: falta una entidad."
            )
            continue
        if relation.cardinality == "M:N":
            _many_to_many(project, model, relation, entity_tables)
        elif relation.cardinality == "1:1":
            _one_to_one(project, relation, entity_tables)
        else:
            _one_to_many(project, relation, entity_tables)

    for table in model.tables:
        _reorder_columns(table)
        for column in table.columns:
            if column.fk_table and not column.fk_column:
                parent = model.table(column.fk_table)
                if parent and parent.pk:
                    column.fk_column = parent.pk[0]

    model.notes.append(
        "Modelo logico generado con reglas de normalizacion y claves foraneas."
    )
    return model


# ---------------------------------------------------------------------------
# Entidades
# ---------------------------------------------------------------------------
def _entity_table(project: Project, entity: Entity) -> LogicalTable:
    table = LogicalTable(
        name=snake(entity.key),
        label=entity.name,
        source="entity",
        origin=entity.origin,
    )

    for attr in entity.attributes:
        if attr.multivalued:
            table.notes.append(
                f"El atributo multivaluado '{attr.label}' se traslada a una tabla hija (1FN)."
            )
            continue
        table.columns.append(
            LogicalColumn(
                name=attr.key,
                label=attr.label,
                kind=attr.kind,
                pk=attr.pk,
                nullable=attr.nullable,
                origin=attr.origin,
                note=attr.evidence,
            )
        )

    pk_name = _resolve_primary_key(project, entity, table)
    if pk_name:
        table.pk = [pk_name]
        column = table.column(pk_name)
        if column:
            column.pk = True
            column.nullable = False
    if not table.columns:
        table.notes.append("La entidad no tenia atributos; se agrego un identificador.")
    if entity.weak:
        table.notes.append(
            f"Entidad debil: su clave depende de {display_term(entity.owner)}."
        )
    return table


def _resolve_primary_key(project: Project, entity: Entity, table: LogicalTable) -> str:
    if entity.pk_key:
        column = table.column(entity.pk_key)
        if column:
            return column.name

    for column in table.columns:
        if column.pk:
            return column.name

    for column in table.columns:
        if column.name in {"id", "identificador"} or column.name in {
            "matricula",
            "codigo",
            "clave",
            "folio",
            "rfc",
            "curp",
            "isbn",
            "placa",
            "sku",
        }:
            return column.name

    name = _unique_column_name(table, f"id_{table.name}")
    table.columns.insert(
        0,
        LogicalColumn(
            name=name,
            label=display_term(name),
            kind="id",
            pk=True,
            nullable=False,
            autoincrement=True,
            origin="assumption",
            note="Clave primaria sintetica propuesta por el agente.",
        ),
    )
    project.assume(
        f"Se agrego la clave primaria sintetica '{name}' a {entity.name}; "
        "el estudiante debe confirmar si existe un identificador natural."
    )
    return name


# ---------------------------------------------------------------------------
# Atributos multivaluados
# ---------------------------------------------------------------------------
def _multivalued_table(
    project: Project, model: LogicalModel, parent: LogicalTable, attr: Attribute
) -> None:
    if not parent.pk:
        return
    base = f"{parent.name}_{attr.key}"
    name = _unique_table_name(model, base)
    table = LogicalTable(
        name=name,
        label=f"{parent.label} - {attr.label}",
        source="multivalued",
        origin="inferred",
    )
    fk_cols = _add_fk_columns(table, parent, nullable=False, pk=True)
    value_col = _unique_column_name(table, attr.key)
    table.columns.append(
        LogicalColumn(
            name=value_col,
            label=attr.label,
            kind=attr.kind if attr.kind != "id" else "text",
            pk=True,
            nullable=False,
            origin="inferred",
            note="Valor del atributo multivaluado.",
        )
    )
    table.pk = fk_cols + [value_col]
    table.notes.append(
        "Tabla creada para cumplir la 1FN: un registro puede tener varios valores."
    )
    model.tables.append(table)
    project.assume(
        f"El atributo '{attr.label}' de {parent.label} se modelo como tabla hija '{name}'."
    )


# ---------------------------------------------------------------------------
# Relaciones
# ---------------------------------------------------------------------------
def _one_to_many(
    project: Project, relation: Relation, tables: Dict[str, LogicalTable]
) -> None:
    a_table = tables[relation.a]
    b_table = tables[relation.b]
    nullable = relation.participation_b != "total"
    _add_fk_columns(b_table, a_table, nullable=nullable, pk=False)
    b_table.notes.append(
        f"Clave foranea hacia {a_table.label} por la relacion '{relation.label}' (1:N)."
    )
    if relation.weak:
        project.log(
            "modelo",
            f"La relacion debil {a_table.label}-{b_table.label} se resolvio con clave foranea.",
            "inferred",
        )


def _one_to_one(
    project: Project, relation: Relation, tables: Dict[str, LogicalTable]
) -> None:
    a_table = tables[relation.a]
    b_table = tables[relation.b]
    cols = _add_fk_columns(b_table, a_table, nullable=True, pk=False)
    for name in cols:
        column = b_table.column(name)
        if column:
            column.unique = True
    b_table.notes.append(
        f"Relacion 1:1 con {a_table.label}; la clave foranea tiene restriccion UNIQUE."
    )
    project.assume(
        f"En la relacion 1:1 {a_table.label}-{b_table.label} se coloco la clave foranea "
        f"en {b_table.label}; puede cambiarse al lado opcional."
    )


def _many_to_many(
    project: Project,
    model: LogicalModel,
    relation: Relation,
    tables: Dict[str, LogicalTable],
) -> None:
    a_table = tables[relation.a]
    b_table = tables[relation.b]
    base = _associative_name(relation, a_table, b_table)
    name = _unique_table_name(model, base)
    table = LogicalTable(
        name=name,
        label=_assoc_label(relation, a_table, b_table),
        source="associative",
        origin="inferred",
    )

    if relation.a == relation.b:
        fk_a = _add_fk_columns(table, a_table, nullable=False, pk=True, prefix="origen")
        fk_b = _add_fk_columns(table, b_table, nullable=False, pk=True, prefix="destino")
    else:
        fk_a = _add_fk_columns(table, a_table, nullable=False, pk=True)
        fk_b = _add_fk_columns(table, b_table, nullable=False, pk=True)

    for attr in relation.attributes:
        column_name = _unique_column_name(table, attr.key)
        table.columns.append(
            LogicalColumn(
                name=column_name,
                label=attr.label,
                kind=attr.kind,
                nullable=attr.nullable,
                origin=attr.origin,
                note=attr.evidence,
            )
        )

    table.pk = fk_a + fk_b
    table.notes.append(
        f"Entidad asociativa generada por la relacion M:N '{relation.label}'."
    )
    if relation.attributes:
        table.notes.append(
            "Incluye atributos propios de la relacion: "
            + ", ".join(a.label for a in relation.attributes)
            + "."
        )
    model.tables.append(table)
    project.assume(
        f"La relacion M:N {a_table.label}-{b_table.label} se convirtio en la tabla "
        f"'{name}' con clave compuesta."
    )


def _associative_name(
    relation: Relation, a_table: LogicalTable, b_table: LogicalTable
) -> str:
    mapped = LABEL_TABLE.get(relation.label, "")
    if mapped and snake(mapped) not in {a_table.name, b_table.name}:
        return snake(mapped)
    return f"{a_table.name}_{b_table.name}"


def _assoc_label(relation: Relation, a_table: LogicalTable, b_table: LogicalTable) -> str:
    return f"{a_table.label} - {b_table.label} ({relation.label})"


# ---------------------------------------------------------------------------
# Claves foraneas
# ---------------------------------------------------------------------------
def _add_fk_columns(
    table: LogicalTable,
    parent: LogicalTable,
    nullable: bool,
    pk: bool,
    prefix: str = "",
) -> List[str]:
    names: List[str] = []
    if not parent.pk:
        return names
    for pk_name in parent.pk:
        parent_col = parent.column(pk_name)
        if parent_col is None:
            continue
        base = _fk_name(parent, parent_col, prefix)
        existing = table.column(base)
        if existing:
            existing.fk_table = parent.name
            existing.fk_column = pk_name
            existing.kind = parent_col.kind
            if pk:
                existing.pk = True
                existing.nullable = False
            elif nullable:
                existing.nullable = True
            names.append(base)
            continue
        column = LogicalColumn(
            name=base,
            label=humanize_column(base),
            kind=parent_col.kind,
            pk=pk,
            nullable=(nullable and not pk),
            fk_table=parent.name,
            fk_column=pk_name,
            origin="inferred",
            note=f"Clave foranea hacia {parent.label}.{pk_name}.",
        )
        table.columns.append(column)
        names.append(base)
    return names


def _fk_name(parent: LogicalTable, parent_col: LogicalColumn, prefix: str) -> str:
    if parent_col.name.startswith("id_") or parent_col.name == "id":
        base = parent_col.name
    else:
        base = f"{parent.name}_{parent_col.name}"
    if prefix:
        base = f"{base}_{prefix}"
    return snake(base)


def _resolve_fk_like_columns(
    project: Project, tables: Dict[str, LogicalTable]
) -> None:
    """Detecta columnas como id_cliente o cliente_id y las marca como FK.

    Una columna no puede referenciar su propia tabla: eso ocurre cuando la PK
    se llama igual que la entidad (``tienda.id_tienda``) y generaria una clave
    foranea de la PK hacia si misma.
    """
    for entity_key, table in tables.items():
        for column in table.columns:
            if column.fk_table or column.name in table.pk:
                continue
            target = _fk_target(column.name, project)
            if not target or target == entity_key:
                continue
            target_table = tables.get(target)
            if target_table is None or not target_table.pk:
                continue
            parent_col = target_table.column(target_table.pk[0])
            if parent_col is None:
                continue
            column.fk_table = target_table.name
            column.fk_column = parent_col.name
            column.kind = parent_col.kind
            column.note = (
                f"Columna detectada como clave foranea hacia {target_table.label}."
            )


def _fk_target(column_name: str, project: Project) -> Optional[str]:
    if column_name.startswith("id_"):
        candidate = column_name[3:]
        if candidate in project.entities:
            return candidate
    if column_name.endswith("_id"):
        candidate = column_name[:-3]
        if candidate in project.entities:
            return candidate
    return None


# ---------------------------------------------------------------------------
# Entidades debiles
# ---------------------------------------------------------------------------
def _handle_weak_entities(
    project: Project, model: LogicalModel, tables: Dict[str, LogicalTable]
) -> None:
    pending = [e for e in project.entities.values() if e.weak and e.owner]
    handled: set = set()
    while pending:
        progressed = False
        for entity in list(pending):
            owner = project.entities.get(entity.owner)
            if owner is not None and owner.weak and owner.key not in handled:
                continue
            _apply_weak_entity(project, entity, tables)
            handled.add(entity.key)
            pending.remove(entity)
            progressed = True
        if not progressed:
            break


def _apply_weak_entity(
    project: Project, entity: Entity, tables: Dict[str, LogicalTable]
) -> None:
    owner_table = tables.get(entity.owner)
    table = tables.get(entity.key)
    if owner_table is None or table is None:
        return
    if owner_table is table:
        return
    fk_cols = _add_fk_columns(table, owner_table, nullable=False, pk=False)
    partial = _partial_key(project, entity, table)
    if not partial:
        return
    partial_col = table.column(partial)
    if partial_col is None:
        return
    for column in table.columns:
        column.pk = False
        column.autoincrement = False
    for name in fk_cols:
        column = table.column(name)
        if column:
            column.pk = True
            column.nullable = False
    partial_col.pk = True
    partial_col.nullable = False
    table.pk = fk_cols + [partial]
    table.notes.append(
        "Entidad debil: clave primaria compuesta por la clave del propietario "
        f"({owner_table.label}) y la clave parcial '{partial_col.label}'."
    )
    project.assume(
        f"La entidad debil {entity.name} usa una clave compuesta con "
        f"{owner_table.label}.{owner_table.pk[0]} y '{partial_col.label}'."
    )


def _partial_key(project: Project, entity: Entity, table: LogicalTable) -> str:
    if entity.pk_key and table.column(entity.pk_key):
        return entity.pk_key
    for name in ("numero", "codigo", "clave", "folio"):
        if table.column(name):
            return name
    for column in table.columns:
        if column.pk and not column.fk_table:
            return column.name
    name = _unique_column_name(table, f"numero_{table.name}")
    table.columns.append(
        LogicalColumn(
            name=name,
            label=display_term(name),
            kind="int",
            pk=True,
            nullable=False,
            origin="assumption",
            note="Clave parcial propuesta para la entidad debil.",
        )
    )
    project.assume(
        f"Se propuso la clave parcial '{name}' para la entidad debil {entity.name}."
    )
    return name


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def _reorder_columns(table: LogicalTable) -> None:
    def key(column: LogicalColumn) -> int:
        if column.pk:
            return 0
        if column.fk_table:
            return 1
        return 2

    table.columns.sort(key=key)


def _unique_column_name(table: LogicalTable, base: str) -> str:
    base = snake(base) or "columna"
    names = {c.name for c in table.columns}
    if base not in names:
        return base
    index = 2
    while f"{base}_{index}" in names:
        index += 1
    return f"{base}_{index}"


def _unique_table_name(model: LogicalModel, base: str) -> str:
    base = snake(base) or "tabla"
    names = {t.name for t in model.tables}
    if base not in names:
        return base
    index = 2
    while f"{base}_{index}" in names:
        index += 1
    return f"{base}_{index}"
