"""Modelo intermedio del diagrama entidad-relacion.

Convierte el ``Project`` conceptual en nodos y aristas listos para dibujar.
No depende de ninguna herramienta externa: los exportadores consumen estas
estructuras para producir SVG, DOT y archivos de Dia.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from .model import Entity, Project
from .text import display_term


@dataclass
class ERNode:
    key: str
    name: str
    weak: bool = False
    owner: str = ""
    attributes: List[Dict[str, object]] = field(default_factory=list)
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "weak": self.weak,
            "owner": self.owner,
            "attributes": [dict(a) for a in self.attributes],
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "width": round(self.width, 2),
            "height": round(self.height, 2),
        }


@dataclass
class EREdge:
    a: str
    b: str
    label: str = "relaciona"
    cardinality: str = "1:N"
    card_a: str = "1"
    card_b: str = "N"
    weak: bool = False
    origin: str = "explicit"
    points: List[Tuple[float, float]] = field(default_factory=list)
    label_x: float = 0.0
    label_y: float = 0.0

    def to_dict(self) -> dict:
        return {
            "a": self.a,
            "b": self.b,
            "label": self.label,
            "cardinality": self.cardinality,
            "card_a": self.card_a,
            "card_b": self.card_b,
            "weak": self.weak,
            "origin": self.origin,
            "points": [[round(x, 2), round(y, 2)] for x, y in self.points],
            "label_x": round(self.label_x, 2),
            "label_y": round(self.label_y, 2),
        }


@dataclass
class ERDiagram:
    nodes: List[ERNode] = field(default_factory=list)
    edges: List[EREdge] = field(default_factory=list)
    width: float = 0.0
    height: float = 0.0
    title: str = "Modelo entidad-relacion"

    def node(self, key: str) -> ERNode | None:
        for node in self.nodes:
            if node.key == key:
                return node
        return None

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "width": round(self.width, 2),
            "height": round(self.height, 2),
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
        }


def build_er(project: Project, title: str = "Modelo entidad-relacion") -> ERDiagram:
    diagram = ERDiagram(title=title)
    for entity in project.entities.values():
        diagram.nodes.append(_node_from_entity(entity))
    for relation in project.relations:
        if relation.a == relation.b:
            continue
        card_a, card_b = _cards(relation.cardinality)
        diagram.edges.append(
            EREdge(
                a=relation.a,
                b=relation.b,
                label=relation.label or "relaciona",
                cardinality=relation.cardinality,
                card_a=card_a,
                card_b=card_b,
                weak=relation.weak,
                origin=relation.origin,
            )
        )
    return diagram


def _node_from_entity(entity: Entity) -> ERNode:
    attributes: List[Dict[str, object]] = []
    ordered = sorted(
        entity.attributes,
        key=lambda a: (0 if a.pk else 1, 0 if a.multivalued else 1, a.key),
    )
    for attr in ordered:
        attributes.append(
            {
                "key": attr.key,
                "label": attr.label or display_term(attr.key),
                "kind": attr.kind,
                "pk": attr.pk,
                "multivalued": attr.multivalued,
                "origin": attr.origin,
            }
        )
    return ERNode(
        key=entity.key,
        name=entity.name or display_term(entity.key),
        weak=entity.weak,
        owner=entity.owner,
        attributes=attributes,
    )


def _cards(cardinality: str) -> Tuple[str, str]:
    mapping = {
        "1:1": ("1", "1"),
        "1:N": ("1", "N"),
        "M:N": ("M", "N"),
    }
    return mapping.get(cardinality, ("?", "?"))


def cardinality_text(edge: EREdge) -> str:
    return f"{edge.card_a}:{edge.card_b}"
