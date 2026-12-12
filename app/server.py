"""Servidor HTTP local con la interfaz web del agente.

Usa solo la biblioteca estandar. La interfaz se sirve desde ``web/`` y las
exportaciones se guardan en ``exports/``; el endpoint de descarga solo permite
archivos dentro de esa carpeta.
"""

from __future__ import annotations

import json
import mimetypes
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import __version__
from .agent import Agent

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = PROJECT_ROOT / "web"
EXPORT_ROOT = PROJECT_ROOT / "exports"

MAX_BODY = 2 * 1024 * 1024

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".dot": "text/vnd.graphviz; charset=utf-8",
    ".sql": "application/sql; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".dia": "application/octet-stream",
}


class AgentHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, agent: Agent):
        super().__init__(address, handler)
        self.agent = agent


class AgentHandler(BaseHTTPRequestHandler):
    server_version = f"AgenteBD/{__version__}"
    protocol_version = "HTTP/1.1"

    @property
    def agent(self) -> Agent:
        return self.server.agent  # type: ignore[attr-defined]

    # ------------------------------------------------------------------
    # GET
    # ------------------------------------------------------------------
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        if path == "/api/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "version": __version__,
                    "llm": self.agent.llm.info(),
                    "stats": self.agent.project.stats(),
                },
            )
            return

        if path == "/api/snapshot":
            self._send_json(200, self.agent.snapshot())
            return

        if path == "/api/download":
            self._download(parse_qs(parsed.query))
            return

        if path in {"/", "/index.html"}:
            self._send_file(WEB_ROOT / "index.html")
            return

        target = _safe_path(WEB_ROOT, path.lstrip("/"))
        if target is None or not target.is_file():
            self._send_text(404, "Recurso no encontrado.")
            return
        self._send_file(target)

    # ------------------------------------------------------------------
    # POST
    # ------------------------------------------------------------------
    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        body = self._read_json()
        if body is None:
            return

        if path == "/api/analyze":
            requirement = str(body.get("requirement") or "").strip()
            if not requirement:
                self._send_json(400, {"error": "El requerimiento esta vacio."})
                return
            snapshot = self.agent.analyze(
                requirement,
                use_llm=bool(body.get("use_llm", True)),
                engine=str(body.get("engine") or "mysql"),
                project_name=str(body.get("project_name") or ""),
            )
            self._send_json(200, snapshot)
            return

        if path == "/api/answers":
            answers = body.get("answers", body)
            if not isinstance(answers, dict):
                self._send_json(400, {"error": "Las respuestas deben ser un objeto."})
                return
            clean = {str(k): str(v) for k, v in answers.items() if str(k)}
            self._send_json(200, self.agent.apply_answers(clean))
            return

        if path == "/api/explain":
            question = str(body.get("question") or "").strip()
            if not question:
                self._send_json(400, {"error": "Falta la pregunta."})
                return
            answer = self.agent.explain(question)
            self._send_json(
                200,
                {
                    "answer": answer,
                    "llm": self.agent.llm.info(),
                },
            )
            return

        if path == "/api/export":
            try:
                files = self.agent.export()
            except OSError as exc:
                self._send_json(500, {"error": f"No se pudo exportar: {exc}"})
                return
            directory = Path(next(iter(files.values()))).parent if files else EXPORT_ROOT
            downloads: Dict[str, str] = {}
            for key, value in files.items():
                relative = _relative_to_exports(value)
                if relative:
                    downloads[key] = "/api/download?file=" + quote(relative)
            self._send_json(
                200,
                {
                    "directory": str(directory),
                    "files": files,
                    "downloads": downloads,
                },
            )
            return

        if path == "/api/reset":
            self._send_json(200, self.agent.reset())
            return

        self._send_json(404, {"error": "Ruta no encontrada."})

    # ------------------------------------------------------------------
    # Utilidades HTTP
    # ------------------------------------------------------------------
    def _read_json(self) -> Optional[dict]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Content-Length invalido."})
            return None
        if length > MAX_BODY:
            self._send_json(413, {"error": "El cuerpo de la solicitud es demasiado grande."})
            return None
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "JSON invalido."})
            return None
        if not isinstance(data, dict):
            self._send_json(400, {"error": "Se esperaba un objeto JSON."})
            return None
        return data

    def _send_json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_text(self, status: int, text: str) -> None:
        data = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self._send_text(404, "Archivo no encontrado.")
            return
        data = path.read_bytes()
        content_type = MIME_TYPES.get(
            path.suffix.lower(),
            mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        )
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _download(self, query: Dict[str, list]) -> None:
        raw = (query.get("file") or [""])[0]
        if not raw:
            self._send_text(400, "Falta el parametro file.")
            return
        target = _safe_path(EXPORT_ROOT, raw.replace("\\", "/"))
        if target is None or not target.is_file():
            self._send_text(404, "Archivo no encontrado.")
            return
        self._send_file(target)

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[AgenteBD] " + fmt % args + "\n")


def _safe_path(root: Path, relative: str) -> Optional[Path]:
    relative = relative.replace("\\", "/").lstrip("/")
    candidate = (root / relative).resolve()
    root = root.resolve()
    if candidate == root:
        return None
    if root not in candidate.parents:
        return None
    return candidate


def _relative_to_exports(value: str) -> str:
    try:
        path = Path(value).resolve()
        return str(path.relative_to(EXPORT_ROOT.resolve())).replace("\\", "/")
    except (ValueError, OSError):
        return ""


def run_server(host: str = "127.0.0.1", port: int = 8000, open_browser: bool = False) -> None:
    if not (WEB_ROOT / "index.html").is_file():
        raise FileNotFoundError(
            f"No se encontro la interfaz web en {WEB_ROOT / 'index.html'}"
        )
    EXPORT_ROOT.mkdir(parents=True, exist_ok=True)
    agent = Agent()
    server = AgentHTTPServer((host, port), AgentHandler, agent)
    url = f"http://{host}:{port}"
    print(f"AgenteBD escuchando en {url}")
    print("Presiona Ctrl+C para detener el servidor.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
    finally:
        server.server_close()
