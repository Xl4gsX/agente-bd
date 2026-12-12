"""API HTTP de app/server.py, con el servidor real en un puerto libre."""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from typing import Any, Tuple

from helpers import Agent, example_text

from app.server import AgentHandler, AgentHTTPServer


class QuietHandler(AgentHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = AgentHTTPServer(("127.0.0.1", 0), QuietHandler, Agent())
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, path: str, body: Any = None) -> Tuple[int, bytes]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, method="POST" if data else "GET")
        if data:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.code, exc.read()

    def json_request(self, path: str, body: Any = None) -> Tuple[int, Any]:
        status, raw = self.request(path, body)
        return status, json.loads(raw)

    def test_health(self) -> None:
        status, data = self.json_request("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertFalse(data["llm"]["enabled"])

    def test_static_files(self) -> None:
        for path in ("/", "/app.js", "/styles.css"):
            with self.subTest(path=path):
                status, body = self.request(path)
                self.assertEqual(status, 200)
                self.assertTrue(body)

    def test_unknown_file_is_404(self) -> None:
        self.assertEqual(self.request("/no-existe.js")[0], 404)

    def test_analyze_answers_reset(self) -> None:
        status, snap = self.json_request(
            "/api/analyze",
            {"requirement": example_text("ventas"), "use_llm": False, "engine": "sqlite"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(snap["entities"])

        status, current = self.json_request("/api/snapshot")
        self.assertEqual(status, 200)
        self.assertEqual(len(current["entities"]), len(snap["entities"]))

        question = next(q for q in snap["questions"] if q["options"])
        status, answered = self.json_request("/api/answers", {"answers": {question["id"]: question["options"][0]}})
        self.assertEqual(status, 200)
        self.assertIn(question["id"], answered["answered"])

        status, empty = self.json_request("/api/reset", {})
        self.assertEqual(status, 200)
        self.assertEqual(empty["entities"], [])

    def test_empty_requirement_is_400(self) -> None:
        status, data = self.json_request("/api/analyze", {"requirement": "   "})
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_explain_without_question_is_400(self) -> None:
        self.assertEqual(self.json_request("/api/explain", {})[0], 400)

    def test_download_rejects_path_traversal(self) -> None:
        for name in ("../run.py", "..\\run.py", "../app/server.py", "/etc/passwd"):
            with self.subTest(file=name):
                status, body = self.request("/api/download?file=" + urllib.request.quote(name))
                self.assertNotEqual(status, 200)
                self.assertNotIn(b"import", body)

    def test_static_rejects_path_traversal(self) -> None:
        status, body = self.request("/../run.py")
        self.assertNotEqual(status, 200)
        self.assertNotIn(b"argparse", body)


if __name__ == "__main__":
    unittest.main()
