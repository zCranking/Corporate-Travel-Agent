# SKILLS.md — What this project demonstrates

A map from engineering skill to the code that shows it, for anyone reviewing
this repo (recruiters, collaborators, future me).

## Agentic AI system design

- **Conflict-driven re-planning loop** — an explicit, testable state machine
  (plan → retrieve → check → replan) instead of an opaque prompt loop:
  [`backend/app/orchestrator/loop.py`](backend/app/orchestrator/loop.py).
  Retrieval re-runs each iteration against the *current* itinerary, and the
  loop escalates to human review the moment a blocking conflict stops being
  fixable — no wasted iterations.
- **Two-tier conflict engine** — deterministic rules for everything a rule
  can express ([`conflict_engine/rules.py`](backend/app/conflict_engine/rules.py)),
  LLM judgment only for what rules can't, constrained to advisory severity
  and to clause IDs that were actually retrieved
  ([`conflict_engine/llm_review.py`](backend/app/conflict_engine/llm_review.py)).
- **Hallucination containment as an architecture property** — the approval
  memo is assembled from structured loop output; the LLM writes only the
  executive summary, from the finished memo
  ([`memo/generator.py`](backend/app/memo/generator.py)).
- **Graceful LLM degradation** — every Claude touch point (intent parsing,
  review tier, summary) has a deterministic local fallback, so the full
  system demos with zero API cost ([`app/llm.py`](backend/app/llm.py),
  [`app/intent_parser.py`](backend/app/intent_parser.py)).

## LLM API engineering (Anthropic)

- Tool-forced structured extraction (`tool_choice`) for intent parsing and
  the review tier — no JSON-in-prose parsing.
- Model output treated as *proposal*, validated against ground truth: a
  Claude-parsed destination must resolve in the real airport directory
  before it's accepted ([`intent_parser.py`](backend/app/intent_parser.py)).
- All model calls concentrated in three files for one-grep auditability.

## Data engineering & web scraping

- **Five-stage pipeline** (fetch → normalize → validate → store) with each
  stage independently testable and raw responses cached as fixtures:
  [`backend/scripts/scrape_visa_advisory/`](backend/scripts/scrape_visa_advisory/).
- **Controlled-vocabulary normalization** — inconsistent source wording
  ("eVisitor", "Electronic Travel Authority", "Visa Waiver Program") maps to
  a closed enum; anything unmapped is reported, never guessed
  ([`normalize.py`](backend/scripts/scrape_visa_advisory/normalize.py)).
- **Validation that catches real bugs** — the duplicate/ISO checks caught
  pycountry fuzzy-matching "Niger" → Nigeria (NG) during development; the fix
  (pinned alias table) and a regression test are both in the repo
  ([`common.py`](backend/scripts/scrape_visa_advisory/common.py),
  [`tests/test_scraper_pipeline.py`](backend/tests/test_scraper_pipeline.py)).
- **Idempotent keyed upserts** so re-running the pipeline updates instead of
  duplicating ([`store.py`](backend/scripts/scrape_visa_advisory/store.py)).
- **Source-failure adaptation** — the originally planned advisory API was
  serving a broken TLS certificate; the pipeline was pointed at the official
  US State Dept feed instead, documented in the module docstring.

## Domain modeling & geospatial computation

- Great-circle (haversine) distance over real airport coordinates, duration
  and hub-connection modeling with detour-ratio filtering:
  [`app/tools/flights.py`](backend/app/tools/flights.py).
- Honest data provenance: real geography, *modeled* prices — labeled in the
  API response, the UI, and the memo, with the Phase-3 swap boundary
  (Duffel/Amadeus) kept behind the existing `fare_search` signature.

## Backend & API design

- FastAPI service with typed request/response models, meaningful HTTP errors
  (422 with human-readable detail for unparseable requests/unserved routes),
  and a health endpoint reporting mode/data status:
  [`backend/server.py`](backend/server.py).
- Resilient external-service client: primary FX API → fallback API → disk
  cache → stale cache, with liveness surfaced to the user
  ([`app/tools/fx.py`](backend/app/tools/fx.py)).

## Testing

- 68 tests across five files — unit (each conflict rule, date patterns,
  vocabulary mapping), integration (full loop against real data files),
  and pipeline regression (normalize+validate over cached real fixtures) —
  all runnable offline with no API key:
  [`backend/tests/`](backend/tests/).

## Frontend (intentionally minimal)

- A zero-dependency single-file UI that makes the agent's *reasoning*
  visible — iteration-grouped trace with conflict/replan/LLM color coding:
  [`frontend/index.html`](frontend/index.html). The point is the loop, not
  the framework.

## Documentation & process

- Design-first: [`PLAN.md`](PLAN.md) (written before any code) → phased
  build → honest deviation notes where reality disagreed.
- Teaching artifact: [`SCRAPING_GUIDE.md`](backend/scripts/scrape_visa_advisory/SCRAPING_GUIDE.md)
  — the pipeline's concepts written as a learn-by-building guide.
- Self-review: [`FEEDBACK.md`](FEEDBACK.md) — limitations and tradeoffs,
  stated plainly.
