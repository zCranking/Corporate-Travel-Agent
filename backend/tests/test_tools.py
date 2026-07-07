"""Tool-layer tests: airport resolution, flight modeling, hotels, policy RAG."""

from app.tools.flights import haversine_km


class TestAirports:
    def test_iata_lookup(self, airports):
        assert airports.get("GRU")["city"] == "São Paulo"
        assert airports.get("lax")["country"] == "US"  # case-insensitive
        assert airports.get("ZZZ") is None

    def test_city_resolution_accent_insensitive(self, airports):
        assert airports.resolve_city("Sao Paulo")["iata"] == airports.resolve_city("São Paulo")["iata"]

    def test_find_city_in_text(self, airports):
        hit = airports.find_city_in_text("I need to be in Sao Paulo for the QBR")
        assert hit is not None and hit["country"] == "BR"

    def test_find_city_excludes_origin(self, airports):
        lax_city = airports.get("LAX")["city"]  # "Los Angeles"
        hit = airports.find_city_in_text(
            f"Flying from {lax_city} to London", exclude_iatas={"LAX"})
        assert hit is not None and hit["country"] == "GB"


class TestFlights:
    def test_haversine_known_distance(self):
        # LAX <-> JFK great-circle is ~3,974 km
        dist = haversine_km(33.9425, -118.408, 40.6398, -73.7789)
        assert 3900 < dist < 4050

    def test_long_haul_duration_over_business_threshold(self, flights):
        options = flights.fare_search("LAX-GRU")
        direct = next(o for o in options if len(o["segments"]) == 1)
        assert direct["segments"][0]["duration_hours"] >= 8.0

    def test_business_costs_more_than_economy(self, flights):
        for opt in flights.fare_search("LAX-LHR"):
            assert opt["fares"]["business"] > opt["fares"]["economy"]

    def test_cheapest_first_ordering(self, flights):
        options = flights.fare_search("LAX-GRU", "economy")
        fares = [o["fares"]["economy"] for o in options]
        assert fares == sorted(fares)

    def test_unknown_route_returns_empty(self, flights):
        assert flights.fare_search("XXX-YYY") == []

    def test_deterministic(self, flights):
        assert flights.fare_search("LHR-SIN") == flights.fare_search("LHR-SIN")


class TestHotels:
    def test_negotiated_present_for_sao_paulo(self, hotels):
        options = hotels.hotel_search("São Paulo")
        assert any(h["negotiated"] for h in options)

    def test_compliant_filter_prefers_negotiated(self, hotels):
        options = hotels.hotel_search("São Paulo", policy_compliant_only=True)
        assert options and all(h["negotiated"] for h in options)

    def test_compliant_filter_respects_cap_without_contracts(self, hotels):
        from app.policy_constants import hotel_rate_cap
        options = hotels.hotel_search("Tokyo", policy_compliant_only=True)
        cap = hotel_rate_cap("Tokyo")
        assert options and all(h["nightly_rate_usd"] <= cap for h in options)

    def test_unconstrained_includes_over_cap_option(self, hotels):
        from app.policy_constants import hotel_rate_cap
        options = hotels.hotel_search("Berlin")
        assert any(h["nightly_rate_usd"] > hotel_rate_cap("Berlin") for h in options)


class TestPolicyStore:
    def test_clauses_parsed_with_ids(self, policy):
        clause = policy.get("T&E-2.2")
        assert "8 hours" in clause.text

    def test_search_finds_cabin_clause(self, policy):
        ids = [c.clause_id for c in policy.search("business class cabin flight duration")]
        assert "T&E-2.2" in ids


class TestVisaAdvisory:
    def test_real_us_brazil_rule(self, visa_advisory):
        visa = visa_advisory.visa_requirements("US", "BR")
        assert visa.requirement == "evisa"
        assert "Wikipedia" in visa.source

    def test_unknown_pair_flagged_not_guessed(self, visa_advisory):
        assert visa_advisory.visa_requirements("FR", "BR").requirement == "unknown"

    def test_brazil_advisory_level(self, visa_advisory):
        adv = visa_advisory.travel_advisory("BR")
        assert 1 <= adv.level <= 4
        assert "State Dept" in adv.source


class TestFx:
    def test_usd_identity(self, fx):
        assert fx.rate("USD") == 1.0

    def test_brl_available(self, fx):
        rate = fx.rate("BRL")
        assert rate is not None and rate > 1

    def test_currency_mapping(self, fx):
        assert fx.currency_for_country("BR") == "BRL"
        assert fx.currency_for_country("ZZ") == "USD"  # fallback
