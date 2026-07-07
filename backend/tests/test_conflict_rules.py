"""Deterministic conflict-rule tests (tier 1 of the conflict engine)."""

from datetime import date, timedelta

from app.conflict_engine import check_conflicts
from app.models import (
    AdvisoryStatus,
    FlightBooking,
    FlightSegment,
    HotelBooking,
    Itinerary,
    VisaStatus,
)


def _itinerary(cabin="economy", short_leg_cabin=None, hotel_rate=210,
               negotiated=True) -> Itinerary:
    segments_out = [FlightSegment(origin="LAX", destination="MIA",
                                  duration_hours=4.8, flight_number="AA1",
                                  cabin=short_leg_cabin or cabin),
                    FlightSegment(origin="MIA", destination="GRU",
                                  duration_hours=8.2, flight_number="AA2",
                                  cabin=cabin)]
    segments_in = [FlightSegment(origin="GRU", destination="LAX",
                                 duration_hours=12.0, flight_number="LA1",
                                 cabin=cabin)]
    return Itinerary(
        outbound=FlightBooking(option_id="o", carrier="AA", route="LAX-GRU",
                               segments=segments_out, fare_usd=1000),
        inbound=FlightBooking(option_id="i", carrier="LA", route="GRU-LAX",
                              segments=segments_in, fare_usd=1000),
        hotel=HotelBooking(option_id="h", property="Test Hotel",
                           city="São Paulo", nightly_rate_usd=hotel_rate,
                           nights=2, negotiated=negotiated),
    )


def _check(itinerary, intent, visa=None, advisory=None, negotiated_hotels=None):
    return check_conflicts(
        intent, itinerary,
        visa or VisaStatus(requirement="visa_free"),
        advisory or AdvisoryStatus(level=1, level_name="Normal", summary=""),
        negotiated_hotels if negotiated_hotels is not None else [{"x": 1}],
    )


def codes(conflicts):
    return {c.code for c in conflicts}


class TestCabinRule:
    def test_business_on_short_leg_blocks(self, sao_paulo_intent):
        conflicts = _check(_itinerary(cabin="business", short_leg_cabin="business"),
                           sao_paulo_intent)
        assert "CABIN_CLASS_SEGMENT" in codes(conflicts)
        c = next(c for c in conflicts if c.code == "CABIN_CLASS_SEGMENT")
        assert c.clause_id == "T&E-2.2" and c.severity == "blocking"
        assert c.fix_hint["segment"] == "LAX-MIA"

    def test_business_only_on_long_legs_passes(self, sao_paulo_intent):
        conflicts = _check(_itinerary(cabin="business", short_leg_cabin="economy"),
                           sao_paulo_intent)
        assert "CABIN_CLASS_SEGMENT" not in codes(conflicts)


class TestHotelRules:
    def test_over_cap_blocks(self, sao_paulo_intent):
        conflicts = _check(_itinerary(hotel_rate=340), sao_paulo_intent)
        assert "HOTEL_RATE_CAP" in codes(conflicts)  # São Paulo cap is 300

    def test_non_negotiated_blocks_when_contract_exists(self, sao_paulo_intent):
        conflicts = _check(_itinerary(negotiated=False), sao_paulo_intent)
        assert "HOTEL_NOT_NEGOTIATED" in codes(conflicts)

    def test_non_negotiated_ok_when_no_contract_exists(self, sao_paulo_intent):
        conflicts = _check(_itinerary(negotiated=False), sao_paulo_intent,
                           negotiated_hotels=[])
        assert "HOTEL_NOT_NEGOTIATED" not in codes(conflicts)


class TestTimingAndDocs:
    def test_short_notice_needs_approval(self, sao_paulo_intent):
        intent = sao_paulo_intent.model_copy(update={
            "depart_date": date.today() + timedelta(days=5),
            "return_date": date.today() + timedelta(days=7)})
        conflicts = _check(_itinerary(), intent)
        c = next(c for c in conflicts if c.code == "ADVANCE_BOOKING")
        assert c.severity == "needs_approval" and c.clause_id == "T&E-1.1"

    def test_visa_processing_time_blocks(self, sao_paulo_intent):
        intent = sao_paulo_intent.model_copy(update={
            "depart_date": date.today() + timedelta(days=5),
            "return_date": date.today() + timedelta(days=7)})
        visa = VisaStatus(requirement="evisa", processing_days=10)
        conflicts = _check(_itinerary(), intent, visa=visa)
        assert "VISA_PROCESSING_TIME" in codes(conflicts)

    def test_unknown_visa_needs_approval(self, sao_paulo_intent):
        conflicts = _check(_itinerary(), sao_paulo_intent,
                           visa=VisaStatus(requirement="unknown"))
        assert "VISA_UNKNOWN" in codes(conflicts)

    def test_admission_refused_blocks(self, sao_paulo_intent):
        conflicts = _check(_itinerary(), sao_paulo_intent,
                           visa=VisaStatus(requirement="admission_refused"))
        c = next(c for c in conflicts if c.code == "ADMISSION_REFUSED")
        assert c.severity == "blocking"

    def test_level3_advisory_needs_approval(self, sao_paulo_intent):
        adv = AdvisoryStatus(level=3, level_name="Reconsider Travel", summary="")
        conflicts = _check(_itinerary(), sao_paulo_intent, advisory=adv)
        assert "ADVISORY_LEVEL" in codes(conflicts)

    def test_clean_itinerary_has_no_conflicts(self, sao_paulo_intent):
        assert _check(_itinerary(), sao_paulo_intent) == []
