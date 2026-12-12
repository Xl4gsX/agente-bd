# AgenteBD

Agente inteligente básico para analizar requerimientos escritos en español y
proponer modelos de bases de datos: diagrama E-R, modelo lógico y scripts SQL.
Forma parte de un taller de investigación sobre el uso de IA en la enseñanza de
bases de datos.

El agente cumple tres roles:

1. **Entrevistador**: formula preguntas socráticas para completar el
   requerimiento (cardinalidades, claves, atributos, reglas de negocio).
2. **Modelador**: propone entidades, atributos, relaciones, cardinalidades,
   claves primarias y foráneas.
3. **Validador**: ejecuta el DDL en SQLite en memoria y estima una rúbrica de
   7 criterios (0 a 4 cada uno, máximo 28).

Funciona sin conexión y sin LLM, con reglas de PLN. El LLM es opcional y solo
enriquece el análisis; todo lo que aporta queda marcado como inferido.

> El modelo que genera es una **propuesta para revisar**, no una solución
> final. Consulta [Limitaciones conocidas](#limitaciones-conocidas) antes de
> usar el resultado.

## Requisitos

- Python 3.14 (solo biblioteca estándar; no hay dependencias que instalar).
- Opcional: Dia, MySQL Workbench, Ollama o un endpoint compatible con OpenAI.

Todos los comandos se ejecutan desde la carpeta `agente-bd`.

## Uso

### Interfaz web

```powershell
python run.py --web
```

Abre <http://127.0.0.1:8000>. Otras opciones:

```powershell
python run.py --web --port 8080 --open
```

Los archivos que exporta la web se guardan en `exports/<proyecto>/`.

### Consola

```powershell
# Ejemplos incluidos: biblioteca, hospital, ventas
python run.py --list-examples

# Analizar un ejemplo respondiendo las preguntas en consola
python run.py --example ventas

# Sin preguntas y exportando los archivos a una carpeta
python run.py --example ventas --no-llm --no-interactive --export --out salida

# Un requerimiento propio
python run.py "Un alumno se inscribe en varias materias y cada materia tiene varios alumnos."
```

| Opción | Descripción |
| --- | --- |
| `--example NOMBRE` | Carga `examples/NOMBRE.txt`. |
| `--no-interactive` | No formula preguntas en consola. |
| `--export` | Exporta los archivos sin preguntar. |
| `--out DIR` | Carpeta de exportación. |
| `--engine` | `mysql` (por defecto), `postgresql` o `sqlite`. |
| `--no-llm` | Ignora el LLM aunque esté configurado. |

### Archivos exportados

| Archivo | Contenido |
| --- | --- |
| `esquema_mysql.sql` | DDL para MySQL. |
| `modelo_mysql_workbench.sql` | Solo DDL, para *File > Import > Reverse Engineer MySQL Create Script*. |
| `esquema_postgresql.sql` | DDL para PostgreSQL. |
| `esquema_sqlite.sql` | DDL para SQLite (se usa en la validación). |
| `modelo.svg` / `modelo.dot` | Diagrama E-R (SVG y Graphviz). |
| `modelo.dia` | Diagrama para Dia (ver limitaciones). |
| `reporte.md` | Reporte con supuestos, decisiones, hallazgos y rúbrica. |
| `resumen.json` | Estado completo del análisis. |
| `LEEME.txt` | Instrucciones de importación. |

## LLM opcional

Se configura con variables de entorno (`LLM_PROVIDER`, `LLM_MODEL`,
`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_TIMEOUT`). Proveedores: `ollama`,
`freebuff`, `groq`, `openrouter`, `openai` y `gemini`.

```powershell
$env:LLM_PROVIDER = "ollama"
$env:LLM_MODEL    = "llama3.2:3b"
python run.py --web
```

Guía completa: [docs/LLM_FREEBUFF_OLLAMA.md](docs/LLM_FREEBUFF_OLLAMA.md).
Con Ollama el requerimiento no sale del equipo; es la opción recomendada si el
texto contiene datos de estudiantes. No guardes claves en el repositorio.

## API web

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/api/health` | Estado del servidor y del LLM. |
| GET | `/api/snapshot` | Estado actual del análisis. |
| POST | `/api/analyze` | `{"requirement", "engine", "use_llm", "project_name"}`. |
| POST | `/api/answers` | `{"answers": {"id_pregunta": "valor"}}`. |
| POST | `/api/explain` | `{"question"}`; requiere LLM. |
| POST | `/api/export` | Exporta y devuelve enlaces de descarga. |
| GET | `/api/download?file=...` | Descarga un archivo de `exports/`. |
| POST | `/api/reset` | Reinicia el análisis. |

## Estructura

```
agente-bd/
├── app/
│   ├── agent.py         Orquestación (clase Agent)
│   ├── nlp.py           Entidades, atributos, relaciones y cardinalidades
│   ├── questions.py     Preguntas socráticas
│   ├── llm.py           Cliente LLM opcional
│   ├── relational.py    Modelo lógico, M:N, entidades débiles
│   ├── sql.py           DDL MySQL / PostgreSQL / SQLite
│   ├── validation.py    Hallazgos y rúbrica
│   ├── er.py, layout.py Diagrama E-R
│   ├── exporters.py     SVG, DOT y Dia
│   ├── integrations.py  Exportación completa y MySQL Workbench
│   ├── report.py        Reporte en Markdown
│   ├── server.py        Servidor HTTP
│   └── text.py, lexicon.py, model.py
├── web/                 Interfaz (HTML, CSS, JS)
├── examples/            biblioteca, hospital, ventas
├── tests/               Pruebas unittest
├── docs/
└── run.py
```

## Pruebas

```powershell
python -m compileall -q app run.py
python -m unittest discover -s tests -v
```

Las 59 pruebas deben pasar sin `expectedFailure`. Si alguna aparece marcada
como defecto conocido, el problema sigue abierto y hay que corregirlo.

## Limitaciones conocidas

Estado al 2026-12-11, comprobado con los tres ejemplos y cubierto en `tests/`.
Los defectos reportados (Dia, cardinalidades, relaciones omitidas o inventadas,
claves foráneas, orden topológico, rúbrica de un modelo vacío y acentos de la
rúbrica) están corregidos.

Limitaciones remanentes:

- **PLN heurístico**: en requerimientos muy libres el análisis puede proponer
  entidades de contexto o relaciones adicionales que conviene revisar con las
  preguntas de confirmación.
- **Revisión visual web**: la interfaz web funciona y las pruebas cubren sus
  rutas, pero no se ha revisado en todos los navegadores.

La validación automática no sustituye la revisión del docente ni la ejecución
del script en MySQL o PostgreSQL.
