"""Generacion de preguntas socraticas a partir del estado del proyecto.

Las preguntas se derivan de vacios reales del modelo: cardinalidades no
confirmadas, entidades sin atributos, claves ausentes, atributos multivaluados
y relaciones M:N que podrian requerir una entidad asociativa.
"""

from __future__ import annotations

from typing import List

from .lexicon import NATURAL_KEYS
from .model import Entity, Project, Question, Relation
from .text import display_term


def build_questions(project: Project, limit: int = 8) -> List[Question]:
    questions: List[Question] = []

    for relation in project.relations:
        _relation_questions(project, relation, questions)

    for entity in project.entities.values():
        _entity_questions(project, entity, questions)

    for entity in project.entities.values():
        for attr in entity.attributes:
            if attr.multivalued:
                qid = f"multi:{entity.key}:{attr.key}"
                if qid in project.answered:
                    continue
                questions.append(
                    Question(
                        id=qid,
                        kind="multivalued",
                        text=(
                            f"Detecte '{attr.label}' en plural en {entity.name}. "
                            f"¿Un(a) {entity.name.lower()} puede tener varios valores de "
                            f"'{attr.label.lower()}'?"
                        ),
                        options=["Si, varios valores", "No, un solo valor"],
                        target=f"{entity.key}:{attr.key}",
                        help=(
                            "Si un registro puede tener varios valores, el modelo relacional "
                            "necesitara una tabla adicional para cumplir la 1FN."
                        ),
                        priority=4,
                    )
                )

    for entity in project.entities.values():
        if entity.weak and entity.owner:
            owner = project.entities.get(entity.owner)
            qid = f"weak:{entity.owner}:{entity.key}"
            if qid in project.answered:
                continue
            questions.append(
                Question(
                    id=qid,
                    kind="weak",
                    text=(
                        f"¿{entity.name} solo existe si existe "
                        f"{owner.name if owner else display_term(entity.owner)}? "
                        f"¿Su clave debe incluir la de {owner.name if owner else display_term(entity.owner)}?"
                    ),
                    options=[
                        f"Si, depende de {owner.name if owner else display_term(entity.owner)}",
                        "No, existe por si sola",
                    ],
                    target=f"{entity.owner}:{entity.key}",
                    help=(
                        "Una entidad debil no tiene clave propia suficiente: su clave se forma "
                        "con la clave del propietario mas una clave parcial."
                    ),
                    priority=3,
                )
            )

    if not project.rules:
        qid = "rule:general"
        if qid not in project.answered:
            questions.append(
                Question(
                    id=qid,
                    kind="rule",
                    text=(
                        "¿Existe alguna regla de negocio que deba respetarse? "
                        "Por ejemplo: 'un alumno no puede inscribirse dos veces en la misma materia'."
                    ),
                    options=["No hay reglas adicionales"],
                    target="rules",
                    help="Las reglas permiten validar restricciones que no se ven en el diagrama.",
                    priority=1,
                )
            )

    if len(project.entities) < 2:
        qid = "info:more"
        if qid not in project.answered:
            questions.append(
                Question(
                    id=qid,
                    kind="info",
                    text=(
                        "Necesito al menos dos objetos del dominio para proponer relaciones. "
                        "¿Que otros objetos participan y como se conectan?"
                    ),
                    options=[],
                    target="requirement",
                    help="Ejemplo: 'Un cliente realiza pedidos y cada pedido contiene productos'.",
                    priority=9,
                )
            )

    questions.sort(key=lambda q: (-q.priority, q.id))
    return questions[:limit]


def _relation_questions(project: Project, relation: Relation, out: List[Question]) -> None:
    a = project.entities.get(relation.a)
    b = project.entities.get(relation.b)
    if not a or not b:
        return
    a_name, b_name = a.name, b.name
    pair = f"{relation.a}:{relation.b}"

    if relation.cardinality == "?":
        qid = f"card:{pair}"
        if qid not in project.answered:
            out.append(
                Question(
                    id=qid,
                    kind="cardinality",
                    text=(
                        f"¿Como se relacionan {a_name} y {b_name}? "
                        f"¿Un(a) {a_name.lower()} puede tener varios(as) {b_name.lower()}, "
                        f"o solo uno(a)?"
                    ),
                    options=[
                        "Uno a uno (1:1)",
                        "Uno a muchos (1:N)",
                        "Muchos a muchos (M:N)",
                        "No estoy seguro",
                    ],
                    target=pair,
                    help=(
                        "La cardinalidad determina donde va la clave foranea o si se necesita "
                        "una tabla intermedia."
                    ),
                    priority=10,
                )
            )
        return

    if relation.cardinality == "1:N" and not relation.reverse_confirmed:
        qid = f"conf:{pair}"
        if qid not in project.answered:
            out.append(
                Question(
                    id=qid,
                    kind="confirm",
                    text=(
                        f"Confirmemos la cardinalidad: un(a) {a_name.lower()} puede tener "
                        f"varios(as) {b_name.lower()}. ¿Un(a) {b_name.lower()} puede pertenecer "
                        f"a varios(as) {a_name.lower()}?"
                    ),
                    options=[
                        f"No, solo a un(a) {a_name.lower()} (1:N)",
                        f"Si, puede pertenecer a varios(as) (M:N)",
                        "No estoy seguro",
                    ],
                    target=pair,
                    help=(
                        "Si la respuesta es 'si', la relacion pasa a M:N y se creara una "
                        "entidad asociativa."
                    ),
                    priority=8,
                )
            )

    if relation.cardinality in {"M:N", "1:1"} and relation.inferred:
        qid = f"conf:{pair}"
        if qid not in project.answered:
            if relation.cardinality == "M:N":
                options = [
                    "Si, muchos a muchos (M:N)",
                    f"No, uno a muchos: {a_name} tiene varios {b_name} (1:N)",
                    f"No, uno a muchos: {b_name} tiene varios {a_name} (1:N)",
                    "No estoy seguro",
                ]
                text = (
                    f"¿La relacion entre {a_name} y {b_name} es realmente muchos a muchos? "
                    f"¿Un(a) {a_name.lower()} puede tener varios(as) {b_name.lower()} y "
                    f"un(a) {b_name.lower()} varios(as) {a_name.lower()}?"
                )
            else:
                options = [
                    "Si, uno a uno (1:1)",
                    "No, uno a muchos (1:N)",
                    "No estoy seguro",
                ]
                text = (
                    f"¿La relacion entre {a_name} y {b_name} es uno a uno? "
                    f"¿Cada {a_name.lower()} se asocia con un solo(a) {b_name.lower()}?"
                )
            out.append(
                Question(
                    id=qid,
                    kind="confirm",
                    text=text,
                    options=options,
                    target=pair,
                    help="Confirma la cardinalidad antes de generar las claves foraneas.",
                    priority=7,
                )
            )

    if relation.cardinality == "M:N":
        qid = f"assoc:{pair}"
        if qid not in project.answered:
            out.append(
                Question(
                    id=qid,
                    kind="associative",
                    text=(
                        f"La relacion {a_name}-{b_name} es muchos a muchos. "
                        f"¿Necesita guardar datos propios de la relacion? "
                        f"Escribelos separados por comas (por ejemplo: fecha, cantidad) "
                        f"o elige 'No'."
                    ),
                    options=["No, solo la relacion"],
                    target=pair,
                    help=(
                        "Si la relacion tiene atributos, se convierte en una entidad asociativa "
                        "con su propia tabla."
                    ),
                    priority=5,
                )
            )


def _entity_questions(project: Project, entity: Entity, out: List[Question]) -> None:
    non_pk = [a for a in entity.attributes if not a.pk]
    if not entity.attributes or not non_pk:
        qid = f"attrs:{entity.key}"
        if qid not in project.answered:
            out.append(
                Question(
                    id=qid,
                    kind="attributes",
                    text=(
                        f"¿Que datos necesita guardar de {entity.name}? "
                        f"Escribelos separados por comas."
                    ),
                    options=[],
                    target=entity.key,
                    help=(
                        "Ejemplo: id, nombre, fecha. Si incluyes un identificador, "
                        "lo usaremos como clave primaria."
                    ),
                    priority=6,
                )
            )

    if not entity.pk_key:
        qid = f"pk:{entity.key}"
        if qid not in project.answered:
            options = ["Crear id automatico"]
            natural = [
                a.label
                for a in entity.attributes
                if a.key in NATURAL_KEYS or a.key in {"id", "identificador"}
            ]
            options = natural + options
            out.append(
                Question(
                    id=qid,
                    kind="pk",
                    text=(
                        f"¿Que atributo identifica de forma unica a cada {entity.name}? "
                        f"Escribe su nombre o elige una opcion."
                    ),
                    options=options,
                    target=entity.key,
                    help=(
                        "Sin clave primaria no se puede garantizar la integridad de la entidad. "
                        "Si no existe un identificador natural, el agente puede crear uno."
                    ),
                    priority=6,
                )
            )
