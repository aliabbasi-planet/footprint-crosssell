"""String + country normalization used by brand matching.

Unicode-aware (accents) and legal-suffix stripping, so external names that are the
same entity introduced differently (e.g. "Hotel Mercure ..." vs "Accor S.A.") have
a fair chance to match internal canonical names.
"""
from __future__ import annotations

import re
import unicodedata

# Common company legal suffixes to drop before matching (word tokens).
_LEGAL_SUFFIXES = {
    "sas", "sa", "sarl", "gmbh", "ag", "ltd", "limited", "inc", "incorporated",
    "plc", "llc", "llp", "bv", "nv", "spa", "srl", "co", "corp", "corporation",
    "company", "group", "groupe", "holding", "holdings", "international",
    "kg", "oy", "ab", "as", "aps", "pte", "sdn", "bhd", "pty",
}

_PUNCT_RE = re.compile(r"[^a-z0-9]+")
_WS_RE = re.compile(r"\s+")
_BRAND_KEY_RE = re.compile(r"[^A-Z0-9]+")

# Country surface-form -> internal canonical (UPPERCASE).
COUNTRY_ALIASES = {
    "USA": "UNITED STATES",
    "US": "UNITED STATES",
    "U.S.": "UNITED STATES",
    "U.S.A.": "UNITED STATES",
    "UNITED STATES OF AMERICA": "UNITED STATES",
    "UK": "UNITED KINGDOM",
    "U.K.": "UNITED KINGDOM",
    "GREAT BRITAIN": "UNITED KINGDOM",
    "ENGLAND": "UNITED KINGDOM",
    "TURKIYE": "TURKEY",
    "TÜRKIYE": "TURKEY",
    "UAE": "UNITED ARAB EMIRATES",
    "U.A.E.": "UNITED ARAB EMIRATES",
    "CZECHIA": "CZECH REPUBLIC",
    "KOREA": "SOUTH KOREA",
    "REPUBLIC OF KOREA": "SOUTH KOREA",
}


def strip_accents(text: str) -> str:
    """Remove diacritics: 'hôtel' -> 'hotel', 'İstanbul' -> 'istanbul'."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _merge_single_letters(tokens: list[str]) -> list[str]:
    """Join runs of single-letter tokens so dotted abbreviations collapse:
    ['accor', 's', 'a'] -> ['accor', 'sa'] (so the 'sa' legal suffix is caught)."""
    out: list[str] = []
    buffer: list[str] = []
    for token in tokens:
        if len(token) == 1:
            buffer.append(token)
            continue
        if buffer:
            out.append("".join(buffer))
            buffer = []
        out.append(token)
    if buffer:
        out.append("".join(buffer))
    return out


def normalize_name(text: str, *, drop_legal: bool = True) -> str:
    """Lowercase, de-accent, strip punctuation + legal suffixes, collapse spaces."""
    if not text:
        return ""
    base = strip_accents(text).lower()
    base = _PUNCT_RE.sub(" ", base)
    base = _WS_RE.sub(" ", base).strip()
    if drop_legal and base:
        tokens = _merge_single_letters(base.split(" "))
        tokens = [t for t in tokens if t not in _LEGAL_SUFFIXES]
        base = " ".join(tokens) if tokens else base
    return base


def normalize_country(text: str) -> str:
    """Uppercase + trim + alias to the internal canonical country label."""
    if not text:
        return ""
    key = _WS_RE.sub(" ", text).strip().upper()
    return COUNTRY_ALIASES.get(key, key)


def brand_key(text: str) -> str:
    """Population join key. Mirrors the SQL view EXACTLY so CSV-side keys line up
    with ENTERPRISE_POPULATION.brand_key:
        trim(regexp_replace(upper(brand), '[^A-Z0-9]+', ' '))
    Note: deliberately does NOT strip accents (SQL doesn't either), so both sides
    turn accented letters into the same spaces, e.g. 'Intermarché' -> 'INTERMARCH'."""
    if not text:
        return ""
    return _BRAND_KEY_RE.sub(" ", str(text).upper()).strip()
