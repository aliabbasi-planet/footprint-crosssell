"""SerpApi Google AI Mode client — stdlib urllib only (no hard dependency).

One GET per question to the google_ai_mode engine:
    {endpoint}?engine=google_ai_mode&q=...&api_key=...
This is the programmatic form of asking a question in Google AI Mode
(search.google/ways-to-search/ai-mode/) — the same route the sister team used for
AI_WORKSPACE.LEAD_GEN. The response carries `text_blocks` (typed paragraphs/lists
with reference_indexes), a `references` array (the citations), `reconstructed_markdown`
(the full answer), and `search_metadata` (id, created_at, google_ai_mode_url).

The parsing functions are module-level and pure (no network) so they are unit-tested
directly. Only `ai_mode_search` touches the network. The key is read from the env var
named by config.SERPAPI_API_KEY_ENV (secret store); it is never hard-coded and the
request URL (which carries the key as a query param, per SerpApi) is never logged.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .. import config


class SerpApiError(RuntimeError):
    pass


# -- pure parsing helpers (no network) --------------------------------------
def answer_text(payload: dict) -> str:
    """Flatten every text block's snippet into one string (lists recurse)."""
    blocks = payload.get("text_blocks") or []
    return "\n".join(_block_text(b) for b in blocks).strip()


def _block_text(block: dict) -> str:
    if not isinstance(block, dict):
        return ""
    parts: list[str] = []
    snippet = block.get("snippet")
    if snippet:
        parts.append(str(snippet))
    for item in block.get("list") or []:
        if isinstance(item, dict):
            title = item.get("title")
            if title:
                parts.append(str(title))
            for inner in item.get("text_blocks") or []:
                parts.append(_block_text(inner))
            snip = item.get("snippet")
            if snip:
                parts.append(str(snip))
    return "\n".join(p for p in parts if p)


def references(payload: dict) -> list[dict]:
    """Distinct citations as {index, url, title, source}. `link` is the source URL."""
    out: list[dict] = []
    seen: set[str] = set()
    for ref in payload.get("references") or []:
        if not isinstance(ref, dict):
            continue
        url = ref.get("link") or ref.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        out.append({
            "index": ref.get("index"),
            "url": url,
            "title": ref.get("title"),
            "source": ref.get("source"),
        })
    return out


def parse_ai_mode(payload: dict) -> dict:
    """Normalize a raw google_ai_mode payload to the fields the runner lands."""
    meta = payload.get("search_metadata") or {}
    md = payload.get("reconstructed_markdown")
    return {
        "text": answer_text(payload),
        "markdown": md,
        "references": references(payload),
        "search_id": meta.get("id"),
        "ai_mode_url": meta.get("google_ai_mode_url"),
        "created_at": meta.get("created_at"),
        "status": meta.get("status"),
        "raw": payload,
    }


class SerpApiAiModeClient:
    def __init__(self, api_key: str | None = None, *,
                 engine: str = config.SERPAPI_AI_MODE_ENGINE,
                 endpoint: str = config.SERPAPI_ENDPOINT):
        self.api_key = api_key or os.environ.get(config.SERPAPI_API_KEY_ENV)
        if not self.api_key:
            raise SerpApiError(
                f"No SerpApi key. Set {config.SERPAPI_API_KEY_ENV} or pass api_key. "
                "Store it via the secret store; do not hard-code it."
            )
        self.engine = engine
        self.endpoint = endpoint

    def ai_mode_search(self, query: str, *, hl: str = "en") -> dict:
        """Ask one AI Mode question. Returns parse_ai_mode(...) of the response."""
        params = {
            "engine": self.engine,
            "q": query,
            "hl": hl,
            "api_key": self.api_key,
        }
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(url, method="GET")
        request.add_header("Accept", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            raise SerpApiError(f"SerpApi HTTP {error.code}: {detail}") from error
        if (payload.get("search_metadata") or {}).get("status") == "Error" or payload.get("error"):
            raise SerpApiError(f"SerpApi error: {payload.get('error') or 'unknown'}")
        return parse_ai_mode(payload)
