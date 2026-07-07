"""Local (no-API-key) intent-parser tests."""

from datetime import date

import pytest

from app.intent_parser import IntentParseError, _parse_dates, _parse_local

TODAY = date(2026, 7, 6)


class TestDateParsing:
    @pytest.mark.parametrize("text,depart,ret", [
        ("São Paulo Mar 3-5", date(2027, 3, 3), date(2027, 3, 5)),
        ("Tokyo November 10 to 14", date(2026, 11, 10), date(2026, 11, 14)),
        ("London Sep 2 - 4", date(2026, 9, 2), date(2026, 9, 4)),
        ("trip 2027-03-03 to 2027-03-05", date(2027, 3, 3), date(2027, 3, 5)),
        ("visit 12/28 to 1/2", date(2026, 12, 28), date(2027, 1, 2)),  # year wrap
        ("Berlin Dec 28 to Jan 2", date(2026, 12, 28), date(2027, 1, 2)),
    ])
    def test_patterns(self, text, depart, ret):
        assert _parse_dates(text, TODAY) == (depart, ret)

    def test_past_dates_roll_to_next_year(self):
        depart, _ = _parse_dates("QBR Mar 3-5", TODAY)  # March already passed
        assert depart.year == TODAY.year + 1

    def test_no_dates_returns_none(self):
        assert _parse_dates("I need to go to Paris sometime", TODAY) is None


class TestLocalParse:
    def test_city_and_dates(self, airports):
        intent = _parse_local("I need to be in Sao Paulo for the client QBR, Mar 3-5.",
                              "T", "US", "LAX", TODAY, airports)
        assert intent.destination_airport == "GRU"
        assert intent.destination_country == "BR"
        assert (intent.return_date - intent.depart_date).days == 2

    def test_iata_code_in_message_wins(self, airports):
        intent = _parse_local("Fly me to NRT Nov 10-14", "T", "US", "LAX",
                              TODAY, airports)
        assert intent.destination_airport == "NRT"

    def test_economy_keyword_sets_cabin(self, airports):
        intent = _parse_local("Economy trip to London Sep 2-4", "T", "US",
                              "LAX", TODAY, airports)
        assert intent.cabin_preference == "economy"

    def test_missing_destination_raises(self, airports):
        with pytest.raises(IntentParseError, match="destination"):
            _parse_local("I need to travel somewhere Mar 3-5", "T", "US",
                         "LAX", TODAY, airports)

    def test_missing_dates_raises(self, airports):
        with pytest.raises(IntentParseError, match="dates"):
            _parse_local("I need to be in Tokyo soon", "T", "US", "LAX",
                         TODAY, airports)

    def test_bad_origin_raises(self, airports):
        with pytest.raises(IntentParseError, match="origin"):
            _parse_local("Tokyo Nov 10-14", "T", "US", "QQQ", TODAY, airports)
