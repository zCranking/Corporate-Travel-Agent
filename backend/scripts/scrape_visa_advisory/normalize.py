"""Stage 2: normalize raw source data into the seed_data schemas.

Advisories: State Dept records -> {country, level, summary, ...} rows.
Visa: Wikipedia visa-requirements wikitable -> {nationality, destination,
requirement, ...} rows using a controlled vocabulary for `requirement`.

Wording the vocabulary mapping doesn't recognize is NOT silently guessed:
the row is emitted with requirement="unknown" and collected in the returned
`unmapped` list so new edge cases surface in the pipeline report.
"""

from __future__ import annotations

import re
from datetime import date

from bs4 import BeautifulSoup

from common import country_to_iso

LEVEL_NAMES = {
    1: "Exercise Normal Precautions",
    2: "Exercise Increased Caution",
    3: "Reconsider Travel",
    4: "Do Not Travel",
}

_LEVEL_RE = re.compile(r"Level (\d)")
_FOOTNOTE_RE = re.compile(r"\[[\w\s]+\]")
_TAG_RE = re.compile(r"<[^>]+>")

# Controlled vocabulary for the `requirement` field (checked in order —
# first match wins, so more specific phrases come first).
_REQUIREMENT_PATTERNS: list[tuple[str, str]] = [
    ("evisa / visa on arrival", "evisa"),
    ("e-visa / visa on arrival", "evisa"),
    ("visa on arrival / evisa", "visa_on_arrival"),
    ("electronic travel authorization", "eta"),
    ("electronic travel authorisation", "eta"),
    ("electronic travel authority", "eta"),
    ("electronic border system", "eta"),
    ("entry permit on arrival", "visa_on_arrival"),
    ("visitor's permit on arrival", "visa_on_arrival"),
    ("permit on arrival", "visa_on_arrival"),
    ("visa issuance suspended", "admission_refused"),
    ("evisitor", "eta"),
    ("visa waiver program", "eta"),   # e.g. US VWP requires an ESTA
    ("online visa", "evisa"),
    ("e-voa", "visa_on_arrival"),
    ("admission restricted", "admission_refused"),
    ("electronic entry visa", "evisa"),
    ("visa not required", "visa_free"),
    ("visa-free", "visa_free"),
    ("freedom of movement", "visa_free"),
    ("visa on arrival", "visa_on_arrival"),
    ("evisa", "evisa"),
    ("e-visa", "evisa"),
    ("visa required", "visa_required"),
    ("admission refused", "admission_refused"),
    ("travel banned", "admission_refused"),
    ("travel restricted", "visa_required"),
    ("eta", "eta"),
]


def _clean(text: str) -> str:
    text = _FOOTNOTE_RE.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def _strip_html(html: str) -> str:
    return _clean(_TAG_RE.sub(" ", html))


# ---- advisories -----------------------------------------------------------

def normalize_advisories(raw: list[dict]) -> tuple[list[dict], list[str]]:
    unmapped: list[str] = []
    today = date.today().isoformat()
    # The feed contains exact duplicates and multiple territories sharing an
    # ISO code (e.g. Bonaire/Saba/Sint Eustatius are all BQ) — keep the most
    # recently published record per country code.
    best: dict[str, tuple[str, dict]] = {}
    for rec in raw:
        title = rec.get("Title", "")
        m = _LEVEL_RE.search(title)
        if not m:
            unmapped.append(f"advisory title without level: {title!r}")
            continue
        level = int(m.group(1))
        country_name = title.split(" - ")[0].strip()
        iso = country_to_iso(country_name)
        if not iso:
            unmapped.append(f"advisory country not resolved: {country_name!r}")
            continue
        summary = _strip_html(rec.get("Summary", ""))
        # First two sentences are enough for the brief; the link has the rest.
        summary_short = " ".join(re.split(r"(?<=[.!?]) ", summary)[:2])[:400]
        row = {
            "country": iso,
            "country_name": country_name,
            "level": level,
            "level_name": LEVEL_NAMES.get(level, f"Level {level}"),
            "summary": summary_short,
            "regional_cautions": [],
            "emergency_contacts": {},
            "link": rec.get("Link", ""),
            "as_of": today,
            "source": "US State Dept Consular Affairs API (travel.state.gov)",
        }
        published = rec.get("Published", "")
        if iso not in best or published > best[iso][0]:
            best[iso] = (published, row)
    rows = [row for _, row in best.values()]
    return rows, unmapped


# ---- visa rules -----------------------------------------------------------

def _map_requirement(raw_text: str) -> str | None:
    lowered = raw_text.lower()
    for phrase, vocab in _REQUIREMENT_PATTERNS:
        if phrase in lowered:
            return vocab
    return None


def _parse_stay_days(text: str) -> int | None:
    t = text.lower()
    m = re.search(r"(\d+)\s*day", t)
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*month", t)
    if m:
        return int(m.group(1)) * 30
    m = re.search(r"(\d+)\s*year", t)
    if m:
        return int(m.group(1)) * 365
    return None


def normalize_visa_rules(
    html: str, nationality: str, source_page: str
) -> tuple[list[dict], list[str]]:
    soup = BeautifulSoup(html, "html.parser")
    table = None
    for candidate in soup.find_all("table", class_="wikitable"):
        headers = [_clean(th.get_text()) for th in candidate.find_all("th")[:5]]
        if any("visa requirement" in h.lower() for h in headers):
            table = candidate
            break
    if table is None:
        return [], [f"{nationality}: no visa-requirements wikitable found"]

    rows, unmapped = [], []
    today = date.today().isoformat()
    for tr in table.find_all("tr"):
        cells = tr.find_all(["td", "th"])
        if len(cells) < 2 or cells[0].name != "td":
            continue  # header or malformed row
        country_name = _clean(cells[0].get_text())
        requirement_raw = _clean(cells[1].get_text())
        stay_raw = _clean(cells[2].get_text()) if len(cells) > 2 else ""
        if not country_name or not requirement_raw:
            continue
        iso = country_to_iso(country_name)
        if not iso:
            unmapped.append(f"visa country not resolved: {country_name!r}")
            continue
        requirement = _map_requirement(requirement_raw)
        if requirement is None:
            unmapped.append(
                f"visa wording not in vocabulary: {country_name!r} -> {requirement_raw!r}")
            requirement = "unknown"
        rows.append({
            "nationality": nationality,
            "destination_country": iso,
            "requirement": requirement,
            "allowed_stay_days": _parse_stay_days(stay_raw),
            "processing_days": _default_processing_days(requirement),
            "notes": f"{requirement_raw}" + (f"; stay: {stay_raw}" if stay_raw else ""),
            "source": f"Wikipedia: {source_page} (CC BY-SA; informational — "
                      "verify with consulate)",
            "as_of": today,
        })
    return rows, unmapped


def _default_processing_days(requirement: str) -> int | None:
    """Conservative defaults where the source doesn't state processing time —
    used by the T&E-5.2 check. Consular visas assume ~15 business days."""
    return {
        "visa_required": 15,
        "evisa": 7,
        "eta": 3,
        "visa_on_arrival": 0,
        "visa_free": None,
        "admission_refused": None,
        "unknown": None,
    }.get(requirement)
