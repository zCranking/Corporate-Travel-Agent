"""Shared helpers: disk cache, country-name -> ISO mapping."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pycountry

FIXTURES = Path(__file__).parent / "fixtures"
SEED_DATA = Path(__file__).parents[2] / "seed_data"

CACHE_MAX_AGE_DAYS = 7

# Names that appear in the sources but don't resolve via pycountry search.
COUNTRY_ALIASES = {
    "burma": "MM", "myanmar (burma)": "MM",
    "democratic republic of the congo": "CD", "republic of the congo": "CG",
    "cote d ivoire": "CI", "cote d'ivoire": "CI", "côte d'ivoire": "CI",
    "ivory coast": "CI",
    "north korea": "KP", "south korea": "KR", "korea, north": "KP",
    "korea, south": "KR",
    "russia": "RU", "syria": "SY", "iran": "IR", "laos": "LA",
    "vietnam": "VN", "venezuela": "VE", "bolivia": "BO", "moldova": "MD",
    "tanzania": "TZ", "the bahamas": "BS", "bahamas": "BS",
    "the gambia": "GM", "gambia": "GM", "cabo verde": "CV",
    "cape verde": "CV",
    "east timor": "TL", "timor-leste": "TL", "micronesia": "FM",
    "macau": "MO", "hong kong": "HK", "taiwan": "TW",
    "vatican city": "VA", "kosovo": "XK", "palestinian territories": "PS",
    "israel, the west bank and gaza": "IL",
    "turkey": "TR", "türkiye": "TR", "czechia": "CZ", "czech republic": "CZ",
    "eswatini": "SZ", "swaziland": "SZ", "north macedonia": "MK",
    "brunei": "BN", "sao tome and principe": "ST",
    "são tomé and príncipe": "ST",
    "saint kitts and nevis": "KN", "st kitts and nevis": "KN",
    "saint vincent and the grenadines": "VC",
    "saint lucia": "LC", "united kingdom": "GB",
    # Names pycountry's fuzzy search gets wrong or can't resolve:
    "niger": "NE",  # fuzzy search returns Nigeria (NG) — must be pinned
    "the kyrgyz republic": "KG", "kyrgyz republic": "KG",
    "curacao": "CW", "curaçao": "CW",
    "sint maarten": "SX",
    "sint eustatius": "BQ", "bonaire": "BQ", "saba": "BQ",
    "mainland china, hong kong & macau": "CN",
    "french west indies": "GP",
    "australia and territories": "AU",
    "united kingdom and crown dependencies": "GB",
}


def country_to_iso(name: str) -> str | None:
    """Country display name -> ISO 3166-1 alpha-2, or None if unresolvable."""
    cleaned = name.strip().lower().rstrip("*").strip()
    # State Dept sometimes titles records "<Country> Travel Advisory".
    cleaned = re.sub(r"\s+travel advisory$", "", cleaned)
    if cleaned in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[cleaned]
    try:
        matches = pycountry.countries.search_fuzzy(cleaned)
        return matches[0].alpha_2
    except LookupError:
        return None


def cache_path(name: str) -> Path:
    FIXTURES.mkdir(exist_ok=True)
    return FIXTURES / name


def load_cache(name: str, max_age_days: int = CACHE_MAX_AGE_DAYS):
    """Return cached JSON if present and fresh, else None."""
    path = cache_path(name)
    if not path.exists():
        return None
    age_days = (time.time() - path.stat().st_mtime) / 86400
    if age_days > max_age_days:
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_cache(name: str, data) -> None:
    cache_path(name).write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8")
