"""Gemini client for lead-gen enrichment — stdlib urllib only (no hard dep).

Two calls, because Gemini 2.5 cannot combine Google-Search grounding with a
responseSchema in one request:
  * grounded_retrieve  — step 1: ask with the google_search tool; return the
                         answer text + the citation allowlist (groundingMetadata).
  * generate_json      — step 2 (fallback): no tools, responseSchema on; turn the
                         grounded notes into typed fields. The governed default
                         for step 2 is Cortex in-warehouse (see int_lead_enrichment
                         model); this method is the no-Cortex-entitlement fallback.

Key is read from the env var named by config.GEMINI_API_KEY_ENV (secret store),
never hard-coded.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .. import config


class GeminiError(RuntimeError):
    pass


class GeminiClient:
    def __init__(self, api_key: str | None = None, *, model: str | None = None,
                 endpoint: str = config.GEMINI_ENDPOINT):
        self.api_key = api_key or os.environ.get(config.GEMINI_API_KEY_ENV)
        if not self.api_key:
            raise GeminiError(
                f"No Gemini API key. Set {config.GEMINI_API_KEY_ENV} or pass api_key. "
                "Store it via the secret store; do not hard-code it."
            )
        self.model = model or config.GEMINI_MODEL
        self.endpoint = endpoint.rstrip("/")

    def _post(self, body: dict, *, model: str | None = None) -> dict:
        url = f"{self.endpoint}/{model or self.model}:generateContent"
        data = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(url, data=data, method="POST")
        request.add_header("Content-Type", "application/json")
        request.add_header("x-goog-api-key", self.api_key)  # header, not URL, to avoid key leakage
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            raise GeminiError(f"Gemini HTTP {error.code}: {detail}") from error

    # -- step 1: grounded retrieval -----------------------------------------
    def grounded_retrieve(self, prompt: str, *, model: str | None = None) -> dict:
        """Ask with Google Search grounding on. Returns text + citations + raw."""
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "tools": [{"google_search": {}}],
        }
        payload = self._post(body, model=model)
        return {
            "text": _answer_text(payload),
            "citations": _citations(payload),
            "grounding_enabled": True,
            "model": model or self.model,
            "raw": payload,
        }

    # -- step 2 (fallback): structured extraction, no tools ------------------
    def generate_json(self, prompt: str, *, response_schema: dict | None = None,
                      model: str | None = None) -> dict:
        """No-tools call with JSON mode on. Returns {"data": parsed|None, "raw": ...}."""
        gen_config: dict = {"responseMimeType": "application/json"}
        if response_schema:
            gen_config["responseSchema"] = response_schema
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": gen_config,
        }
        payload = self._post(body, model=model)
        text = _answer_text(payload)
        data = None
        if text:
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                data = None
        return {"data": data, "raw": payload}


def _answer_text(payload: dict) -> str:
    """Concatenate all text parts of the first candidate."""
    candidates = payload.get("candidates") or []
    if not candidates:
        return ""
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    return "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()


def _citations(payload: dict) -> list[dict]:
    """Distinct source URLs from groundingMetadata.groundingChunks[].web."""
    candidates = payload.get("candidates") or []
    if not candidates:
        return []
    meta = candidates[0].get("groundingMetadata") or {}
    out: list[dict] = []
    seen: set[str] = set()
    for chunk in meta.get("groundingChunks") or []:
        web = (chunk or {}).get("web") or {}
        url = web.get("uri")
        if url and url not in seen:
            seen.add(url)
            out.append({"url": url, "title": web.get("title")})
    return out
