# CLAUDE.md

Guidance for Claude Code (claude.ai/code) when working in this repository.

## What this is

An agentic corporate-travel compliance system: natural-language trip request
→ plan → retrieve (policy/rates/visa/advisory/FX) → deterministic conflict
check → **re-plan until compliant** → clause-cited approval memo +
duty-of-care brief. The conflict-driven re-planning loop in
`backend/app/orchestrator/loop.py` is the heart of the project; everything
else serves it. `PLAN.md` is the original design doc; `README.md` is current
reality.

## Commands

```powershell
cd backend
pip install -r requirements.txt
python -m pytest tests/ -q                        # 68 tests, no network/key needed
python run_demo.py                                # CLI demo
python -m uvicorn server:app --port 8000          # web app at localhost:8000
python scripts/fetch_airports.py                  # refresh airport dataset
cd scripts/scrape_visa_advisory; python run.py    # refresh advisories + visa rules
```

There is no build step. Python 3.11+ (developed on 3.13). The web frontend is
a single dependency-free `frontend/index.html` served by FastAPI.

## Architecture invariants — do not break these

1. **Every policy claim must cite a clause ID.** Deterministic rules
   (`conflict_engine/rules.py`) each carry a `clause_id`; the LLM review tier
   (`conflict_engine/llm_review.py`) drops any finding whose clause_id is not
   in the retrieved set; the memo (`memo/generator.py`) is *assembled* from
   structured loop output — the LLM only writes the executive summary, from
   the finished memo. Never add a code path where free-form LLM text becomes
   a policy claim, price, or entry requirement.
2. **The system must run fully without ANTHROPIC_API_KEY.** Every LLM touch
   point (intent parsing, tier-2 review, memo summary) has a deterministic
   local fallback. If you add an LLM feature, add its fallback in the same
   change and keep both paths tested.
3. **Planner and checker share constants.** Thresholds live in
   `app/policy_constants.py` and (as text) in `seed_data/policy.md` — change
   both together or the memo will cite a clause that says something else.
4. **Tool interfaces are the swap boundary.** `fare_search(route, cabin)`,
   `hotel_search(city, policy_compliant_only)`, `visa_requirements(...)`,
   `travel_advisory(...)`, `rate(currency)` — Phase-3 real integrations
   (Duffel/Amadeus, etc.) replace implementations behind these signatures.
   Don't leak provider-specific shapes through them.
5. **No auto-booking.** Output is always a memo for human sign-off.
6. **Unknown data stays unknown.** Missing visa rules → `requirement:
   "unknown"` + a needs-approval conflict; missing advisories → level 0
   "Unknown — confirm manually". Never default to a permissive value.

## Scraping pipeline rules

`backend/scripts/scrape_visa_advisory/` is fetch → normalize → validate →
store, each stage a separate module, raw responses cached in `fixtures/`.

- Visa wordings map through the controlled vocabulary in
  `normalize.py::_REQUIREMENT_PATTERNS`. An unmapped wording becomes
  `"unknown"` and is *reported* — never add a fuzzy guess.
- Country names resolve via `common.py::country_to_iso`; pycountry fuzzy
  matching is wrong sometimes (it mapped "Niger" → NG), so pinned aliases in
  `COUNTRY_ALIASES` take precedence. When validation reports an unresolved or
  colliding name, add an alias — don't loosen validation.
- `store.py` upserts by key (country / nationality+destination) into
  `seed_data/*.json`, which `app/tools/visa_advisory.py` reads. Schema
  changes must update both sides plus `tests/test_scraper_pipeline.py`.

## Model usage

Claude model: `claude-sonnet-5` (override: `TRAVEL_AGENT_MODEL`), chosen in
PLAN.md §2. All calls are in `app/llm.py`, `app/intent_parser.py`, and
`app/conflict_engine/llm_review.py` — keep it that way so cost/model audits
stay one-grep simple. Tool-forced extraction (`tool_choice`) for anything
structured; plain text only for the memo summary.

## Testing conventions

- `tests/` needs no network and no API key; LLM paths are exercised with
  `use_llm_review=False` and the local parser. Don't add tests that call the
  Anthropic API.
- Scraper tests run against `fixtures/` (cached real responses) and skip if
  fixtures are absent.
- After behavior changes run the regression snapshot:
  `python -m pytest tests/ -q && python run_demo.py | Select-String "State:"`
  → expect `68 passed` (update the count when adding tests) and
  `State: APPROVED after 2 iteration(s)`.

## Gotchas

- Windows console: scripts set `sys.stdout.reconfigure(encoding="utf-8")`
  before printing — keep it for anything that prints city names.
- `seed_data/visa_rules.json` and `advisories.json` are **generated** by the
  pipeline — don't hand-edit rows; fix the pipeline and re-run.
- `data/airports.json` and `data/fx_cache.json` are generated artifacts too.
- The fare/hotel price model is deterministic on purpose (tests and demos
  depend on it) — don't introduce randomness.
