"""Google Places API (New) client — STANDARD tier (Text Search).

Uses only stdlib urllib so the package has no hard runtime dependency. The field
mask is limited to Essentials/Pro fields (see config). This mirrors exactly what
the n8n HTTP Request node does, for local/manual runs."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from .. import config


class PlacesError(RuntimeError):
    pass


class PlacesClient:
    def __init__(self, api_key: str | None = None, *, endpoint: str = config.PLACES_ENDPOINT,
                 field_mask: str = config.PLACES_FIELD_MASK):
        self.api_key = api_key or os.environ.get("GOOGLE_PLACES_API_KEY")
        if not self.api_key:
            raise PlacesError(
                "No Google Places API key. Set GOOGLE_PLACES_API_KEY or pass api_key. "
                "Store it via /secrets; do not hard-code it."
            )
        self.endpoint = endpoint
        self.field_mask = field_mask

    def _post(self, body: dict) -> dict:
        data = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(self.endpoint, data=data, method="POST")
        request.add_header("Content-Type", "application/json")
        request.add_header("X-Goog-Api-Key", self.api_key)
        request.add_header("X-Goog-FieldMask", self.field_mask)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            raise PlacesError(f"Places HTTP {error.code}: {detail}") from error

    def search_text(self, text_query: str, *, region_code: str | None = None,
                    included_type: str | None = None,
                    page_size: int = config.PLACES_PAGE_SIZE,
                    max_pages: int = config.PLACES_MAX_PAGES) -> list[dict]:
        """Return up to ~60 places for a text query (3 pages x 20), standard tier."""
        results: list[dict] = []
        page_token: str | None = None
        for _ in range(max_pages):
            body: dict = {"textQuery": text_query, "pageSize": page_size}
            if region_code:
                body["regionCode"] = region_code
            if included_type:
                body["includedType"] = included_type
                body["strictTypeFiltering"] = True
            if page_token:
                body["pageToken"] = page_token
            payload = self._post(body)
            results.extend(payload.get("places") or [])
            page_token = payload.get("nextPageToken")
            if not page_token:
                break
            time.sleep(config.PLACES_PAGE_PAUSE_SECONDS)
        return results
