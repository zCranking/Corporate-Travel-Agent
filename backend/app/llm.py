"""Claude client helpers.

Model: claude-sonnet-5 per PLAN.md §2 (override with TRAVEL_AGENT_MODEL).
Everything here degrades gracefully when ANTHROPIC_API_KEY is unset so the
whole system runs locally.
"""

from __future__ import annotations

import os

MODEL = os.environ.get("TRAVEL_AGENT_MODEL", "claude-sonnet-5")


def have_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def client():
    """Anthropic client, or None when no credentials are available."""
    if not have_key():
        return None
    import anthropic
    return anthropic.Anthropic()


def polish_summary(memo_markdown: str) -> tuple[str, str]:
    """3-4 sentence executive summary of the assembled memo.
    Returns (summary, source) where source is 'claude' or 'local'."""
    c = client()
    if c is None:
        return (
            "Itinerary assembled and checked against the T&E policy; every "
            "material choice is grounded in the clause citations below.",
            "local",
        )
    response = c.messages.create(
        model=MODEL,
        max_tokens=512,
        system=(
            "You summarize corporate travel approval memos for the approving "
            "manager. 3-4 sentences, plain prose. Mention only facts present "
            "in the memo; cite clause IDs exactly as written. Never invent "
            "policy."
        ),
        messages=[{"role": "user", "content": memo_markdown}],
    )
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    return text, "claude"
