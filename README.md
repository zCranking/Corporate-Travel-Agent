# Corporate Travel Agent

An agentic corporate-travel compliance system. An employee states intent in
plain language — *"I need to be in São Paulo for the client QBR, Mar 3-5"* —
and the agent plans an itinerary, retrieves the relevant T&E policy clauses,
negotiated contracts, visa rules, and travel advisories, checks the plan for
policy conflicts, and **re-plans (re-retrieving as it goes) until the
itinerary is compliant**. It then emits an approval memo that cites the exact
policy clause behind every choice, and a duty-of-care brief for the traveler.

The interesting part is the **conflict-driven re-planning loop**: retrieval
isn't a single RAG call up front — it's interleaved with planning and
re-triggered every time a conflict forces the itinerary to change. The whole
loop is visible in the UI as an iteration-by-iteration trace.

```
 "I need to be in São Paulo, Mar 3-5"
        │
        ▼
 ┌──────────────┐   retrieve    ┌─────────────────────────────────────┐
 │  PLAN draft  │──────────────▶│ policy clauses · negotiated rates   │
 │  itinerary   │               │ visa rules · advisories · FX        │
 └──────┬───────┘               └───────────────┬─────────────────────┘
        │                                       │
        │            ┌──────────────────────────▼───┐
        │            │  CHECK: deterministic rules   │  every rule cites a
        │            │  (+ LLM judgment tier w/ key) │  policy clause ID
        │            └──────────────┬───────────────┘
        │      conflicts found      │        no conflicts
        └──── REPLAN (tightened ◀───┴───▶ APPROVED / NEEDS_HUMAN_REVIEW
              constraints, then            + clause-cited approval memo
              re-retrieve everything)      + duty-of-care brief
```

## Demo (60 seconds)

```powershell
cd backend
pip install -r requirements.txt
python -m uvicorn server:app --port 8000
```

Open <http://localhost:8000> and hit **Plan trip**. Watch the trace panel:
iteration 0 drafts business-class-everywhere plus a premium hotel, finds four
blocking conflicts (cabin class on sub-8h legs, hotel over the city cap and
off-contract), re-plans, re-retrieves everything, and lands on a compliant
mixed-cabin itinerary at the negotiated hotel — `APPROVED` with every choice
cited to a clause.

Then try the other example prompts (Tokyo, London, Singapore, short-notice
Mexico City) — **any city with a scheduled-service airport works**, and the
short-notice one shows the escalation path (visa processing time can't be
re-planned away, so it goes to human review immediately).

## Two ways to run

| | **Local mode** (default) | **Claude mode** |
|---|---|---|
| Setup | nothing — just run it | `$env:ANTHROPIC_API_KEY = "sk-ant-..."` before starting |
| Intent parsing | deterministic parser (city names matched against the real airport directory, date patterns like "Mar 3-5") | Claude Sonnet 5 tool-forced extraction, grounded against the airport directory |
| Conflict engine | tier 1 only (deterministic rules) | tier 1 + tier 2: Claude reviews the final itinerary for judgment-call concerns, restricted to citing retrieved clause IDs |
| Memo | template executive summary | Claude-written executive summary (from the assembled memo only) |
| Everything else | identical | identical |

The mode badge in the UI header shows which is active (`/api/health` reports
it too). Same code path everywhere else — the LLM never gets to invent
policy, prices, or entry requirements in either mode.

## Real data

| Data | Source | How |
|---|---|---|
| Travel advisories (207 countries) | US State Dept Consular Affairs API | `scripts/scrape_visa_advisory/` pipeline |
| Visa requirements (580 rules: US, GB, IN nationalities × ~193 destinations) | Wikipedia visa-requirements pages (CC BY-SA), via the MediaWiki API | same pipeline, controlled-vocabulary normalization |
| Airports (3,274 with scheduled service) | OurAirports dataset (public domain) | `scripts/fetch_airports.py` |
| Flight routes, distances, durations | great-circle math over real airport coordinates | `app/tools/flights.py` |
| FX rates (160+ currencies) | open.er-api.com, frankfurter.dev fallback, disk cache | `app/tools/fx.py` |
| Fares & non-contract hotel rates | **deterministic pricing model** (distance-based / rate-cap-relative), clearly labeled | same files — no keyless fare API exists; Duffel/Amadeus is the Phase-3 swap-in |
| T&E policy & negotiated contracts | synthetic company corpus **by design** — these are private documents at a real firm | `seed_data/policy.md`, `seed_data/negotiated_rates.json` |

Refresh the scraped data any time:

```powershell
cd backend
python scripts/fetch_airports.py                        # airports
cd scripts/scrape_visa_advisory
python run.py                                           # advisories + US visa rules
python run.py --nationality GB                          # British citizens
python run.py --nationality IN                          # Indian citizens
```

The pipeline is fetch → normalize → validate → store, with fail-loud
handling of messy data: country names that don't resolve and visa wordings
outside the controlled vocabulary are *reported*, never guessed. (Validation
caught pycountry fuzzy-matching "Niger" to Nigeria's code — that class of
bug is why the stage exists.) See
[`SCRAPING_GUIDE.md`](backend/scripts/scrape_visa_advisory/SCRAPING_GUIDE.md)
for the teaching companion the pipeline was built from.

## Architecture

```
backend/
  app/
    orchestrator/loop.py     the plan→retrieve→check→replan state machine
    conflict_engine/
      rules.py               tier 1: deterministic rules, each keyed to a clause ID
      llm_review.py          tier 2: LLM judgment (advisory-only, clause-grounded)
    tools/
      airports.py            OurAirports directory: IATA + free-text city resolution
      flights.py             great-circle route/duration model + documented fare model
      hotels.py              negotiated contracts + rate-cap-relative market model
      fx.py                  live FX with fallback chain + disk cache
      policy_lookup.py       clause-level policy retrieval (keyword; pgvector-ready interface)
      rates_lookup.py        negotiated air/hotel contract store
      visa_advisory.py       reads the scraped visa/advisory data
    intent_parser.py         NL → TripIntent (local parser / Claude, same output)
    memo/generator.py        clause-cited memo + duty-of-care brief assembly
    policy_constants.py      thresholds shared by planner and checker (no drift)
    models.py, trace.py, llm.py
  scripts/
    fetch_airports.py        OurAirports → data/airports.json
    scrape_visa_advisory/    the visa/advisory pipeline (+ SCRAPING_GUIDE.md)
  seed_data/                 policy corpus + contracts (synthetic), scraped visa/advisory data
  tests/                     68 tests: tools, rules, loop, parser, scraper
  server.py                  FastAPI: serves the UI + /api/plan + /api/health
  run_demo.py                CLI demo (same loop, no server)
frontend/index.html          zero-dependency single-page UI
```

**Design decisions worth reading the code for:**

- **Explicit state machine, not a ReAct loop** (`orchestrator/loop.py`) — the
  plan/retrieve/check/replan cycle is plain Python, so it's testable,
  deterministic, and the trace is exact. Re-planning only continues while
  conflict fix-hints actually change the constraint set; an unfixable
  blocking conflict (visa processing time) escalates immediately instead of
  burning iterations.
- **Two-tier conflict engine** — anything expressible as a rule is a rule
  (fast, auditable, no hallucination risk). The LLM tier only handles what
  rules can't, can only *add advisory notes*, and any finding that cites a
  clause ID outside the retrieved set is dropped and counted. A compliance
  tool that invents policy is worse than useless.
- **The memo is assembled, not generated** — policy citations are
  mechanically tied to retrieved clauses; Claude only writes the executive
  summary, from the finished memo.
- **No auto-booking** — output is always a memo for human sign-off
  (PLAN.md §5).
- **Shared policy constants** — the planner and the checker read the same
  thresholds (`policy_constants.py`), so they cannot drift apart.

## Testing

```powershell
cd backend
python -m pytest tests/ -q        # 68 tests, no network needed
```

See [TESTING.md](TESTING.md) for the full manual test plan (both modes,
every scenario, expected outputs).

## More docs

- [PLAN.md](PLAN.md) — the original design document (tech stack, phases, scaling)
- [TESTING.md](TESTING.md) — how to test everything, in both modes
- [SKILLS.md](SKILLS.md) — the engineering skills this project demonstrates, mapped to files
- [FEEDBACK.md](FEEDBACK.md) — honest self-review: limitations, tradeoffs, roadmap
- [CLAUDE.md](CLAUDE.md) — working notes for AI coding agents in this repo

## Disclaimer

Visa and advisory data are informational, sourced from a community
encyclopedia and a government feed — always confirm with official consulate
sources before travel. Fares and non-contract hotel rates are modeled, not
quoted. This is a compliance-demo project, not a booking tool.
