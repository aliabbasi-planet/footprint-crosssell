"""Local discovery run: jobs -> Places -> validated landing rows. Mirrors the n8n
workflow so the pipeline can be run manually from a laptop."""
from __future__ import annotations

from ..resolution.matcher import BrandMatcher
from ..validation.checks import validate_place
from .places_client import PlacesClient


def discover_job(client: PlacesClient, job: dict, matcher: BrandMatcher) -> list[dict]:
    places = client.search_text(
        job["text_query"],
        region_code=job.get("region_code"),
        included_type=job.get("included_type"),
    )
    seen: set[str] = set()
    rows: list[dict] = []
    for place in places:
        row = validate_place(place, job, matcher)
        place_id = row.get("place_id")
        if not place_id or place_id in seen:
            continue
        seen.add(place_id)
        rows.append(row)
    return rows


def discover_all(client: PlacesClient, jobs, matcher: BrandMatcher | None = None) -> list[dict]:
    matcher = matcher or BrandMatcher.from_seeds()
    out: list[dict] = []
    for job in jobs:
        out.extend(discover_job(client, job, matcher))
    return out
