"""Analisis de requerimientos en lenguaje natural.

El modulo aplica heuristicas de procesamiento de lenguaje natural en espanol
para extraer entidades, atributos, relaciones, cardinalidades y reglas de
negocio. No sustituye a un LLM: es la base determinista y auditable del agente.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .lexicon import (
    ADJECTIVES,
    ATTRIBUTE_TERMS,
    ATTRIBUTE_TRIGGERS,
    CONTEXT_ENTITIES,
    DATA_INTRO_PHRASES,
    DETERMINERS,
    ENTITY_TERMS,
    EXPLICIT_CARDINALITY_PHRASES,
    GENERIC_ENTITY_BLACKLIST,
    GENERIC_CONTEXT_VERBS,
    MANY_CUES,
    MANY_PHRASES,
    MULTIVALUED_ATTRIBUTES,
    NATURAL_KEYS,
    ONE_PHRASES,
    PREPOSITION_RELATIONS,
    RULE_PHRASES,
    SEPARATORS,
    SINGULAR_DETERMINERS,
    STOPWORDS,
    VERB_RELATIONS,
    WEAK_CUES,
    WEAK_PHRASES,
)
from .model import Attribute, Entity, Project, Relation
from .text import (
    display_entity,
    display_term,
    normalize,
    phrase_present,
    singularize,
    snake,
    split_sentences,
    tokenize,
)

PUNCT = {",", ".", ";", ":", "(", ")", "/"}
FORWARD_TRIGGERS = ATTRIBUTE_TRIGGERS | {
    "son",
    "sera",
    "seran",
    "incluyen",
    "comprende",
    "comprenden",
    "contiene",
    "contienen",
}
MULTIWORD_PARTICLES = {"de", "del", "la", "el", "los", "las"}

# Etiquetas de relacion que producen una tabla asociativa con un nombre
# canonico; si el requerimiento describe esa entidad por separado, sus
# atributos pertenecen a la relacion y no a una tabla extra.
ASSOC_ENTITY_NAMES = {
    "paga": "pago",
    "presta": "prestamo",
    "toma": "prestamo",
    "inscribe": "inscripcion",
    "cursa": "inscripcion",
    "compra": "compra",
    "vende": "venta",
    "factura": "factura",
    "agenda": "cita",
    "reserva": "reservacion",
}

# Entidades de detalle que en realidad describen una relacion M:N.
ASSOC_LINE_ALIASES = {
    "linea", "detalle", "renglon", "item", "linea_pedido", "linea_orden",
    "detalle_pedido", "detalle_orden",
}


@dataclass
class Mention:
    index: int
    key: str
    name: str
    generic: bool = False


# ---------------------------------------------------------------------------
# Punto de entrada
# ---------------------------------------------------------------------------
def analyze(text: str) -> Project:
    """Analiza un requerimiento y devuelve un proyecto con el modelo intermedio."""
    project = Project(requirement=text.strip())
    sentences = split_sentences(text)
    if not sentences:
        return project

    generic_counts: Dict[str, int] = {}
    sentence_mentions: List[Tuple[List[str], List[Mention]]] = []

    for sentence in sentences:
        tokens = tokenize(sentence)
        mentions = _find_mentions(tokens)
        sentence_mentions.append((tokens, mentions))
        for mention in mentions:
            if mention.generic:
                generic_counts[mention.key] = generic_counts.get(mention.key, 0) + 1
            entity = project.ensure_entity(
                mention.key,
                mention.name,
                origin="inferred" if mention.generic else "explicit",
            )
            if sentence not in entity.evidence:
                entity.evidence.append(sentence)

    for tokens, mentions in sentence_mentions:
        _extract_attributes(tokens, mentions, project)
        _extract_relations(tokens, mentions, project)
        _extract_rules(tokens, project)

    _absorb_associative_entities(project)
    _cleanup_generic_entities(project, generic_counts)
    _log_summary(project)
    return project


# ---------------------------------------------------------------------------
# Deteccion de menciones a entidades
# ---------------------------------------------------------------------------
def _find_mentions(tokens: List[str]) -> List[Mention]:
    mentions: List[Mention] = []
    used: set = set()

    for i, token in enumerate(tokens):
        if token in PUNCT or token in SEPARATORS:
            continue
        singular = singularize(token)
        if singular in ENTITY_TERMS and not _is_attribute_phrase(tokens, i):
            key = snake(ENTITY_TERMS[singular])
            mentions.append(Mention(i, key, ENTITY_TERMS[singular], generic=False))
            used.add(i)

    for i, token in enumerate(tokens):
        if token not in DETERMINERS:
            continue
        j = i + 1
        while j < len(tokens) and tokens[j] in ADJECTIVES:
            j += 1
        if j >= len(tokens) or j in used:
            continue
        candidate = singularize(tokens[j])
        if candidate in ENTITY_TERMS or candidate in ATTRIBUTE_TERMS:
            continue
        if not _plausible_noun(candidate):
            continue
        strong = token in {"cada", "todo", "toda", "todos", "todas", "cualquier"}
        if not strong and _has_entity_nearby(tokens, j):
            # "el nombre del cliente": nombre es atributo, no entidad.
            continue
        mentions.append(
            Mention(j, snake(candidate), display_entity(candidate), generic=True)
        )
        used.add(j)

    mentions.sort(key=lambda m: m.index)
    return _dedupe_adjacent(mentions)


def _has_entity_nearby(tokens: List[str], index: int) -> bool:
    window = tokens[max(0, index - 2) : index + 3]
    return any(singularize(t) in ENTITY_TERMS for t in window)


def _is_attribute_phrase(tokens: List[str], index: int) -> bool:
    if index >= 2 and tokens[index - 1] in {"de", "del"}:
        previous = singularize(tokens[index - 2])
        if previous in ATTRIBUTE_TERMS and previous not in ENTITY_TERMS:
            return True
    if index >= 1 and tokens[index - 1] in {"de", "del"}:
        before = tokens[max(0, index - 3) : index - 1]
        if any(
            singularize(t) in ATTRIBUTE_TERMS and singularize(t) not in ENTITY_TERMS
            for t in before
        ):
            return True
    if index + 2 < len(tokens) and tokens[index + 1] == "de":
        suffix = tokens[index + 2]
        if suffix in {
            "contacto",
            "emergencia",
            "entrega",
            "pago",
            "nacimiento",
            "alta",
            "baja",
            "inicio",
            "fin",
            "vencimiento",
            "registro",
        }:
            return True
    return False


def _plausible_noun(word: str) -> bool:
    if len(word) < 3 or word.isdigit():
        return False
    if word in STOPWORDS or word in DETERMINERS or word in ADJECTIVES:
        return False
    if word in VERB_RELATIONS or word in ATTRIBUTE_TERMS:
        return False
    if word in GENERIC_ENTITY_BLACKLIST or word in SEPARATORS:
        return False
    if word.endswith(("ando", "iendo", "ado", "ido")):
        return False
    return True


def _dedupe_adjacent(mentions: List[Mention]) -> List[Mention]:
    result: List[Mention] = []
    for mention in mentions:
        if result and result[-1].key == mention.key:
            continue
        result.append(mention)
    return result


# ---------------------------------------------------------------------------
# Atributos
# ---------------------------------------------------------------------------
def _extract_attributes(tokens: List[str], mentions: List[Mention], project: Project) -> None:
    for mention in mentions:
        entity = project.entities.get(mention.key)
        if entity is None:
            continue
        forward = _forward_attribute_tokens(tokens, mention.index)
        if forward:
            _add_attributes(entity, forward, project)
        backward = _backward_attribute_tokens(tokens, mention.index)
        if backward:
            _add_attributes(entity, backward, project)


def _forward_attribute_tokens(tokens: List[str], index: int) -> List[str]:
    j = index + 1
    while j < len(tokens) and tokens[j] in {",", ";"}:
        j += 1
    if j >= len(tokens):
        return []

    if tokens[j] == ":":
        return _take_list(tokens, j + 1)

    if tokens[j] == "se" and j + 1 < len(tokens) and tokens[j + 1] in FORWARD_TRIGGERS:
        return _take_list(tokens, j + 2)

    if tokens[j] in {"cuenta", "dispone"} and j + 1 < len(tokens) and tokens[j + 1] in {"con", "de"}:
        return _take_list(tokens, j + 2)

    if tokens[j] == "que" and j + 1 < len(tokens) and tokens[j + 1] in FORWARD_TRIGGERS:
        return _take_list(tokens, j + 2)

    if tokens[j] in FORWARD_TRIGGERS:
        return _take_list(tokens, j + 1)

    return []


def _backward_attribute_tokens(tokens: List[str], index: int) -> List[str]:
    if index < 2:
        return []

    if tokens[index - 1] in {"de", "del"}:
        end = index - 1
        start = _segment_start(tokens, end)
        if start is not None and start < end:
            segment = tokens[start:end]
            if _contains_attribute(segment):
                return segment

    if tokens[index - 1] in DETERMINERS and index >= 3 and tokens[index - 2] in {"de", "del"}:
        end = index - 2
        start = _segment_start(tokens, end)
        if start is not None and start < end:
            segment = tokens[start:end]
            if _contains_attribute(segment):
                return segment
    return []


def _segment_start(tokens: List[str], end: int) -> Optional[int]:
    for i in range(end - 1, max(-1, end - 14), -1):
        token = tokens[i]
        if token in {";", ":", "."}:
            return i + 1
        if token in {"se", "son", "es", "sera", "seran"}:
            return i + 1
        if token in FORWARD_TRIGGERS or token in VERB_RELATIONS:
            return i + 1
        if token in DETERMINERS and i == 0:
            return i
    return 0


def _contains_attribute(segment: Sequence[str]) -> bool:
    for token in segment:
        if singularize(token) in ATTRIBUTE_TERMS:
            return True
    return any(_looks_like_attribute(token) for token in segment)


def _looks_like_attribute(token: str) -> bool:
    if len(token) < 3 or token.isdigit():
        return False
    if token in STOPWORDS or token in ENTITY_TERMS or token in VERB_RELATIONS:
        return False
    if token in DETERMINERS or token in ADJECTIVES or token in PUNCT or token in SEPARATORS:
        return False
    return True


def _take_list(tokens: List[str], start: int) -> List[str]:
    """Toma los tokens de una lista de atributos hasta el fin de la clausula."""
    collected: List[str] = []
    i = start
    while i < len(tokens):
        token = tokens[i]
        if token == "(":
            break
        if token in {".", ";", ":"}:
            break
        if token in {"que", "donde", "cuyo", "cuya", "cuyos", "cuyas"}:
            break
        if token in {"para", "por"}:
            break
        if token in FORWARD_TRIGGERS and i > start:
            break
        if token in VERB_RELATIONS and i > start:
            break
        if singularize(token) in ENTITY_TERMS and i > start:
            break
        if token == "de" and i + 1 < len(tokens):
            nxt = tokens[i + 1]
            previous = singularize(tokens[i - 1]) if i > start else ""
            combined = f"{previous}_{singularize(nxt)}"
            if combined in ATTRIBUTE_TERMS:
                collected.extend([token, nxt])
                i += 2
                continue
            if nxt in DETERMINERS or singularize(nxt) in ENTITY_TERMS:
                break
        collected.append(token)
        i += 1
    return collected


def _add_attributes(entity: Entity, tokens: List[str], project: Project) -> None:
    items = _split_items(tokens)
    added: List[str] = []
    for item in items:
        attr = _resolve_attribute(item)
        if attr is None:
            continue
        entity.add_attribute(attr)
        added.append(attr.label)
    if added:
        project.log(
            "atributos",
            f"Atributos de {entity.name}: " + ", ".join(added),
            "explicit",
            entity.key,
        )


def _split_items(tokens: List[str]) -> List[List[str]]:
    items: List[List[str]] = []
    current: List[str] = []
    for token in tokens:
        if token in SEPARATORS:
            if current:
                items.append(current)
                current = []
        elif token in PUNCT:
            continue
        else:
            current.append(token)
    if current:
        items.append(current)
    return items


def _resolve_attribute(item: List[str]) -> Optional[Attribute]:
    if not item:
        return None
    tokens = [t for t in item if t not in DETERMINERS and t not in ADJECTIVES]
    tokens = [t for t in tokens if t not in MANY_CUES]
    tokens = [t for t in tokens if t not in {",", ";", ":", ".", "(", ")"}]
    while tokens and tokens[0] in {"su", "sus", "los", "las", "el", "la"}:
        tokens.pop(0)
    while tokens and tokens[-1] in {"de", "del"}:
        tokens.pop()
    if not tokens:
        return None

    joined = "_".join(tokens)
    joined_without_de = "_".join(t for t in tokens if t not in {"de", "del"})
    for candidate in (joined, joined_without_de):
        if candidate in ATTRIBUTE_TERMS:
            return _attribute_from_term(candidate, tokens)

    for token in reversed(tokens):
        singular = singularize(token)
        if singular in ATTRIBUTE_TERMS:
            return _attribute_from_term(singular, tokens, plural_token=token)

    head = tokens[-1]
    if singularize(head) in ENTITY_TERMS:
        # "la tienda tiene proveedores": proveedores es una entidad, no un
        # atributo de la tienda.
        return None
    if len(tokens) <= 3 and _looks_like_attribute(head):
        key = snake("_".join(tokens))
        if len(key) > 40:
            key = snake(head)
        pk = key in {"id", "identificador"} or key in NATURAL_KEYS
        kind = "id" if key.startswith("id_") or key.endswith("_id") else _infer_kind(key)
        return Attribute(
            key=key,
            label=display_term(key),
            kind=kind,
            pk=pk,
            nullable=not pk,
            origin="inferred",
            evidence="atributo mencionado en el requerimiento",
        )
    return None


def _attribute_from_term(
    term: str, original: Sequence[str], plural_token: str = ""
) -> Attribute:
    label, kind = ATTRIBUTE_TERMS[term]
    is_plural = bool(plural_token and plural_token.endswith("s"))
    multivalued = is_plural and singularize(plural_token) in MULTIVALUED_ATTRIBUTES
    pk = term in {"id", "identificador"} or term in NATURAL_KEYS
    return Attribute(
        key=snake(term),
        label=label,
        kind=kind,
        pk=pk,
        nullable=not pk,
        multivalued=multivalued,
        origin="explicit",
        evidence="atributo mencionado en el requerimiento",
    )


def _infer_kind(key: str) -> str:
    if key in ATTRIBUTE_TERMS:
        return ATTRIBUTE_TERMS[key][1]
    if key.startswith("fecha"):
        return "datetime" if key.endswith("_en") else "date"
    if key.startswith("hora"):
        return "time"
    if key.endswith("_en"):
        return "datetime"
    if any(p in key for p in ("precio", "costo", "monto", "total", "salario", "sueldo", "importe")):
        return "money"
    if any(p in key for p in ("cantidad", "numero", "stock", "existencia", "edad", "credito", "pagina")):
        return "int"
    if any(p in key for p in ("calificacion", "nota", "promedio", "peso", "altura", "porcentaje")):
        return "decimal"
    if "correo" in key or "email" in key:
        return "email"
    if any(p in key for p in ("telefono", "celular", "movil")):
        return "phone"
    if key.startswith(("es_", "tiene_", "esta_")) or key in {
        "activo",
        "disponible",
        "pagado",
        "vigente",
        "habilitado",
    }:
        return "bool"
    return "text"


# ---------------------------------------------------------------------------
# Relaciones y cardinalidades
# ---------------------------------------------------------------------------
def _extract_relations(tokens: List[str], mentions: List[Mention], project: Project) -> None:
    if len(mentions) < 2:
        return

    explicit = _explicit_cardinality(tokens)
    weak_sentence = _has_weak_cue(tokens)
    total_sides = _total_sides(tokens, mentions)

    previous_index = 0
    for position, (first, second) in enumerate(zip(mentions, mentions[1:])):
        if first.key == second.key:
            continue
        between = tokens[first.index + 1 : second.index]
        verb = _find_relation_verb(between)
        preposition = _find_preposition(between)

        if verb is None and preposition is None:
            if not weak_sentence:
                continue

        if verb:
            label, direction, default_card, weak = verb
        elif preposition:
            label, direction, default_card, weak = preposition
        else:
            label, direction, default_card, weak = ("depende", "ba", "1:N", True)

        if _is_context_noise(first, second, verb, preposition):
            continue

        segment_start = mentions[position - 1].index + 1 if position > 0 else previous_index
        many_first = _many_in(tokens[segment_start : first.index])
        many_second = _many_in(tokens[first.index + 1 : second.index])

        if explicit:
            cardinality = explicit
            if explicit == "1:N":
                a, b = first, second
                if phrase_present(tokens, "muchos a uno") or phrase_present(tokens, "muchas a uno"):
                    a, b = second, first
            elif explicit == "M:N":
                a, b = first, second
            else:
                a, b = first, second
            origin = "explicit"
            inferred = False
        elif many_first and many_second:
            a, b = first, second
            cardinality = "M:N"
            origin = "explicit"
            inferred = False
        elif many_second and not many_first:
            a, b = first, second
            cardinality = "1:N"
            origin = "explicit"
            inferred = False
        elif many_first and not many_second:
            a, b = second, first
            cardinality = "1:N"
            origin = "explicit"
            inferred = False
        else:
            if direction == "ba":
                a, b = second, first
            else:
                a, b = first, second
            cardinality = default_card
            if cardinality == "1:N" and direction != "ba":
                # "cada cita atiende a un solo medico": el lado "uno" es el
                # medico, aunque el verbo aparezca despues de la cita.
                if _near_one_phrase(tokens, second.index) and not _near_one_phrase(
                    tokens, first.index
                ):
                    a, b = second, first
            origin = "inferred"
            inferred = True

        if cardinality == "?":
            cardinality = "1:N"
            origin = "assumption"
            inferred = True

        if weak_sentence and not weak:
            weak = True
            label = "depende"

        relation = Relation(
            a=a.key,
            b=b.key,
            cardinality=cardinality,
            label=label,
            origin=origin,
            inferred=inferred,
            weak=weak,
            evidence=_sentence_from(tokens),
        )
        if cardinality == "1:N":
            one_index = first.index if a.key == first.key else second.index
            relation.reverse_confirmed = _near_one_phrase(tokens, one_index)
        if total_sides.get(a.key):
            relation.participation_a = "total"
        if total_sides.get(b.key):
            relation.participation_b = "total"

        if weak:
            owner = project.entities.get(a.key)
            dependent = project.entities.get(b.key)
            if owner and dependent:
                dependent.weak = True
                dependent.owner = owner.key
                relation.participation_b = "total"

        project.add_relation(relation)

        if origin in {"inferred", "assumption"}:
            project.assume(
                f"Se asumio la cardinalidad {cardinality} entre {project.entities[a.key].name} "
                f"y {project.entities[b.key].name}; conviene confirmarla."
            )


def _find_relation_verb(tokens: Sequence[str]):
    for token in tokens:
        if token in VERB_RELATIONS:
            return VERB_RELATIONS[token]
    return None


def _find_preposition(tokens: Sequence[str]):
    for token in tokens:
        if token in PREPOSITION_RELATIONS:
            return PREPOSITION_RELATIONS[token]
    return None


def _explicit_cardinality(tokens: List[str]) -> str:
    for phrase, value in EXPLICIT_CARDINALITY_PHRASES.items():
        if phrase_present(tokens, phrase):
            return value
    return ""


def _many_in(tokens: Sequence[str]) -> bool:
    if any(token in MANY_CUES for token in tokens):
        return True
    return any(phrase_present(list(tokens), phrase) for phrase in MANY_PHRASES)


def _is_context_noise(first: Mention, second: Mention, verb, preposition) -> bool:
    """Descarta relaciones genericas que salen de una entidad contenedora."""
    if first.key not in CONTEXT_ENTITIES and second.key not in CONTEXT_ENTITIES:
        return False
    if verb and verb[0] in GENERIC_CONTEXT_VERBS:
        return True
    if preposition and first.key in CONTEXT_ENTITIES:
        return True
    return False


def _has_singular_det(tokens: List[str], index: int) -> bool:
    if index <= 0:
        return False
    if tokens[index - 1] in SINGULAR_DETERMINERS:
        return True
    if index >= 2 and tokens[index - 1] in ADJECTIVES and tokens[index - 2] in SINGULAR_DETERMINERS:
        return True
    return False


def _near_one_phrase(tokens: List[str], index: int) -> bool:
    window = tokens[max(0, index - 6) : index + 4]
    return any(phrase_present(window, phrase) for phrase in ONE_PHRASES)


def _total_sides(tokens: List[str], mentions: List[Mention]) -> Dict[str, bool]:
    totals: Dict[str, bool] = {}
    for mention in mentions:
        window = tokens[max(0, mention.index - 3) : mention.index + 2]
        if "cada" in window or "todos" in window or "todas" in window:
            totals[mention.key] = True
    return totals


def _has_weak_cue(tokens: List[str]) -> bool:
    if any(token in WEAK_CUES for token in tokens):
        return True
    return any(phrase_present(tokens, phrase) for phrase in WEAK_PHRASES)


def _sentence_from(tokens: Sequence[str]) -> str:
    text = " ".join(tokens)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Reglas de negocio
# ---------------------------------------------------------------------------
def _extract_rules(tokens: List[str], project: Project) -> None:
    text = _sentence_from(tokens)
    if not text:
        return
    if any(phrase in text for phrase in RULE_PHRASES):
        project.add_rule(text)


# ---------------------------------------------------------------------------
# Limpieza y trazabilidad
# ---------------------------------------------------------------------------
def _absorb_associative_entities(project: Project) -> None:
    """Mueve los atributos de una entidad de detalle a su relacion M:N.

    Ejemplos: "de cada prestamo se guarda..." y "de cada linea se guarda
    cantidad y precio unitario" describen atributos de la relacion, no tablas
    independientes.
    """
    for relation in list(project.relations):
        if relation.cardinality != "M:N":
            continue
        mapped = ASSOC_ENTITY_NAMES.get(relation.label)
        if mapped and mapped in project.entities:
            _absorb_entity(project, mapped, relation)

    for key in list(project.entities):
        if key not in ASSOC_LINE_ALIASES:
            continue
        relation = _detail_relation(project)
        if relation is not None:
            _absorb_entity(project, key, relation)


def _detail_relation(project: Project) -> Optional[Relation]:
    preferred = {"incluye", "contiene", "detalla", "registra", "compra", "vende"}
    for relation in project.relations:
        if relation.cardinality == "M:N" and relation.label in preferred:
            return relation
    for relation in project.relations:
        if relation.cardinality == "M:N":
            return relation
    return None


def _absorb_entity(project: Project, key: str, relation: Relation) -> None:
    entity = project.entities.get(key)
    if entity is None or entity.origin == "explicit":
        # Una entidad nombrada explicitamente en el requerimiento se conserva;
        # solo se absorben entidades genericas de detalle ("linea").
        return
    for attr in entity.attributes:
        if not any(existing.key == attr.key for existing in relation.attributes):
            relation.attributes.append(attr)
    project.assume(
        f"Los atributos de {entity.name} se modelaron como atributos de la "
        f"relacion '{relation.label}'; no se creo una tabla independiente."
    )
    project.remove_entity(key)


def _cleanup_generic_entities(project: Project, counts: Dict[str, int]) -> None:
    related = set()
    for relation in project.relations:
        related.add(relation.a)
        related.add(relation.b)
    for key, entity in list(project.entities.items()):
        if entity.origin != "inferred":
            continue
        if entity.attributes or key in related:
            continue
        if counts.get(key, 0) >= 2:
            continue
        project.remove_entity(key)


def _log_summary(project: Project) -> None:
    for entity in project.entities.values():
        if not entity.attributes:
            project.assume(
                f"La entidad {entity.name} no tiene atributos explicitos; "
                "se propondra un identificador y conviene preguntar por sus datos."
            )
    for relation in project.relations:
        a = project.entities.get(relation.a)
        b = project.entities.get(relation.b)
        if not a or not b:
            continue
        origin = "explicit" if relation.origin == "explicit" else "inferred"
        project.log(
            "relaciones",
            f"Relacion {a.name} {relation.cardinality} {b.name} ({relation.label}).",
            origin,
            f"{a.key}:{b.key}",
        )
    project.log(
        "analisis",
        f"Se detectaron {len(project.entities)} entidades y {len(project.relations)} relaciones.",
        "explicit",
    )


COMMAND_WORDS = {
    "si",
    "no",
    "son",
    "es",
    "tiene",
    "tienen",
    "con",
    "incluye",
    "incluyen",
    "contiene",
    "contienen",
    "guarda",
    "guardan",
    "registra",
    "registran",
    "almacena",
    "almacenan",
    "necesita",
    "necesitan",
    "debe",
    "deben",
    "datos",
    "campos",
    "atributos",
    "guardar",
    "registrar",
    "almacenar",
    "agregar",
    "anadir",
    "por",
    "ejemplo",
    "como",
    "los",
    "las",
    "el",
    "la",
    "un",
    "una",
    "seria",
    "serian",
}


def parse_attribute_list(text: str) -> List[Attribute]:
    """Interpreta una lista escrita por el estudiante en una respuesta."""
    raw = normalize(text).replace("\n", ",").replace(";", ",")
    tokens = tokenize(raw)
    while tokens and tokens[0] in COMMAND_WORDS:
        tokens.pop(0)
    if tokens[:2] == ["por", "ejemplo"]:
        tokens = tokens[2:]
    result: List[Attribute] = []
    seen: set = set()
    for item in _split_items(tokens):
        attr = _resolve_attribute(item)
        if attr and attr.key not in seen:
            result.append(attr)
            seen.add(attr.key)
    return result
