"""End-to-end loop tests: the conflict-driven re-planning state machine."""

from datetime import date, timedelta

from app.memo import build_approval_memo, build_duty_of_care_brief
from app.orchestrator import run_loop
from app.trace import Trace


def _run(intent, policy, rates, visa_advisory, flights, hotels, fx):
    trace = Trace()
    result = run_loop(intent, policy, rates, visa_advisory, flights, hotels,
                      fx, trace, use_llm_review=False)
    return result, trace


class TestHappyPath:
    def test_sao_paulo_replans_to_approved(self, sao_paulo_intent, policy, rates,
                                           visa_advisory, flights, hotels, fx):
        result, trace = _run(sao_paulo_intent, policy, rates, visa_advisory,
                             flights, hotels, fx)
        assert result.state == "APPROVED"
        assert result.iterations >= 2  # at least one conflict-driven replan
        # every segment obeys T&E-2.2
        for booking in (result.itinerary.outbound, result.itinerary.inbound):
            for seg in booking.segments:
                assert seg.cabin == "economy" or seg.duration_hours >= 8.0
        # hotel is the negotiated property
        assert result.itinerary.hotel.negotiated

    def test_retrieval_reruns_every_iteration(self, sao_paulo_intent, policy,
                                              rates, visa_advisory, flights,
                                              hotels, fx):
        result, trace = _run(sao_paulo_intent, policy, rates, visa_advisory,
                             flights, hotels, fx)
        iterations = {e.iteration for e in trace.events}
        for i in iterations:
            names = {e.name for e in trace.events
                     if e.iteration == i and e.kind == "retrieve"}
            assert "policy_lookup" in names
            assert "visa_requirements_lookup" in names
            assert "travel_advisory_lookup" in names

    def test_arbitrary_destination_works(self, sao_paulo_intent, policy, rates,
                                         visa_advisory, flights, hotels, fx):
        intent = sao_paulo_intent.model_copy(update={
            "destination_city": "Tokyo", "destination_airport": "HND",
            "destination_country": "JP"})
        result, _ = _run(intent, policy, rates, visa_advisory, flights, hotels, fx)
        assert result.state in ("APPROVED", "NEEDS_HUMAN_REVIEW")
        assert result.itinerary.per_diem_region == "Asia-Pacific"


class TestEscalation:
    def test_unfixable_visa_conflict_escalates_immediately(
            self, sao_paulo_intent, policy, rates, visa_advisory, flights,
            hotels, fx):
        intent = sao_paulo_intent.model_copy(update={
            "depart_date": date.today() + timedelta(days=4),
            "return_date": date.today() + timedelta(days=6),
            "cabin_preference": "economy"})
        result, trace = _run(intent, policy, rates, visa_advisory, flights,
                             hotels, fx)
        assert result.state == "NEEDS_HUMAN_REVIEW"
        # escalated well before max replans (hotel fix is one iteration)
        assert result.iterations <= 3
        reasons = [e.detail.get("reason") for e in trace.events if e.kind == "state"]
        assert "unresolvable_blocking_conflicts" in reasons


class TestMemos:
    def test_memo_cites_every_conflict_clause(self, sao_paulo_intent, policy,
                                              rates, visa_advisory, flights,
                                              hotels, fx):
        result, trace = _run(sao_paulo_intent, policy, rates, visa_advisory,
                             flights, hotels, fx)
        memo = build_approval_memo(sao_paulo_intent, result)
        conflict_clauses = {e.detail["clause"] for e in trace.events
                            if e.kind == "conflict"}
        for clause_id in conflict_clauses:
            assert clause_id in memo

    def test_brief_carries_source_disclaimer(self, sao_paulo_intent, policy,
                                             rates, visa_advisory, flights,
                                             hotels, fx):
        result, _ = _run(sao_paulo_intent, policy, rates, visa_advisory,
                         flights, hotels, fx)
        brief = build_duty_of_care_brief(sao_paulo_intent, result)
        assert "confirm with official consulate sources" in brief
        assert "State Dept" in brief
