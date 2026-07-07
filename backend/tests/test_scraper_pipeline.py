"""Scraping-pipeline tests, run against the cached fixtures (no network)."""

import json
import sys
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "scripts" / "scrape_visa_advisory"
sys.path.insert(0, str(SCRAPER))

from common import country_to_iso                        # noqa: E402
from normalize import (                                  # noqa: E402
    _map_requirement,
    _parse_stay_days,
    normalize_advisories,
    normalize_visa_rules,
)
from validate import validate_advisories, validate_visa_rules  # noqa: E402

FIXTURES = SCRAPER / "fixtures"

needs_fixtures = pytest.mark.skipif(
    not (FIXTURES / "advisories_raw.json").exists(),
    reason="run scripts/scrape_visa_advisory/run.py once to create fixtures")


class TestCountryMapping:
    def test_niger_is_not_nigeria(self):
        assert country_to_iso("Niger") == "NE"
        assert country_to_iso("Nigeria") == "NG"

    def test_aliases(self):
        assert country_to_iso("Burma") == "MM"
        assert country_to_iso("Curaçao") == "CW"
        assert country_to_iso("Mexico Travel Advisory") == "MX"

    def test_unresolvable_returns_none(self):
        assert country_to_iso("Atlantis") is None


class TestVocabulary:
    @pytest.mark.parametrize("raw,expected", [
        ("Visa not required", "visa_free"),
        ("eVisa", "evisa"),
        ("Visa on arrival", "visa_on_arrival"),
        ("Electronic Travel Authorisation", "eta"),
        ("Electronic Travel Authority", "eta"),
        ("Visa required", "visa_required"),
        ("Visa Issuance Suspended", "admission_refused"),
        ("eVisa / Visa on arrival", "evisa"),
    ])
    def test_mapping(self, raw, expected):
        assert _map_requirement(raw) == expected

    def test_unmapped_wording_returns_none_not_a_guess(self):
        assert _map_requirement("Special diplomatic laissez-passer") is None

    def test_stay_parsing(self):
        assert _parse_stay_days("90 days") == 90
        assert _parse_stay_days("6 months") == 180
        assert _parse_stay_days("freedom of movement") is None


@needs_fixtures
class TestOnRealFixtures:
    def test_advisories_normalize_and_validate(self):
        raw = json.loads((FIXTURES / "advisories_raw.json").read_text(encoding="utf-8"))
        rows, _ = normalize_advisories(raw)
        warnings = validate_advisories(rows)  # raises on structural problems
        assert len(rows) > 150
        assert not any("incomplete" in w for w in warnings)

    def test_us_visa_page_normalizes_clean(self):
        cached = json.loads((FIXTURES / "visa_wiki_US.json").read_text(encoding="utf-8"))
        rows, unmapped = normalize_visa_rules(cached["html"], "US", cached["page"])
        validate_visa_rules(rows)
        assert len(rows) > 150
        assert unmapped == []  # every wording is in the controlled vocabulary
