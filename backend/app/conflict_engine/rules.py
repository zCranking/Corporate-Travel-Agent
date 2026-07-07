"""Tier 1 of the conflict engine: deterministic policy rules.

Everything expressible as a rule is checked here, grounded in a specific
clause ID, with no LLM involved (PLAN.md §3). Thresholds live in
app.policy_constants so planning and checking can never drift apart.
"""

from __future__ import annotations

from ..models import AdvisoryStatus, Conflict, Itinerary, TripIntent, VisaStatus
from ..policy_constants import (
    ADVANCE_BOOKING_DAYS,
    ADVISORY_APPROVAL_LEVEL,
    BUSINESS_CLASS_MIN_HOURS,
    hotel_rate_cap,
)


def check_conflicts(
    intent: TripIntent,
    itinerary: Itinerary,
    visa: VisaStatus,
    advisory: AdvisoryStatus,
    negotiated_hotels: list[dict],
) -> list[Conflict]:
    conflicts: list[Conflict] = []

    # T&E-2.2 — business class only on 8h+ segments
    for booking in (itinerary.outbound, itinerary.inbound):
        for seg in booking.segments:
            if seg.cabin == "business" and seg.duration_hours < BUSINESS_CLASS_MIN_HOURS:
                conflicts.append(Conflict(
                    code="CABIN_CLASS_SEGMENT",
                    clause_id="T&E-2.2",
                    severity="blocking",
                    message=(
                        f"Segment {seg.origin}->{seg.destination} "
                        f"({seg.duration_hours:.1f}h) is booked in business but is "
                        f"under the {BUSINESS_CLASS_MIN_HOURS:.0f}h threshold."
                    ),
                    fix_hint={
                        "action": "downgrade_segment",
                        "segment": f"{seg.origin}-{seg.destination}",
                    },
                ))

    # T&E-3.2 — negotiated hotel must be used when one exists
    if negotiated_hotels and not itinerary.hotel.negotiated:
        conflicts.append(Conflict(
            code="HOTEL_NOT_NEGOTIATED",
            clause_id="T&E-3.2",
            severity="blocking",
            message=(
                f"{itinerary.hotel.property} is not a negotiated property, but "
                f"{len(negotiated_hotels)} negotiated option(s) exist in "
                f"{itinerary.hotel.city}."
            ),
            fix_hint={"action": "switch_to_compliant_hotel"},
        ))

    # T&E-3.1 — nightly rate cap
    cap = hotel_rate_cap(itinerary.hotel.city)
    if itinerary.hotel.nightly_rate_usd > cap:
        conflicts.append(Conflict(
            code="HOTEL_RATE_CAP",
            clause_id="T&E-3.1",
            severity="blocking",
            message=(
                f"{itinerary.hotel.property} at USD {itinerary.hotel.nightly_rate_usd:.0f}/night "
                f"exceeds the {itinerary.hotel.city} cap of USD {cap}."
            ),
            fix_hint={"action": "switch_to_compliant_hotel"},
        ))

    # T&E-1.1 — advance booking window
    days_out = (intent.depart_date - intent.booking_date).days
    if days_out < ADVANCE_BOOKING_DAYS:
        conflicts.append(Conflict(
            code="ADVANCE_BOOKING",
            clause_id="T&E-1.1",
            severity="needs_approval",
            message=(
                f"Departure is {days_out} days out; bookings inside "
                f"{ADVANCE_BOOKING_DAYS} days require VP approval."
            ),
        ))

    # T&E-5.2 — visa processing time must fit before departure
    if visa.requirement in ("evisa", "visa_required", "eta") and visa.processing_days:
        if visa.processing_days > days_out:
            conflicts.append(Conflict(
                code="VISA_PROCESSING_TIME",
                clause_id="T&E-5.2",
                severity="blocking",
                message=(
                    f"Required {visa.requirement} takes ~{visa.processing_days} days "
                    f"to process but departure is {days_out} days out."
                ),
                fix_hint={"action": "shift_departure"},
            ))
    if visa.requirement == "unknown":
        conflicts.append(Conflict(
            code="VISA_UNKNOWN",
            clause_id="T&E-5.2",
            severity="needs_approval",
            message="No visa rule on file for this nationality/destination pair — "
                    "confirm entry requirements with the consulate before booking.",
        ))
    if visa.requirement == "admission_refused":
        conflicts.append(Conflict(
            code="ADMISSION_REFUSED",
            clause_id="T&E-5.2",
            severity="blocking",
            message="Entry is currently refused (or visa issuance suspended) for "
                    "this nationality/destination pair.",
        ))

    # T&E-5.1 — advisory level gate
    if advisory.level >= ADVISORY_APPROVAL_LEVEL:
        conflicts.append(Conflict(
            code="ADVISORY_LEVEL",
            clause_id="T&E-5.1",
            severity="needs_approval",
            message=(
                f"Destination is under a Level {advisory.level} "
                f"({advisory.level_name}) advisory; regional security officer "
                f"approval is required before booking."
            ),
        ))

    return conflicts
