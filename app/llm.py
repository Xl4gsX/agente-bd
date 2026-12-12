"""Cliente opcional para enriquecer el analisis con un LLM.

El agente funciona sin LLM (modo local basado en reglas). Si se configuran las
variables de entorno, se envia el requerimiento al proveedor elegido para
proponer entidades, relaciones y reglas adicionales. Toda propuesta del LLM se
marca como inferida y requiere confirmacion del estudiante.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Dict, List, Optional

PROVIDERS = {
    "groq": {
        "base": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
        "kind": "openai",
    },
    "openrouter": {
        "base": "https://openrouter.ai/api/v1",
        "model": "meta-llama/llama-3.3-70b-instruct:free",
        "kind": "openai",
    },
    "ollama": {
        "base": "http://localhost:11434/v1",
        "model": "llama3.2",
        "kind": "openai",
    },
    "openai": {
        "base": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "kind": "openai",
    },
    "freebuff": {
        "base": "https://open.freebuff.app/v1",
        "model": "freebuff/deepseek/deepseek-v4-flash",
        "kind": "openai",
    },
    "gemini": {
        "base": "https://generativelanguage.googleapis.com/v1beta",
        "model": "gemini-2.0-flash",
        "kind": "gemini",
    },
}

ENRICH_PROMPT = """Eres un analista de requerimientos de bases de datos relacionales.
Analiza el siguiente requerimiento en espanol y devuelve SOLO un objeto JSON valido,
sin markdown, con esta forma exacta:

{
  "entidades": [
    {"nombre": "Cliente", "atributos": ["id_cliente", "nombre", "correo"],
     "clave_primaria": "id_cliente", "debil": false}
  ],
  "relaciones": [
    {"origen": "Cliente", "destino": "Pedido", "cardinalidad": "1:N",
     "etiqueta": "realiza", "atributos": []}
  ],
  "reglas": ["un cliente no puede tener dos pedidos con el mismo folio"]
}

Reglas:
- Usa cardinalidades "1:1", "1:N", "M:N" o "?" si el texto no lo aclara.
- No inventes atributos que no se puedan inferir del texto; si faltan, dejalo asi.
- No inventes reglas de negocio.
- Los nombres deben estar en singular y en espanol.
- Si el requerimiento no menciona una relacion, no la agregues.

REQUERIMIENTO:
{requirement}
"""

EXPLAIN_PROMPT = """Eres un tutor socratico de bases de datos. El estudiante esta
aprendiendo a pasar de un requerimiento en lenguaje natural a un modelo E-R,
un modelo relacional y un script SQL. Explica con claridad, en espanol, en un
maximo de 8 lineas, sin dar una solucion completa para copiar: guia el razonamiento.

Contexto del modelo actual:
{context}

Pregunta del estudiante: {question}
"""


class LLMClient:
    def __init__(self) -> None:
        self.provider = (os.getenv("LLM_PROVIDER") or "").strip().lower()
        config = PROVIDERS.get(self.provider, {})
        self.kind = config.get("kind", "openai")
        self.base_url = (
            os.getenv("LLM_BASE_URL") or config.get("base", "")
        ).rstrip("/")
        self.model = os.getenv("LLM_MODEL") or config.get("model", "")
        self.api_key = os.getenv("LLM_API_KEY", "")
        self.timeout = int(os.getenv("LLM_TIMEOUT", "45"))
        self._last_error = ""

    # -- estado ------------------------------------------------------------
    def available(self) -> bool:
        if not self.provider or not self.base_url or not self.model:
            return False
        if self.provider == "ollama":
            return True
        if self.base_url.startswith(
            ("http://localhost", "http://127.0.0.1", "http://[::1]")
        ):
            return True
        return bool(self.api_key)

    def info(self) -> Dict[str, object]:
        return {
            "enabled": self.available(),
            "provider": self.provider or "local",
            "model": self.model if self.available() else "",
            "kind": self.kind if self.available() else "reglas",
            "privacy": (
                "El requerimiento se enviara al proveedor configurado."
                if self.available()
                else "Modo local: el requerimiento no sale de este equipo."
            ),
            "error": self._last_error,
        }

    @property
    def last_error(self) -> str:
        return self._last_error

    # -- llamadas ----------------------------------------------------------
    def _request(self, url: str, payload: dict) -> Optional[dict]:
        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key and self.kind == "openai":
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8", errors="replace")
                return json.loads(body)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            self._last_error = f"HTTP {exc.code}: {detail}"
        except Exception as exc:  # pragma: no cover - depende de la red
            self._last_error = str(exc)[:300]
        return None

    def _chat(self, prompt: str, json_mode: bool = True) -> Optional[str]:
        if not self.available():
            return None
        if self.kind == "gemini":
            return self._chat_gemini(prompt, json_mode)
        return self._chat_openai(prompt, json_mode)

    def _chat_openai(self, prompt: str, json_mode: bool) -> Optional[str]:
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": "Responde en espanol y sigue exactamente el formato pedido.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.1,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        response = self._request(url, payload)
        if response is None and json_mode:
            payload.pop("response_format", None)
            response = self._request(url, payload)
        if not response:
            return None
        try:
            return response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            self._last_error = "Respuesta inesperada del proveedor LLM."
            return None

    def _chat_gemini(self, prompt: str, json_mode: bool) -> Optional[str]:
        url = f"{self.base_url}/models/{self.model}:generateContent?key={self.api_key}"
        generation: Dict[str, object] = {"temperature": 0.1}
        if json_mode:
            generation["responseMimeType"] = "application/json"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": generation,
        }
        response = self._request(url, payload)
        if not response:
            return None
        try:
            return response["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError):
            self._last_error = "Respuesta inesperada de Gemini."
            return None

    # -- casos de uso ------------------------------------------------------
    def enrich(self, requirement: str) -> Optional[dict]:
        if not self.available() or not requirement.strip():
            return None
        content = self._chat(ENRICH_PROMPT.format(requirement=requirement), json_mode=True)
        if not content:
            return None
        parsed = _extract_json(content)
        if not isinstance(parsed, dict):
            self._last_error = "El LLM no devolvio JSON valido."
            return None
        return parsed

    def explain(self, context: str, question: str) -> Optional[str]:
        if not self.available():
            return None
        prompt = EXPLAIN_PROMPT.format(context=context[:4000], question=question[:800])
        content = self._chat(prompt, json_mode=False)
        return content.strip() if content else None


def _extract_json(text: str) -> Optional[dict]:
    clean = text.strip()
    clean = re.sub(r"^```(?:json)?\s*", "", clean, flags=re.IGNORECASE)
    clean = re.sub(r"\s*```$", "", clean)
    start = clean.find("{")
    end = clean.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    candidate = clean[start : end + 1]
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return None
