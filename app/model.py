"""Modelo intermedio del agente: entidades, relaciones, preguntas y proyecto."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .text import display_term, snake


@dataclass
class Attribute:
    key: str
    label: str
    kind: str = "text"
    pk: bool = False
    nullable: bool = True
    multivalued: bool = False
    origin: str = "explicit"  # explicit | inferred | assumption
    evidence: str = ""
    # Campos usados por el modelo logico
    fk_table: str = ""
    fk_column: str = ""
    unique: bool = False
    autoincrement: bool = False

    def copy(self) -> "Attribute":
        return Attribute(
            key=self.key,
            label=self.label,
            kind=self.kind,
            pk=self.pk,
            nullable=self.nullable,
            multivalued=self.multivalued,
            origin=self.origin,
            evidence=self.evidence,
            fk_table=self.fk_table,
            fk_column=self.fk_column,
            unique=self.unique,
            autoincrement=self.autoincrement,
        )


@dataclass
class Entity:
    key: str
    name: str
    attributes: List[Attribute] = field(default_factory=list)
    weak: bool = False
    owner: str = ""
    origin: str = "explicit"
    evidence: List[str] = field(default_factory=list)
    pk_key: str = ""
    notes: List[str] = field(default_factory=list)

    def attribute(self, key: str) -> Optional[Attribute]:
        key = snake(key)
        for attr in self.attributes:
            if attr.key == key:
                return attr
        return None

    def add_attribute(self, attr: Attribute) -> Attribute:
        existing = self.attribute(attr.key)
        if existing:
            existing.multivalued = existing.multivalued or attr.multivalued
            if attr.pk:
                existing.pk = True
                self.pk_key = existing.key
            return existing
        self.attributes.append(attr)
        if attr.pk and not self.pk_key:
            self.pk_key = attr.key
        return attr


@dataclass
class Relation:
    a: str
    b: str
    cardinality: str = "?"
    label: str = "relaciona"
    attributes: List[Attribute] = field(default_factory=list)
    participation_a: str = "parcial"
    participation_b: str = "parcial"
    origin: str = "explicit"  # explicit | inferred | assumption
    evidence: str = ""
    weak: bool = False
    inferred: bool = False
    reverse_confirmed: bool = False
    question_id: str = ""

    @property
    def pair(self) -> tuple:
        return tuple(sorted((self.a, self.b)))

    @property
    def is_many_to_many(self) -> bool:
        return self.cardinality == "M:N"


@dataclass
class Question:
    id: str
    kind: str
    text: str
    options: List[str] = field(default_factory=list)
    target: str = ""
    help: str = ""
    priority: int = 0

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "text": self.text,
            "options": self.options,
            "target": self.target,
            "help": self.help,
            "priority": self.priority,
        }


@dataclass
class TraceEntry:
    stage: str
    message: str
    origin: str = "inferred"  # explicit | inferred | assumption
    target: str = ""

    def to_dict(self) -> dict:
        return {
            "stage": self.stage,
            "message": self.message,
            "origin": self.origin,
            "target": self.target,
        }


@dataclass
class Project:
    requirement: str = ""
    entities: Dict[str, Entity] = field(default_factory=dict)
    relations: List[Relation] = field(default_factory=list)
    rules: List[str] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)
    trace: List[TraceEntry] = field(default_factory=list)
    answered: Dict[str, str] = field(default_factory=dict)
    engine: str = "mysql"
    llm_used: bool = False
    llm_error: str = ""

    # -- entidades ---------------------------------------------------------
    def entity(self, key: str) -> Optional[Entity]:
        return self.entities.get(snake(key))

    def ensure_entity(self, key: str, name: str = "", origin: str = "explicit") -> Entity:
        key = snake(key)
        if key in self.entities:
            entity = self.entities[key]
            if name and len(name) > len(entity.name):
                entity.name = name
            return entity
        entity = Entity(key=key, name=name or display_term(key), origin=origin)
        self.entities[key] = entity
        return entity

    def remove_entity(self, key: str) -> None:
        key = snake(key)
        self.entities.pop(key, None)
        self.relations = [r for r in self.relations if key not in (r.a, r.b)]

    # -- relaciones --------------------------------------------------------
    def relation_between(self, a: str, b: str) -> Optional[Relation]:
        a, b = snake(a), snake(b)
        for rel in self.relations:
            if {rel.a, rel.b} == {a, b}:
                return rel
        return None

    def add_relation(self, relation: Relation) -> Relation:
        existing = self.relation_between(relation.a, relation.b)
        if existing is None:
            self.relations.append(relation)
            return relation
        # Fusionar evidencia y resolver conflictos de cardinalidad.
        # Una propuesta inferida nunca reemplaza una cardinalidad explicita.
        if existing.cardinality == "?" and relation.cardinality != "?":
            existing.cardinality = relation.cardinality
            existing.a, existing.b = relation.a, relation.b
            existing.inferred = relation.inferred
        elif (
            existing.origin != "explicit"
            and relation.origin == "explicit"
            and relation.cardinality != "?"
        ):
            existing.cardinality = relation.cardinality
            existing.a, existing.b = relation.a, relation.b
            existing.inferred = relation.inferred
        elif (
            relation.cardinality == "M:N"
            and existing.cardinality != "M:N"
            and (relation.origin == "explicit" or existing.origin != "explicit")
        ):
            existing.cardinality = "M:N"
            existing.a, existing.b = relation.a, relation.b
            existing.inferred = relation.inferred
        elif (
            existing.cardinality == "1:N"
            and relation.cardinality == "1:N"
            and existing.origin == "explicit"
            and relation.origin == "explicit"
        ):
            if existing.a != relation.a:
                existing.cardinality = "M:N"
        if (
            relation.label
            and relation.label not in {"relaciona", "tiene"}
            and existing.origin != "explicit"
        ):
            existing.label = relation.label
        if relation.evidence and relation.evidence not in existing.evidence:
            existing.evidence = (existing.evidence + " " + relation.evidence).strip()
        if relation.weak:
            existing.weak = True
        if relation.origin == "explicit":
            existing.origin = "explicit"
        for attr in relation.attributes:
            if not any(a.key == attr.key for a in existing.attributes):
                existing.attributes.append(attr)
        return existing

    # -- trazas y supuestos ------------------------------------------------
    def log(self, stage: str, message: str, origin: str = "inferred", target: str = "") -> None:
        entry = TraceEntry(stage=stage, message=message, origin=origin, target=target)
        if not any(t.message == message and t.target == target for t in self.trace):
            self.trace.append(entry)

    def assume(self, message: str) -> None:
        if message not in self.assumptions:
            self.assumptions.append(message)
        self.log("supuesto", message, "assumption")

    def add_rule(self, rule: str) -> None:
        clean = rule.strip(" .")
        if clean and clean not in self.rules:
            self.rules.append(clean)

    # -- resumen -----------------------------------------------------------
    def stats(self) -> dict:
        return {
            "entities": len(self.entities),
            "relations": len(self.relations),
            "resolved_relations": sum(1 for r in self.relations if r.cardinality != "?"),
            "rules": len(self.rules),
            "assumptions": len(self.assumptions),
            "attributes": sum(len(e.attributes) for e in self.entities.values()),
        }


# ---------------------------------------------------------------------------
# Modelo logico
# ---------------------------------------------------------------------------
@dataclass
class LogicalColumn:
    name: str
    label: str
    kind: str
    pk: bool = False
    nullable: bool = True
    unique: bool = False
    autoincrement: bool = False
    fk_table: str = ""
    fk_column: str = ""
    origin: str = "explicit"
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "label": self.label,
            "kind": self.kind,
            "pk": self.pk,
            "nullable": self.nullable,
            "unique": self.unique,
            "autoincrement": self.autoincrement,
            "fk_table": self.fk_table,
            "fk_column": self.fk_column,
            "origin": self.origin,
            "note": self.note,
        }


@dataclass
class LogicalTable:
    name: str
    label: str
    columns: List[LogicalColumn] = field(default_factory=list)
    pk: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    source: str = "entity"
    origin: str = "explicit"

    def column(self, name: str) -> Optional[LogicalColumn]:
        for col in self.columns:
            if col.name == name:
                return col
        return None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "label": self.label,
            "columns": [c.to_dict() for c in self.columns],
            "pk": list(self.pk),
            "notes": list(self.notes),
            "source": self.source,
            "origin": self.origin,
        }


@dataclass
class LogicalModel:
    tables: List[LogicalTable] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def table(self, name: str) -> Optional[LogicalTable]:
        for table in self.tables:
            if table.name == name:
                return table
        return None

    def to_dict(self) -> dict:
        return {
            "tables": [t.to_dict() for t in self.tables],
            "notes": list(self.notes),
        }


@dataclass
class Finding:
    level: str  # ok | info | warning | error
    code: str
    message: str
    target: str = ""

    def to_dict(self) -> dict:
        return {
            "level": self.level,
            "code": self.code,
            "message": self.message,
            "target": self.target,
        }


@dataclass
class RubricItem:
    key: str
    label: str
    score: float
    max_score: float = 4.0
    feedback: str = ""

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "score": round(self.score, 2),
            "max_score": self.max_score,
            "feedback": self.feedback,
        }
