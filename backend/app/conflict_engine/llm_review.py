"""Tier 2 of the conflict engine: LLM judgment for what rules can't express.

Runs once on the final (rules-clean) itinerary when an API key is present.
Claude reviews the itinerary against the retrieved clauses and the live
advisory, and may raise *advisory-severity* findings — never blocking ones.

Grounding contract (PLAN.md §5): every finding must cite a clause ID that was
actually retrieved. Findings citing anything else are dropped, counted, and
logged — an ungrounded policy claim never reaches the memo.
"""

from __future__ import annotations

import json

from ..llm import MODEL, client
from ..models import AdvisoryStatus, Conflict, Itinerary, PolicyClause, TripIntent, VisaStatus

_REVIEW_TOOL = {
    "name": "report_findings",
    "description": "Report policy-judgment findings on the itinerary. "
                   "Empty list when nothing is worth flagging.",
    "input_schema": {
        "type": "object",
        "properties": {
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "clause_id": {"type": "string",
                                      "description": "Exact clause ID from the provided clauses"},
                        "message": {"type": "string",
                                    "description": "One-sentence finding for the approver"},
                    },
                    "required": ["clause_id", "message"],
                },
            }
        },
        "required": ["findings"],
    },
}


def llm_review(
    intent: TripIntent,
    itinerary: Itinerary,
    clauses: list[PolicyClause],
    visa: VisaStatus,
    advisory: AdvisoryStatus,
) -> tuple[list[Conflict], int]:
    """Returns (grounded findings, dropped-ungrounded count).
    No-op ([], 0) when no API key is configured."""
    c = client()
    if c is None:
        return [], 0

    allowed_ids = {cl.clause_id for cl in clauses}
    context = {
        "trip": intent.model_dump(mode="json"),
        "itinerary": itinerary.model_dump(mode="json"),
        "visa": visa.model_dump(),
        "advisory": advisory.model_dump(),
        "policy_clauses": [cl.model_dump() for cl in clauses],
    }
    response = c.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=(
            "You are the judgment tier of a corporate T&E compliance engine. "
            "Deterministic rules already passed this itinerary; you review for "
            "concerns a rule can't express (e.g. an advisory's regional "
            "cautions interacting with the trip's purpose or timing, layover "
            "practicality for the traveler's documents, spirit-of-policy "
            "issues). Only report findings you can tie to one of the provided "
            "clause IDs, quoting the clause_id exactly. Do not restate "
            "conclusions the rules already enforce. Report nothing when "
            "nothing is genuinely worth an approver's attention. Always call "
            "the tool."
        ),
        tools=[_REVIEW_TOOL],
        tool_choice={"type": "tool", "name": "report_findings"},
        messages=[{"role": "user", "content": json.dumps(context, default=str)}],
    )
    raw = next(b for b in response.content if b.type == "tool_use").input
    findings, dropped = [], 0
    for item in raw.get("findings", []):
        if item.get("clause_id") not in allowed_ids:
            dropped += 1
            continue
        findings.append(Conflict(
            code="LLM_REVIEW",
            clause_id=item["clause_id"],
            severity="advisory",
            message=str(item.get("message", ""))[:400],
        ))
    return findings, dropped
