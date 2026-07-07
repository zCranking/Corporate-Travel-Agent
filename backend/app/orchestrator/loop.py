"""The plan -> retrieve -> check -> replan loop (PLAN.md §3).

An explicit state machine, not an implicit ReAct loop. Every retrieval is
re-run each iteration against the *current* itinerary, so the trace shows
re-retrieval after each conflict-driven change — the core demo claim.

Planning/replanning is deterministic (driven by conflict fix_hints), which
keeps the loop testable and fully offline-capable. The LLM contributes where
judgment is needed: intent parsing (app.intent_parser), the tier-2 conflict
review (conflict_engine.llm_review, run once on the rules-clean itinerary),
and memo prose (app.memo) — all optional, all clause-grounded.
"""

from __future__ import annotations

from ..conflict_engine import check_conflicts, llm_review
from ..models import (
    Conflict,
    FlightBooking,
    FlightSegment,
    HotelBooking,
    Itinerary,
    LoopResult,
    TripIntent,
)
from ..policy_constants import PER_DIEM_BY_REGION, per_diem_region
from ..tools import (
    FlightMarket,
    FxService,
    HotelMarket,
    PolicyStore,
    RatesStore,
    VisaAdvisoryStore,
)
from ..trace import Trace

MAX_REPLANS = 4


class RouteNotServedError(ValueError):
    """No flight options exist for the requested route."""


class Orchestrator:
    def __init__(
        self,
        policy: PolicyStore,
        rates: RatesStore,
        visa_advisory: VisaAdvisoryStore,
        flights: FlightMarket,
        hotels: HotelMarket,
        fx: FxService,
        trace: Trace,
        use_llm_review: bool = True,
    ) -> None:
        self.policy = policy
        self.rates = rates
        self.visa_advisory = visa_advisory
        self.flights = flights
        self.hotels = hotels
        self.fx = fx
        self.trace = trace
        self.use_llm_review = use_llm_review

    # ---- planning -------------------------------------------------------

    def _pick_flight(
        self,
        route: str,
        cabin_pref: str,
        forced_economy_segments: set[str],
        iteration: int,
    ) -> FlightBooking:
        options = self.flights.fare_search(route, cabin_pref)
        self.trace.log(iteration, "tool_call", "fare_search",
                       route=route, cabin=cabin_pref, options=len(options))
        if not options:
            raise RouteNotServedError(
                f"No flight options for {route} — check both airports exist "
                f"in the directory.")
        opt = options[0]  # lowest fare in the preferred cabin (T&E-2.3)

        segments = []
        for seg in opt["segments"]:
            seg_key = f"{seg['from']}-{seg['to']}"
            cabin = "economy" if seg_key in forced_economy_segments else cabin_pref
            segments.append(FlightSegment(
                origin=seg["from"], destination=seg["to"],
                duration_hours=seg["duration_hours"],
                flight_number=seg["flight"], cabin=cabin,
            ))

        # Options are priced per cabin for the whole itinerary; a mixed-cabin
        # pick is approximated as the mean of the two published fares.
        cabins_used = {s.cabin for s in segments}
        if cabins_used == {"economy"}:
            fare = opt["fares"]["economy"]
        elif len(cabins_used) == 1:
            fare = opt["fares"][cabin_pref]
        else:
            fare = round((opt["fares"]["economy"] + opt["fares"][cabin_pref]) / 2, 2)

        contract = self.rates.air_contract_for_route(route)
        self.trace.log(iteration, "retrieve", "negotiated_rates_lookup",
                       route=route, contract=contract["contract_id"] if contract else None)
        if contract:
            fare = round(fare * (1 - contract["discount_pct"] / 100), 2)

        return FlightBooking(
            option_id=opt["option_id"], carrier=opt["carrier"], route=route,
            segments=segments, fare_usd=fare,
            negotiated_contract=contract["contract_id"] if contract else None,
        )

    def _pick_hotel(
        self, city: str, nights: int, policy_compliant_only: bool, iteration: int
    ) -> HotelBooking:
        options = self.hotels.hotel_search(
            city, policy_compliant_only=policy_compliant_only)
        self.trace.log(iteration, "tool_call", "hotel_search",
                       city=city, policy_compliant_only=policy_compliant_only,
                       options=len(options))
        # Draft behavior mimics an unconstrained traveler preference: the
        # priciest property. Constrained re-plans take the cheapest compliant.
        opt = options[0] if policy_compliant_only \
            else max(options, key=lambda h: h["nightly_rate_usd"])
        return HotelBooking(
            option_id=opt["option_id"], property=opt["property"], city=city,
            nightly_rate_usd=opt["nightly_rate_usd"], nights=max(nights, 1),
            negotiated=opt["negotiated"],
            negotiated_contract=opt.get("contract_id"),
            modeled=opt.get("modeled", False),
        )

    def _plan(self, intent: TripIntent, constraints: dict, iteration: int) -> Itinerary:
        out_route = f"{intent.origin_airport}-{intent.destination_airport}"
        in_route = f"{intent.destination_airport}-{intent.origin_airport}"
        nights = (intent.return_date - intent.depart_date).days
        region = per_diem_region(intent.destination_country)
        return Itinerary(
            revision=iteration,
            outbound=self._pick_flight(out_route, intent.cabin_preference,
                                       constraints["forced_economy_segments"], iteration),
            inbound=self._pick_flight(in_route, intent.cabin_preference,
                                      constraints["forced_economy_segments"], iteration),
            hotel=self._pick_hotel(intent.destination_city, nights,
                                   constraints["compliant_hotels_only"], iteration),
            per_diem_region=region,
            per_diem_daily_usd=PER_DIEM_BY_REGION[region],
        )

    def _replan_constraints(self, constraints: dict, conflicts: list[Conflict]) -> dict:
        """Fold blocking conflicts' fix hints into the constraint set."""
        updated = {
            "forced_economy_segments": set(constraints["forced_economy_segments"]),
            "compliant_hotels_only": constraints["compliant_hotels_only"],
        }
        for c in conflicts:
            if c.severity != "blocking":
                continue
            action = c.fix_hint.get("action")
            if action == "downgrade_segment":
                updated["forced_economy_segments"].add(c.fix_hint["segment"])
            elif action == "switch_to_compliant_hotel":
                updated["compliant_hotels_only"] = True
        return updated

    # ---- the loop -------------------------------------------------------

    def run(self, intent: TripIntent) -> LoopResult:
        trace = self.trace
        constraints: dict = {"forced_economy_segments": set(),
                             "compliant_hotels_only": False}
        cited_clause_ids: set[str] = {"T&E-2.3", "T&E-4.1", "T&E-6.1"}

        itinerary = self._plan(intent, constraints, iteration=0)
        trace.log(0, "state", "DRAFTING", revision=0)

        for iteration in range(MAX_REPLANS + 1):
            # Retrieve — every source re-runs against the current itinerary.
            query = (f"cabin class hotel rate advance booking advisory visa "
                     f"{intent.destination_city} business economy per diem")
            clauses = self.policy.search(query, top_k=8)
            trace.log(iteration, "retrieve", "policy_lookup",
                      clauses=[c.clause_id for c in clauses])

            visa = self.visa_advisory.visa_requirements(
                intent.traveler_nationality, intent.destination_country)
            trace.log(iteration, "retrieve", "visa_requirements_lookup",
                      requirement=visa.requirement,
                      processing_days=visa.processing_days)

            advisory = self.visa_advisory.travel_advisory(intent.destination_country)
            trace.log(iteration, "retrieve", "travel_advisory_lookup",
                      level=advisory.level, level_name=advisory.level_name)

            local_ccy = self.fx.currency_for_country(intent.destination_country)
            fx_rate = self.fx.rate(local_ccy)
            trace.log(iteration, "tool_call", "fx_rate",
                      pair=f"USD-{local_ccy}", rate=fx_rate,
                      live=self.fx.is_live)

            negotiated_hotels = self.rates.hotel_contracts_for_city(
                intent.destination_city)
            trace.log(iteration, "retrieve", "negotiated_hotels_lookup",
                      city=intent.destination_city, count=len(negotiated_hotels))

            # Check (tier 1: deterministic rules).
            conflicts = check_conflicts(intent, itinerary, visa, advisory,
                                        negotiated_hotels)
            for c in conflicts:
                trace.log(iteration, "conflict", c.code,
                          clause=c.clause_id, severity=c.severity)
                cited_clause_ids.add(c.clause_id)

            blocking = [c for c in conflicts if c.severity == "blocking"]
            if not blocking:
                open_conflicts = [c for c in conflicts if c.severity == "needs_approval"]

                # Check (tier 2: LLM judgment, advisory-only, clause-grounded).
                if self.use_llm_review:
                    findings, dropped = llm_review(
                        intent, itinerary, clauses, visa, advisory)
                    if findings or dropped:
                        trace.log(iteration, "llm", "conflict_review",
                                  findings=len(findings),
                                  dropped_ungrounded=dropped)
                    for f in findings:
                        cited_clause_ids.add(f.clause_id)
                    open_conflicts.extend(findings)

                state = "NEEDS_HUMAN_REVIEW" if any(
                    c.severity == "needs_approval" for c in open_conflicts
                ) else "APPROVED"
                trace.log(iteration, "state", state, revision=itinerary.revision)
                return LoopResult(
                    state=state, iterations=iteration + 1, itinerary=itinerary,
                    open_conflicts=open_conflicts, visa=visa, advisory=advisory,
                    cited_clauses=[self.policy.get(cid)
                                   for cid in sorted(cited_clause_ids)],
                )

            if iteration == MAX_REPLANS:
                trace.log(iteration, "state", "NEEDS_HUMAN_REVIEW",
                          reason="max_replans_exhausted")
                break

            # Replan — but only if the conflicts' fix hints actually move the
            # constraint set. A blocking conflict re-planning can't fix (e.g.
            # visa processing time) goes straight to human review instead of
            # burning iterations re-detecting itself.
            new_constraints = self._replan_constraints(constraints, blocking)
            if new_constraints == constraints:
                trace.log(iteration, "state", "NEEDS_HUMAN_REVIEW",
                          reason="unresolvable_blocking_conflicts",
                          conflicts=[c.code for c in blocking])
                break
            constraints = new_constraints
            trace.log(iteration, "replan", "constraints_updated",
                      forced_economy=sorted(constraints["forced_economy_segments"]),
                      compliant_hotels_only=constraints["compliant_hotels_only"])
            itinerary = self._plan(intent, constraints, iteration + 1)

        return LoopResult(
            state="NEEDS_HUMAN_REVIEW", iterations=iteration + 1, itinerary=itinerary,
            open_conflicts=conflicts, visa=visa, advisory=advisory,
            cited_clauses=[self.policy.get(cid) for cid in sorted(cited_clause_ids)],
        )


def run_loop(
    intent: TripIntent,
    policy: PolicyStore,
    rates: RatesStore,
    visa_advisory: VisaAdvisoryStore,
    flights: FlightMarket,
    hotels: HotelMarket,
    fx: FxService,
    trace: Trace,
    use_llm_review: bool = True,
) -> LoopResult:
    return Orchestrator(policy, rates, visa_advisory, flights, hotels, fx,
                        trace, use_llm_review).run(intent)
