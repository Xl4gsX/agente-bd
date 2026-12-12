"""Orquestador del agente: une analisis, preguntas, LLM, modelo y validacion.

El agente mantiene un estado de sesion (requerimiento, respuestas del estudiante)
y reconstruye el modelo completo cada vez que cambia algo. La reconstruccion es
determinista: se vuelve a analizar el texto y se reaplican las respuestas en el
mismo orden, de modo que el estado siempre es reproducible y auditable.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from .llm import LLMClient
from .model import Attribute, Entity, LogicalModel, Project, Question, Relation
from .nlp import _infer_kind, analyze, parse_attribute_list
from .questions import build_questions
from .relational import build_logical
from .sql import generate_all_sql, generate_sql
from .text import display_entity, display_term, normalize, snake
from .validation import validate

CARDINALITIES = {"1:1", "1:N", "M:N"}
MAX_QUESTIONS = 50

_CARD_PATTERNS = [
    (r"m\s*:\s*n|muchos a muchos|muchas a muchas", "M:N"),
    (r"1\s*:\s*n|uno a muchos|una a muchos|uno a varias|una a varias", "1:N"),
    (r"1\s*:\s*1|uno a uno|una a uno|una a una", "1:1"),
]


def parse_cardinality(text: str) -> str:
    """Extrae una cardinalidad de una respuesta escrita en lenguaje natural."""
    clean = normalize(text or "")
    for pattern, value in _CARD_PATTERNS:
        if re.search(pattern, clean):
            return value
    return ""


class Agent:
    """Estado de una sesion de modelado."""

    def __init__(
        self,
        requirement: str = "",
        engine: str = "mysql",
        use_llm: bool = False,
        project_name: str = "modelo_agente",
    ) -> None:
        self.requirement = (requirement or "").strip()
        self.engine = engine if engine in {"mysql", "postgresql", "sqlite"} else "mysql"
        self.use_llm = bool(use_llm)
        self.project_name = project_name or "modelo_agente"
        self.answers: Dict[str, str] = {}
        self.llm = LLMClient()
        self.project: Project = Project()
        self.rebuild()

    # -- estado ------------------------------------------------------------
    def set_requirement(self, requirement: str) -> Project:
        self.requirement = (requirement or "").strip()
        self.answers.clear()
        return self.rebuild()

    def set_engine(self, engine: str) -> None:
        if engine in {"mysql", "postgresql", "sqlite"}:
            self.engine = engine
            self.project.engine = engine

    def _effective_text(self) -> str:
        """Requerimiento base mas las ampliaciones aportadas en respuestas."""
        extras = [
            value
            for qid, value in self.answers.items()
            if qid.startswith("info:") and value.strip()
        ]
        return " ".join([self.requirement] + extras).strip()

    def rebuild(self) -> Project:
        text = self._effective_text()
        project = analyze(text) if text else Project()
        project.requirement = text
        project.engine = self.engine

        if self.use_llm and text:
            self._merge_llm(project)

        project.answered = dict(self.answers)
        for qid, value in self.answers.items():
            self._apply(project, qid, value)
        project.answered = dict(self.answers)
        self.project = project
        return project

    # -- LLM ---------------------------------------------------------------
    def _merge_llm(self, project: Project) -> None:
        if not self.llm.available():
            project.llm_error = self.llm.last_error or "LLM no configurado."
            return
        data = self.llm.enrich(project.requirement)
        if not data:
            project.llm_error = self.llm.last_error or "El LLM no devolvio datos."
            return
        project.llm_used = True

        for item in data.get("entidades") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("nombre") or "").strip()
            if not name:
                continue
            key = snake(name)
            entity = project.ensure_entity(key, display_entity(name), origin="inferred")
            for raw in item.get("atributos") or []:
                if not isinstance(raw, str) or not raw.strip():
                    continue
                attr_key = snake(raw)
                if not attr_key or entity.attribute(attr_key):
                    continue
                entity.add_attribute(
                    Attribute(
                        key=attr_key,
                        label=display_term(attr_key),
                        kind=_infer_kind(attr_key),
                        nullable=True,
                        origin="inferred",
                        evidence="propuesto por el LLM",
                    )
                )
            pk_name = snake(str(item.get("clave_primaria") or ""))
            if pk_name:
                attr = entity.attribute(pk_name)
                if attr is not None:
                    attr.pk = True
                    attr.nullable = False
                    entity.pk_key = attr.key
            if item.get("debil"):
                entity.weak = True
            project.log(
                "llm",
                f"Entidad propuesta por el LLM: {entity.name}.",
                "inferred",
                entity.key,
            )

        for item in data.get("relaciones") or []:
            if not isinstance(item, dict):
                continue
            a = snake(str(item.get("origen") or ""))
            b = snake(str(item.get("destino") or ""))
            if a not in project.entities or b not in project.entities or a == b:
                continue
            card = str(item.get("cardinalidad") or "").strip().upper().replace(" ", "")
            if card not in CARDINALITIES:
                card = "?"
            relation = Relation(
                a=a,
                b=b,
                cardinality=card,
                label=str(item.get("etiqueta") or "relaciona").strip() or "relaciona",
                origin="inferred",
                inferred=True,
                evidence="propuesto por el LLM",
            )
            for raw in item.get("atributos") or []:
                if not isinstance(raw, str) or not raw.strip():
                    continue
                attr_key = snake(raw)
                relation.attributes.append(
                    Attribute(
                        key=attr_key,
                        label=display_term(attr_key),
                        kind=_infer_kind(attr_key),
                        origin="inferred",
                        evidence="propuesto por el LLM",
                    )
                )
            project.add_relation(relation)
            if card == "?":
                project.assume(
                    f"El LLM propuso la relacion {project.entities[a].name}-"
                    f"{project.entities[b].name} sin cardinalidad clara."
                )
            else:
                project.assume(
                    f"El LLM propuso la cardinalidad {card} entre "
                    f"{project.entities[a].name} y {project.entities[b].name}."
                )

        for rule in data.get("reglas") or []:
            if isinstance(rule, str):
                project.add_rule(rule)
                project.log("llm", f"Regla propuesta por el LLM: {rule}.", "inferred")

        project.log(
            "llm",
            "Se fusiono la propuesta del LLM; todo lo aportado queda marcado como inferido.",
            "inferred",
        )

    # -- preguntas y respuestas -------------------------------------------
    def _all_questions(self, project: Project) -> List[Question]:
        """Preguntas sin filtrar por respuestas, para poder reaplicarlas."""
        answered = project.answered
        project.answered = {}
        try:
            return build_questions(project, limit=MAX_QUESTIONS)
        finally:
            project.answered = answered

    def questions(self) -> List[Question]:
        return build_questions(self.project, limit=MAX_QUESTIONS)

    def answer(self, question_id: str, value: str) -> None:
        """Registra la respuesta del estudiante y reconstruye el modelo."""
        question_id = (question_id or "").strip()
        if not question_id:
            raise ValueError("Falta el identificador de la pregunta.")
        if self._find_question(question_id) is None:
            raise ValueError(f"La pregunta '{question_id}' ya no esta disponible.")
        self.answers[question_id] = (value or "").strip()
        self.rebuild()

    def clear_answers(self) -> None:
        self.answers.clear()
        self.rebuild()

    # -- flujos de alto nivel (consola y servidor) -------------------------
    def analyze(
        self,
        requirement: str,
        use_llm: bool = True,
        engine: str = "mysql",
        project_name: str = "",
    ) -> Dict[str, Any]:
        """Analiza un requerimiento y devuelve el snapshot completo."""
        self.use_llm = bool(use_llm)
        self.set_engine(engine)
        if project_name:
            self.project_name = project_name
        self.set_requirement(requirement)
        return self.snapshot()

    def apply_answers(self, answers: Dict[str, str]) -> Dict[str, Any]:
        """Aplica varias respuestas y reconstruye el modelo una sola vez."""
        for question_id, value in (answers or {}).items():
            question_id = str(question_id).strip()
            if not question_id:
                continue
            self.answers[question_id] = "" if value is None else str(value).strip()
        self.rebuild()
        return self.snapshot()

    def reset(self) -> Dict[str, Any]:
        """Limpia la sesion y devuelve el estado vacio."""
        self.set_requirement("")
        return self.snapshot()

    def explain(self, question: str) -> str:
        """Respuesta socratica del tutor (requiere LLM configurado)."""
        question = (question or "").strip()
        if not question or not self.llm.available():
            return ""
        return self.llm.explain(self._tutor_context(), question) or ""

    def export(
        self, directory: Optional[str] = None, project_name: str = ""
    ) -> Dict[str, str]:
        """Genera diagrama E-R (SVG, DOT, Dia), scripts SQL y reporte."""
        from .er import build_er
        from .integrations import export_all
        from .layout import layout_er

        name = project_name or self.project_name
        root = Path(__file__).resolve().parent.parent
        outdir = Path(directory) if directory else root / "exports" / name
        model = self.logical()
        diagram = layout_er(build_er(self.project, title=name))
        return export_all(
            self.project,
            model,
            self.validation(),
            self.sql(),
            diagram,
            outdir,
            name,
            self.llm.info(),
        )

    def _tutor_context(self) -> str:
        project = self.project
        lines = [f"Requerimiento: {project.requirement}"]
        for entity in project.entities.values():
            attributes = ", ".join(attr.key for attr in entity.attributes) or "sin atributos"
            lines.append(f"Entidad {entity.name} ({attributes})")
        for relation in project.relations:
            lines.append(
                f"Relacion {relation.a} {relation.cardinality} {relation.b} "
                f"({relation.label})"
            )
        for table in self.logical().tables:
            lines.append(f"Tabla {table.name}: PK={','.join(table.pk) or '-'}")
        if project.rules:
            lines.append("Reglas: " + "; ".join(project.rules))
        return "\n".join(lines)

    def _find_question(self, question_id: str) -> Optional[Question]:
        for question in self._all_questions(self.project):
            if question.id == question_id:
                return question
        return None

    def _apply(self, project: Project, question_id: str, value: str) -> None:
        question = next(
            (q for q in self._all_questions(project) if q.id == question_id), None
        )
        if question is None:
            return
        index = question.options.index(value) if value in question.options else -1
        handler = getattr(self, f"_apply_{question.kind}", None)
        if handler is not None:
            handler(project, question, value, index)

    # -- manejadores por tipo de pregunta ---------------------------------
    def _apply_cardinality(
        self, project: Project, question: Question, value: str, index: int
    ) -> None:
        relation = self._relation_for(project, question.target)
        if relation is None:
            return
        mapping = ["1:1", "1:N", "M:N"]
        card = parse_cardinality(value)
        if not card and 0 <= index < len(mapping):
            card = mapping[index]
        if not card:
            return
        relation.cardinality = card
        relation.origin = "explicit"
        relation.inferred = False
        relation.reverse_confirmed = True
        self._log_cardinality(project, relation)

    def _apply_confirm(
        self, project: Project, question: Question, value: str, index: int
    ) -> None:
        relation = self._relation_for(project, question.target)
        if relation is None:
            return
        current = relation.cardinality
        a, b = question.target.split(":", 1)

        if current == "1:N":
            if index == 1:
                relation.cardinality = "M:N"
            else:
                relation.cardinality = "1:N"
                relation.reverse_confirmed = True
        elif current == "M:N":
            if index == 1:
                relation.a, relation.b = a, b
                relation.cardinality = "1:N"
            elif index == 2:
                relation.a, relation.b = b, a
                relation.cardinality = "1:N"
            else:
                relation.cardinality = "M:N"
            relation.reverse_confirmed = True
        elif current == "1:1":
            relation.cardinality = "1:1" if index != 1 else "1:N"
            relation.reverse_confirmed = True
        else:
            card = parse_cardinality(value)
            if card:
                relation.cardinality = card

        relation.origin = "explicit"
        relation.inferred = False
        self._log_cardinality(project, relation)

    def _apply_associative(
        self, project: Project, question: Question, value: str, index: int
    ) -> None:
        relation = self._relation_for(project, question.target)
        if relation is None:
            return
        if index == 0 or normalize(value).startswith("no"):
            relation.attributes.clear()
            return
        attributes = parse_attribute_list(value)
        for attr in attributes:
            attr.origin = "explicit"
            if not any(existing.key == attr.key for existing in relation.attributes):
                relation.attributes.append(attr)
        if attributes:
            project.log(
                "relaciones",
                "Atributos propios de la relacion "
                f"{question.target}: " + ", ".join(a.label for a in attributes),
                "explicit",
                question.target,
            )

    def _apply_attributes(
        self, project: Project, question: Question, value: str, index: int
    ) -> None:
        entity = project.entities.get(question.target)
        if entity is None:
            return
        attributes = parse_attribute_list(value)
        for attr in attributes:
            attr.origin = "explicit"
            attr.evidence = "atributo indicado por el estudiante"
            entity.add_attribute(attr)
        if attributes:
            project.log(
                "atributos",
                f"Atributos de {entity.name}: " + ", ".join(a.label for a in attributes),
                "explicit",
                entity.key,
            )

    def _apply_pk(
        self, project: Project, question: Question, value: str, index: int
    ) -> None:
        entity = project.entities.get(question.target)
        if entity is None:
            return
        wants_auto = index == len(question.options) - 1 and index >= 0
        if not wants_auto:
            wanted = snake(value)
            for attr in entity.attributes:
                if attr.key == wanted or normalize(attr.label) == normalize(value):
                    for other in entity.attributes:
                        other.pk = False
                        other.autoincrement = False
                    attr.pk = True
                    attr.nullable = False
                    entity.pk_key = attr.key
                    return
            wants_auto = normalize(value).startswith(("crear", "automatic", "no se"))
        if not wants_auto:
            return
        key = "id" if entity.attribute("id") is None else f"id_{entity.key}"
        for other in entity.attributes:
            other.pk = False
            other.autoincrement = False
        entity.add_attribute(
            Attribute(
                key=key,
                label=display_term(key),
                kind="id",
                pk=True,
                nullable=False,
                autoincrement=True,
                origin="assumption",
                evidence="identificador sintetico aceptado por el estudiante",
            )
        )
        entity.pk_key = entity.attribute(key).key if entity.attribute(key) else key
        project.log(
            "claves",
            f"Se uso la clave primaria sintetica '{key}' en {entity.name}.",
            "explicit",
            entity.key,
        )

    def _apply_multivalued(
        self, project: Project, question: Question, value: str, index: int
    ) -> None:
        entity_key, _, attr_key = question.target.partition(":")
        entity = project.entities.get(entity_key)
        if entity is None:
            return
        attr = entity.attribute(attr_key)
        if attr is None:
            return
        yes = index == 0 if index >= 0 else normalize(value).startswith("si")
        attr.multivalued = yes

    def _apply_weak(
        self, project: Project, question: Question, value: str, index: int
    ) -> None:
        owner_key, _, entity_key = question.target.partition(":")
        entity = project.entities.get(entity_key)
        if entity is None:
            return
        yes = index == 0 if index >= 0 else normalize(value).startswith("si")
        entity.weak = yes
        entity.owner = owner_key if yes else ""
        if not yes:
            for relation in project.relations:
                if {relation.a, relation.b} == {owner_key, entity_key}:
                    relation.weak = False

    def _apply_rule(
        self, project: Project, question: Question, value: str, index: int
    ) -> None:
        clean = normalize(value)
        if not clean or "no hay reglas" in clean or clean in {"no", "ninguna"}:
            return
        project.add_rule(value)
        project.log("reglas", f"Regla aportada por el estudiante: {value}.", "explicit")

    def _apply_info(
        self, project: Project, question: Question, value: str, index: int
    ) -> None:
        # El texto adicional entra en el requerimiento y se procesa al reconstruir.
        return

    # -- utilidades --------------------------------------------------------
    def _relation_for(self, project: Project, target: str) -> Optional[Relation]:
        a, _, b = target.partition(":")
        return project.relation_between(a, b)

    def _log_cardinality(self, project: Project, relation: Relation) -> None:
        a = project.entities.get(relation.a)
        b = project.entities.get(relation.b)
        if not a or not b:
            return
        project.log(
            "relaciones",
            f"El estudiante confirmo la cardinalidad {relation.cardinality} "
            f"entre {a.name} y {b.name}.",
            "explicit",
            f"{relation.a}:{relation.b}",
        )

    # -- salidas -----------------------------------------------------------
    def logical(self) -> LogicalModel:
        return build_logical(self.project)

    def sql(self) -> Dict[str, str]:
        model = self.logical()
        return generate_all_sql(model, self.project_name, include_database=True)

    def selected_sql(self) -> str:
        return generate_sql(
            self.logical(), self.engine, self.project_name, include_database=True
        )

    def validation(self) -> Dict[str, Any]:
        return validate(self.project, self.logical(), self.engine)

    def snapshot(self) -> Dict[str, Any]:
        project = self.project
        model = self.logical()
        validation = self.validation()
        findings = validation.get("findings") or []
        return {
            "requirement": project.requirement,
            "engine": self.engine,
            "project_name": self.project_name,
            "stats": project.stats(),
            "entities": [_entity_dict(entity) for entity in project.entities.values()],
            "relations": [
                {
                    "a": relation.a,
                    "b": relation.b,
                    "a_name": _entity_name(project, relation.a),
                    "b_name": _entity_name(project, relation.b),
                    "cardinality": relation.cardinality,
                    "label": relation.label,
                    "origin": relation.origin,
                    "weak": relation.weak,
                    "attributes": [attr.label for attr in relation.attributes],
                }
                for relation in project.relations
            ],
            "rules": list(project.rules),
            "assumptions": list(project.assumptions),
            "trace": [entry.to_dict() for entry in project.trace],
            "questions": [q.to_dict() for q in self.questions()],
            "answered": dict(self.answers),
            "logical": model.to_dict(),
            "sql": self.sql(),
            "validation": validation,
            "suggestions": _suggestions(findings),
            "llm": self.llm.info(),
        }


def _entity_name(project: Project, key: str) -> str:
    entity = project.entities.get(key)
    return entity.name if entity else display_term(key)


def _entity_dict(entity: Entity) -> Dict[str, Any]:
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


def _suggestions(findings: List[Dict[str, Any]], limit: int = 5) -> List[str]:
    priority = {"error": 0, "warning": 1, "info": 2, "ok": 3}
    ordered = sorted(findings, key=lambda f: priority.get(f.get("level", ""), 9))
    return [
        str(f.get("message", ""))
        for f in ordered
        if f.get("level") in {"error", "warning"}
    ][:limit]
