"""Utilidades de texto en espanol: normalizacion, tokenizacion y singularizacion.

El analisis trabaja sobre texto normalizado (minusculas y sin acentos) para que
las reglas sean tolerantes a variaciones de escritura. La presentacion usa un
diccionario de acentos para devolver nombres legibles.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable, List, Tuple

_TOKEN_RE = re.compile(r"[a-z0-9_]+|[,.;:()/]")
_SENTENCE_RE = re.compile(r"(?<=[.!?;])\s+|\n+")

# Palabras que conservan su forma en plural o que no deben singularizarse.
INVARIANT = {
    "lunes",
    "martes",
    "miercoles",
    "jueves",
    "viernes",
    "sabado",
    "domingo",
    "analisis",
    "estatus",
    "campus",
    "virus",
    "autobus",
    "gafas",
    "tijeras",
    "datos",
}

_ACCENTS = {
    "inscripcion": "Inscripción",
    "calificacion": "Calificación",
    "direccion": "Dirección",
    "telefono": "Teléfono",
    "codigo": "Código",
    "matricula": "Matrícula",
    "prestamo": "Préstamo",
    "categoria": "Categoría",
    "numero": "Número",
    "articulo": "Artículo",
    "seccion": "Sección",
    "evaluacion": "Evaluación",
    "informacion": "Información",
    "descripcion": "Descripción",
    "duracion": "Duración",
    "habitacion": "Habitación",
    "reservacion": "Reservación",
    "facturacion": "Facturación",
    "transaccion": "Transacción",
    "operacion": "Operación",
    "produccion": "Producción",
    "ubicacion": "Ubicación",
    "relacion": "Relación",
    "coleccion": "Colección",
    "cancion": "Canción",
    "opinion": "Opinión",
    "decision": "Decisión",
    "comision": "Comisión",
    "emision": "Emisión",
    "suscripcion": "Suscripción",
    "conexion": "Conexión",
    "version": "Versión",
    "region": "Región",
    "almacen": "Almacén",
    "diagnostico": "Diagnóstico",
    "medico": "Médico",
    "paciente": "Paciente",
    "huesped": "Huésped",
    "reservacion": "Reservación",
    "pelicula": "Película",
    "musica": "Música",
    "practica": "Práctica",
    "logistica": "Logística",
    "estadistica": "Estadística",
    "tecnico": "Técnico",
    "publico": "Público",
    "academico": "Académico",
    "basico": "Básico",
    "fisico": "Físico",
    "logico": "Lógico",
    "unico": "Único",
    "ultimo": "Último",
    "proximo": "Próximo",
    "año": "Año",
    "ano": "Año",
    "pago": "Pago",
    "salario": "Salario",
    "credito": "Crédito",
    "debito": "Débito",
    "interes": "Interés",
    "limite": "Límite",
    "deficit": "Déficit",
    "superavit": "Superávit",
    "curriculum": "Currículum",
}

_ENTITY_TITLE_OVERRIDES = {
    "er": "E-R",
    "sql": "SQL",
    "rfc": "RFC",
    "curp": "CURP",
    "isbn": "ISBN",
    "iva": "IVA",
    "cp": "CP",
}


def strip_accents(text: str) -> str:
    """Devuelve el texto sin diacriticos, preservando la longitud logica."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def normalize(text: str) -> str:
    """Minusculas, sin acentos, espacios colapsados."""
    text = strip_accents(text or "").lower()
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def split_sentences(text: str) -> List[str]:
    """Divide un requerimiento en oraciones o clausulas razonables."""
    clean = normalize(text)
    parts = [p.strip(" .") for p in _SENTENCE_RE.split(clean) if p and p.strip(" .")]
    if not parts:
        return [clean] if clean else []
    return parts


def tokenize(sentence: str) -> List[str]:
    """Tokeniza incluyendo signos utiles para separar listas y clausulas."""
    return _TOKEN_RE.findall(normalize(sentence))


def singularize(word: str) -> str:
    """Singularizacion heuristica para sustantivos espanoles."""
    word = normalize(word)
    if not word or word in INVARIANT:
        return word
    if word.endswith("ces") and len(word) > 4:
        return word[:-3] + "z"
    if word.endswith("iones") and len(word) > 5:
        return word[:-4] + "ion"
    if word.endswith("es") and len(word) > 3:
        stem = word[:-2]
        if stem and stem[-1] in "lnrdzjs":
            return stem
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def pluralize(word: str) -> str:
    """Plural simple, usado solo para etiquetas de cardinalidad."""
    word = normalize(word)
    if not word:
        return word
    if word.endswith("z"):
        return word[:-1] + "ces"
    if word.endswith("ion"):
        return word[:-2] + "iones"
    if word.endswith(("a", "e", "i", "o", "u")):
        return word + "s"
    return word + "es"


def snake(text: str) -> str:
    """Convierte un nombre legible a snake_case ASCII."""
    text = normalize(text)
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return re.sub(r"_+", "_", text).strip("_")


def pascal(text: str) -> str:
    """Convierte un nombre a PascalCase legible."""
    parts = [p for p in re.split(r"[^a-z0-9]+", normalize(text)) if p]
    return "".join(_capitalize(p) for p in parts)


def _capitalize(word: str) -> str:
    if word in _ENTITY_TITLE_OVERRIDES:
        return _ENTITY_TITLE_OVERRIDES[word]
    accented = _ACCENTS.get(word)
    if accented:
        return accented
    return word[:1].upper() + word[1:]


def display_term(word: str) -> str:
    """Devuelve una etiqueta con acentos y mayuscula inicial."""
    key = normalize(word).replace(" ", "_")
    if key in _ACCENTS:
        return _ACCENTS[key]
    return _capitalize(key.replace("_", " "))


def display_entity(word: str) -> str:
    """Nombre de entidad en PascalCase, con acentos cuando se conocen."""
    parts = [p for p in re.split(r"[^a-z0-9]+", normalize(word)) if p]
    if not parts:
        return word
    if len(parts) == 1:
        return _capitalize(parts[0])
    return "".join(_capitalize(p) for p in parts)


def humanize_column(column: str) -> str:
    """Convierte una columna snake_case en una etiqueta legible."""
    parts = [p for p in column.split("_") if p]
    if not parts:
        return column
    first = _ACCENTS.get(parts[0], parts[0])
    rest = [_ACCENTS.get(p, p) for p in parts[1:]]
    label = " ".join([first] + rest)
    return label[:1].upper() + label[1:]


def windows(items: List[str], index: int, before: int = 4, after: int = 6) -> List[str]:
    """Ventana de tokens alrededor de un indice."""
    start = max(0, index - before)
    end = min(len(items), index + after + 1)
    return items[start:end]


def contains_any(tokens: Iterable[str], words: Iterable[str]) -> bool:
    word_set = set(words)
    return any(token in word_set for token in tokens)


def phrase_present(tokens: List[str], phrase: str) -> bool:
    """Busca una frase multipalabra dentro de una lista de tokens."""
    wanted = normalize(phrase).split()
    if not wanted:
        return False
    n = len(wanted)
    return any(tokens[i : i + n] == wanted for i in range(0, len(tokens) - n + 1))


def find_phrase(tokens: List[str], phrases: Iterable[str]) -> Tuple[int, str]:
    """Devuelve (indice, frase) de la primera frase encontrada o (-1, '')."""
    for i in range(len(tokens)):
        for phrase in phrases:
            wanted = normalize(phrase).split()
            if wanted and tokens[i : i + len(wanted)] == wanted:
                return i, phrase
    return -1, ""


def title_key(text: str) -> str:
    return pascal(text).lower()
