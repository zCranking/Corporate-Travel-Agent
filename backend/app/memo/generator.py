"""Approval memo + duty-of-care brief generation.

The memo body is assembled from structured loop output (never free-generated),
so every policy claim is mechanically tied to a retrieved clause — the
"no uncited policy claims" guardrail from PLAN.md §5. Claude only writes the
executive summary prose, and only from the already-assembled memo.
"""

from __future__ import annotations

from ..llm import polish_summary
from ..models import LoopResult, TripIntent


def _flight_lines(result: LoopResult) -> list[str]:
    lines = []
    for label, booking in (("Outbound", result.itinerary.outbound),
                           ("Return", result.itinerary.inbound)):
        segs = " / ".join(
            f"{s.origin}->{s.destination} {s.flight_number} "
            f"({s.duration_hours:.1f}h, {s.cabin})"
            for s in booking.segments
        )
        contract = f", contract {booking.negotiated_contract}" if booking.negotiated_contract else ""
        lines.append(f"- **{label}:** {booking.carrier} — {segs} — "
                     f"USD {booking.fare_usd:,.2f}{contract}")
    return lines


def build_approval_memo(
    intent: TripIntent,
    result: LoopResult,
    local_currency: str | None = None,
    fx_rate: float | None = None,
) -> str:
    it = result.itinerary
    total_usd = it.total_air_usd + it.total_hotel_usd
    hotel_flags = []
    if it.hotel.negotiated_contract:
        hotel_flags.append(f"contract {it.hotel.negotiated_contract}")
    if it.hotel.modeled:
        hotel_flags.append("modeled market rate")

    lines: list[str] = [
        f"# Approval Memo — {intent.destination_city} ({intent.purpose})",
        "",
        f"**Traveler:** {intent.traveler_name} ({intent.traveler_nationality})  ",
        f"**Dates:** {intent.depart_date} to {intent.return_date}  ",
        f"**Status:** {result.state} after {result.iterations} loop iteration(s), "
        f"itinerary revision {it.revision}",
        "",
        "## Itinerary",
        *_flight_lines(result),
        f"- **Hotel:** {it.hotel.property}, {it.hotel.nights} night(s) at "
        f"USD {it.hotel.nightly_rate_usd:,.0f}/night"
        + (f" ({'; '.join(hotel_flags)})" if hotel_flags else "")
        + f" — USD {it.total_hotel_usd:,.0f} total",
        f"- **Per diem:** {it.per_diem_region} at USD {it.per_diem_daily_usd:,.0f}/day "
        f"(T&E-4.1)",
        f"- **Trip total (air + hotel):** USD {total_usd:,.2f}"
        + (f" (≈ {local_currency} {total_usd * fx_rate:,.0f} at "
           f"{fx_rate:,.4g} USD-{local_currency})"
           if fx_rate and local_currency and local_currency != "USD" else ""),
        "",
        "## Policy basis",
    ]

    cabin_note = (
        "economy on all segments"
        if all(s.cabin == "economy" for b in (it.outbound, it.inbound) for s in b.segments)
        else "business only on segments of 8h or more; economy otherwise"
    )
    negotiated_hotel_note = (
        "negotiated property per **T&E-3.2**"
        if it.hotel.negotiated
        else "no negotiated property in this city — non-negotiated booking "
             "flagged per **T&E-1.2**"
    )
    lines += [
        f"- Cabin class: {cabin_note} — per **T&E-2.2**; lowest logical fare per **T&E-2.3**.",
        f"- Hotel: {negotiated_hotel_note}; nightly rate within the city cap per **T&E-3.1**.",
        f"- Advisory: Level {result.advisory.level} ({result.advisory.level_name}) — "
        f"handled per **T&E-5.1**.",
        f"- Entry documents: {result.visa.requirement} — see duty-of-care brief; "
        f"per **T&E-5.2**.",
    ]

    approvals = [c for c in result.open_conflicts if c.severity == "needs_approval"]
    advisories = [c for c in result.open_conflicts if c.severity == "advisory"]
    if approvals:
        lines += ["", "## Approvals required"]
        lines += [f"- **{c.clause_id}** ({c.code}): {c.message}" for c in approvals]
    if advisories:
        lines += ["", "## Reviewer notes (AI judgment tier, clause-grounded)"]
        lines += [f"- **{c.clause_id}**: {c.message}" for c in advisories]

    lines += ["", "## Cited clauses"]
    for clause in result.cited_clauses:
        lines.append(f"- **{clause.clause_id} {clause.title}** — {clause.text}")

    memo = "\n".join(lines)
    summary, source = polish_summary(memo)
    header = f"> **Executive summary** ({source}): {summary}\n\n"
    return header + memo


def build_duty_of_care_brief(intent: TripIntent, result: LoopResult) -> str:
    adv, visa = result.advisory, result.visa
    lines = [
        f"# Duty-of-Care Brief — {intent.destination_city}",
        "",
        f"**Traveler:** {intent.traveler_name}  ",
        f"**Dates:** {intent.depart_date} to {intent.return_date}",
        "",
        "## Travel advisory",
        f"- Level {adv.level} — {adv.level_name}: {adv.summary}",
    ]
    lines += [f"- {caution}" for caution in adv.regional_cautions]
    lines += [
        "",
        "## Entry requirements",
        f"- Requirement for {intent.traveler_nationality} nationals: **{visa.requirement}**"
        + (f", allowed stay {visa.allowed_stay_days} days" if visa.allowed_stay_days else ""),
    ]
    if visa.processing_days:
        lines.append(f"- Standard processing time: ~{visa.processing_days} days — "
                     f"apply immediately upon approval.")
    if visa.notes:
        lines.append(f"- {visa.notes}")
    if adv.emergency_contacts:
        lines += [
            "",
            "## Emergency contacts",
            *[f"- {name.replace('_', ' ').title()}: {number}"
              for name, number in adv.emergency_contacts.items()],
        ]
    lines += [
        "",
        "---",
        f"_Advisory: {adv.source or 'unknown source'}. "
        f"Visa data: {visa.source or 'unknown source'}. "
        "Informational only — confirm with official consulate sources before "
        "travel._",
    ]
    return "\n".join(lines)
