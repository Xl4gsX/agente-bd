"""Punto de entrada de AgenteBD: modo consola y servidor web."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional

from app import __version__
from app.agent import Agent
from app.server import run_server

PROJECT_ROOT = Path(__file__).resolve().parent
EXAMPLES = PROJECT_ROOT / "examples"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="run.py",
        description=(
            "Agente basico para analizar requerimientos y proponer modelos "
            "E-R, logico y SQL."
        ),
    )
    parser.add_argument("requirement", nargs="?", help="Requerimiento a analizar.")
    parser.add_argument("--web", action="store_true", help="Inicia la interfaz web.")
    parser.add_argument("--host", default="127.0.0.1", help="Host del servidor web.")
    parser.add_argument("--port", type=int, default=8000, help="Puerto del servidor web.")
    parser.add_argument(
        "--open", action="store_true", help="Abre el navegador al iniciar el servidor."
    )
    parser.add_argument(
        "--no-llm", action="store_true", help="No usa el LLM aunque este configurado."
    )
    parser.add_argument(
        "--example", help="Carga un requerimiento de examples/ (sin extension)."
    )
    parser.add_argument(
        "--list-examples", action="store_true", help="Lista los ejemplos disponibles."
    )
    parser.add_argument(
        "--out", help="Directorio donde exportar los archivos generados."
    )
    parser.add_argument(
        "--export", action="store_true", help="Exporta los archivos sin preguntar."
    )
    parser.add_argument(
        "--no-interactive", action="store_true", help="No formula preguntas en consola."
    )
    parser.add_argument(
        "--engine",
        default="mysql",
        choices=["mysql", "postgresql", "sqlite"],
        help="Motor principal para la validacion.",
    )
    args = parser.parse_args(argv)

    if args.list_examples:
        _list_examples()
        return 0

    if args.web:
        run_server(args.host, args.port, args.open)
        return 0

    requirement = (args.requirement or "").strip()
    if not requirement and args.example:
        requirement = _load_example(args.example)
        if not requirement:
            return 1
    if not requirement:
        try:
            requirement = input("Describe el requerimiento: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSin requerimiento. Fin.")
            return 1
    if not requirement:
        print("El requerimiento esta vacio.")
        return 1

    agent = Agent()
    try:
        snapshot = agent.analyze(
            requirement,
            use_llm=not args.no_llm,
            engine=args.engine,
        )
    except Exception as exc:  # pragma: no cover - proteccion de consola
        print(f"No se pudo analizar el requerimiento: {exc}")
        return 1

    _print_header(snapshot)
    _print_entities(snapshot)
    _print_relations(snapshot)
    _print_questions(snapshot)

    if not args.no_interactive and snapshot.get("questions"):
        answers = _ask_answers(snapshot["questions"])
        if answers:
            snapshot = agent.apply_answers(answers)
            print("\nModelo actualizado con las respuestas.")
            _print_questions(snapshot)

    _print_logical(snapshot)
    _print_validation(snapshot)
    _print_assumptions(snapshot)

    should_export = args.export or bool(args.out)
    if not should_export and not args.no_interactive and snapshot.get("entities"):
        try:
            answer = input("\n¿Exportar archivos .dia, .svg, .sql y reporte? (s/n): ")
        except (EOFError, KeyboardInterrupt):
            answer = "n"
        should_export = answer.strip().lower().startswith("s")

    if should_export:
        try:
            files = agent.export(args.out)
        except OSError as exc:
            print(f"No se pudo exportar: {exc}")
            return 1
        print("\nArchivos generados:")
        for key, path in files.items():
            print(f"  {key:12s} {path}")
        print(
            "\nPara MySQL Workbench usa modelo_mysql_workbench.sql con "
            "File > Import > Reverse Engineer MySQL Create Script..."
        )
        print("Para Dia abre modelo.dia o importa modelo.svg.")

    return 0


def _load_example(name: str) -> str:
    filename = name if name.lower().endswith(".txt") else name + ".txt"
    path = EXAMPLES / filename
    if not path.is_file():
        print(f"No existe el ejemplo '{name}'.")
        _list_examples()
        return ""
    return path.read_text(encoding="utf-8").strip()


def _list_examples() -> None:
    if not EXAMPLES.is_dir():
        print("No hay carpeta de ejemplos.")
        return
    names = sorted(path.stem for path in EXAMPLES.glob("*.txt"))
    if not names:
        print("No hay ejemplos disponibles.")
        return
    print("Ejemplos disponibles:")
    for name in names:
        print(f"  - {name}")


def _print_header(snapshot: Dict[str, object]) -> None:
    stats = snapshot.get("stats", {})
    llm = snapshot.get("llm", {})
    print("=" * 70)
    print(f"AgenteBD {__version__} - {snapshot.get('project_name', 'agente_bd')}")
    print("=" * 70)
    print(f"Entidades: {stats.get('entities', 0)}")
    print(f"Relaciones: {stats.get('relations', 0)}")
    print(f"Atributos: {stats.get('attributes', 0)}")
    print(f"Reglas: {stats.get('rules', 0)}")
    if llm.get("enabled"):
        print(f"LLM: {llm.get('provider')} / {llm.get('model')}")
    else:
        print("LLM: modo local (reglas)")
    print()


def _print_entities(snapshot: Dict[str, object]) -> None:
    entities = snapshot.get("entities", [])
    print("Entidades y atributos")
    print("-" * 70)
    if not entities:
        print("  No se identificaron entidades.")
        print()
        return
    for entity in entities:
        weak = " (debil)" if entity.get("weak") else ""
        print(f"  {entity.get('name')}{weak}")
        for attr in entity.get("attributes", []):
            marks = []
            if attr.get("pk"):
                marks.append("PK")
            if attr.get("multivalued"):
                marks.append("MV")
            if attr.get("origin") != "explicit":
                marks.append(attr.get("origin", ""))
            suffix = f" [{', '.join(m for m in marks if m)}]" if marks else ""
            print(f"    - {attr.get('label')} ({attr.get('kind')}){suffix}")
        if not entity.get("attributes"):
            print("    (sin atributos explicitos)")
    print()


def _print_relations(snapshot: Dict[str, object]) -> None:
    relations = snapshot.get("relations", [])
    print("Relaciones")
    print("-" * 70)
    if not relations:
        print("  No se identificaron relaciones.")
        print()
        return
    for relation in relations:
        weak = " debil" if relation.get("weak") else ""
        print(
            f"  {relation.get('a_name')} {relation.get('cardinality')} "
            f"{relation.get('b_name')} ({relation.get('label')}, "
            f"{relation.get('origin')}{weak})"
        )
    print()


def _print_questions(snapshot: Dict[str, object]) -> None:
    questions = snapshot.get("questions", [])
    print("Preguntas pendientes")
    print("-" * 70)
    if not questions:
        print("  No hay preguntas pendientes.")
        print()
        return
    for index, question in enumerate(questions, 1):
        print(f"  {index}. {question.get('text')}")
        for option_index, option in enumerate(question.get("options", []), 1):
            print(f"       {option_index}) {option}")
        if question.get("help"):
            print(f"       Ayuda: {question.get('help')}")
    print()


def _ask_answers(questions: List[dict]) -> Dict[str, str]:
    answers: Dict[str, str] = {}
    print("Responde con el numero de la opcion o escribe tu respuesta.")
    print("Enter para omitir; 'h' para ver la ayuda.")
    for index, question in enumerate(questions, 1):
        print()
        print(f"{index}. {question.get('text')}")
        options = question.get("options", [])
        for option_index, option in enumerate(options, 1):
            print(f"   {option_index}) {option}")
        try:
            raw = input("   Respuesta: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if raw.lower() == "h":
            print(f"   {question.get('help', 'Sin ayuda adicional.')}")
            try:
                raw = input("   Respuesta: ").strip()
            except (EOFError, KeyboardInterrupt):
                break
        if not raw:
            continue
        if raw.isdigit() and options:
            position = int(raw)
            if 1 <= position <= len(options):
                answers[str(question.get("id"))] = options[position - 1]
                continue
        answers[str(question.get("id"))] = raw
    return answers


def _print_logical(snapshot: Dict[str, object]) -> None:
    logical = snapshot.get("logical", {})
    tables = logical.get("tables", [])
    print("Modelo logico")
    print("-" * 70)
    if not tables:
        print("  No se generaron tablas.")
        print()
        return
    for table in tables:
        print(f"  {table.get('name')} ({table.get('source')})")
        for column in table.get("columns", []):
            marks = []
            if column.get("pk"):
                marks.append("PK")
            if column.get("fk_table"):
                marks.append(f"FK->{column.get('fk_table')}.{column.get('fk_column')}")
            if column.get("unique"):
                marks.append("UNIQUE")
            if not column.get("nullable"):
                marks.append("NOT NULL")
            suffix = f" [{', '.join(marks)}]" if marks else ""
            print(f"    - {column.get('name')}: {column.get('kind')}{suffix}")
        for note in table.get("notes", []):
            print(f"    nota: {note}")
    print()


def _print_validation(snapshot: Dict[str, object]) -> None:
    validation = snapshot.get("validation", {})
    summary = validation.get("summary", {})
    print("Validacion")
    print("-" * 70)
    print(
        f"  Errores: {summary.get('errors', 0)} | "
        f"Advertencias: {summary.get('warnings', 0)} | "
        f"SQL: {'correcto' if summary.get('sql_ok') else 'con errores'}"
    )
    for finding in validation.get("findings", []):
        if finding.get("level") in {"error", "warning"}:
            print(f"  [{finding.get('level')}] {finding.get('message')}")
    rubric = validation.get("rubric", {})
    print()
    print("Rubrica estimada")
    print("-" * 70)
    for item in rubric.get("items", []):
        print(
            f"  {item.get('label')}: {item.get('score')}/{item.get('max_score')} "
            f"- {item.get('feedback')}"
        )
    print(f"  Total: {rubric.get('total', 0)} / {rubric.get('max', 28)}")
    print()


def _print_assumptions(snapshot: Dict[str, object]) -> None:
    assumptions = snapshot.get("assumptions", [])
    print("Supuestos")
    print("-" * 70)
    if not assumptions:
        print("  Sin supuestos registrados.")
    else:
        for item in assumptions:
            print(f"  - {item}")
    print()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nCancelado.")
        raise SystemExit(130)
