"""Apollo client for VERIFIED B2B contacts — stdlib urllib only, optional.

Contact name/title/email are personal data. They are admitted into an enrichment
record ONLY via this verified provider (method = APOLLO_VERIFIED) and only then
under a recorded lawful basis (see compliance.py). If no APOLLO_API_KEY is set,
the caller simply skips contacts — they stay WITHHELD, never invented.

Key is read from the env var named by config.APOLLO_API_KEY_ENV.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .. import config


class ApolloError(RuntimeError):
    pass


def available() -> bool:
    """True if an Apollo key is present (contacts enrichment can run)."""
    return bool(os.environ.get(config.APOLLO_API_KEY_ENV))


class ApolloClient:
    def __init__(self, api_key: str | None = None, *, endpoint: str = config.APOLLO_ENDPOINT):
        self.api_key = api_key or os.environ.get(config.APOLLO_API_KEY_ENV)
        if not self.api_key:
            raise ApolloError(
                f"No Apollo API key. Set {config.APOLLO_API_KEY_ENV} or pass api_key. "
                "Store it via the secret store; do not hard-code it."
            )
        self.endpoint = endpoint.rstrip("/")

    def _post(self, path: str, body: dict) -> dict:
        url = f"{self.endpoint}/{path.lstrip('/')}"
        data = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(url, data=data, method="POST")
        request.add_header("Content-Type", "application/json")
        request.add_header("X-Api-Key", self.api_key)
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            raise ApolloError(f"Apollo HTTP {error.code}: {detail}") from error

    def find_contact(self, *, domain: str | None = None, organization: str | None = None,
                     titles: list[str] | None = None) -> dict | None:
        """Return the top decision-maker as provenance-wrapped contact fields, or None.

        Fields carry source_url = the Apollo person profile so the record is auditable.
        """
        body: dict = {"page": 1, "per_page": 1}
        if domain:
            body["q_organization_domains"] = domain
        if organization:
            body["q_organization_name"] = organization
        if titles:
            body["person_titles"] = titles
        payload = self._post("mixed_people/search", body)
        people = payload.get("people") or payload.get("contacts") or []
        if not people:
            return None
        person = people[0]
        source_url = person.get("linkedin_url") or person.get("id")
        name = " ".join(x for x in [person.get("first_name"), person.get("last_name")] if x) or None
        return {
            "contact_name": {"value": name, "source_url": source_url, "confidence": 0.8},
            "contact_title": {"value": person.get("title"), "source_url": source_url, "confidence": 0.8},
            "contact_email": {"value": person.get("email"), "source_url": source_url, "confidence": 0.8},
        }
