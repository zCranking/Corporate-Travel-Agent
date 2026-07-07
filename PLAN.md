# Corporate Travel Agent — Build Plan

## 1. Concept (recap)

An employee states intent in natural language ("I need to be in São Paulo for the
client QBR, Mar 3-5"). The agent:

1. Plans a draft itinerary.
2. Retrieves the applicable T&E policy clauses (cabin class, per-diem, advance-booking
   rules).
3. Retrieves the firm's negotiated airline/hotel rates for that route.
4. Retrieves visa/entry requirements and travel advisories for the traveler's
   nationality/destination.
5. Calls fare-availability and FX tools.
6. Runs a **policy conflict check** against the draft itinerary (e.g. "business class
   only on 8h+ legs").
7. If a conflict or advisory forces a change, **re-plans** and re-retrieves — this loop
   repeats until the itinerary is conflict-free or requires human judgment.

Output: a compliant itinerary + an **approval memo** that cites the exact policy clause
behind every choice, plus a **duty-of-care brief** (visa status, advisories, emergency
contacts/insurance).

The demonstrable core of this project is the **conflict-driven re-planning loop** —
retrieval isn't a single RAG call up front, it's interleaved with planning and
re-triggered by tool results. Everything in this plan is built to make that loop
visible, debuggable, and demoable.

---

## 2. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Agent reasoning (core loop) | Claude Sonnet 5 via Anthropic API (Opus 4.8 as an upgrade path for harder conflict reasoning) | Native tool use, long context for policy docs, strong at citing sources — this is the part where a wrong answer is expensive, so keep it on the best model |
| Agent reasoning (cheap sub-tasks) | Self-hosted open-weight model (Qwen2.5 or Llama 3.3) via Vultr Serverless Inference | Cost reduction for high-volume, low-stakes calls (data cleaning, extraction, formatting) — see §11 |
| Model routing | LiteLLM (self-hosted proxy) | One OpenAI-compatible interface in front of both Claude and the Vultr-hosted model, so orchestrator code doesn't branch on provider — see §11 |
| Orchestration | Hand-rolled agent loop (Python), not a heavy framework | The re-plan loop is a state machine (`plan → retrieve → check → replan`), not a generic DAG. A framework like LangGraph adds indirection for a loop this specific; a ~200-line explicit loop is easier to debug and demo. Revisit only if the state machine grows past 2-3 loop types. |
| Backend | Python 3.12 + FastAPI | Async-friendly for concurrent tool calls (fare + FX + visa lookups in parallel), easy to add background jobs later |
| Structured data | Postgres | Policies, negotiated rates, traveler profiles, itineraries, audit log — all relational |
| Retrieval (RAG) | Postgres + `pgvector` extension | One database for structured + vector data during the build-out; avoids standing up a second service. Migrate to a managed vector DB (Qdrant Cloud / Pinecone) only if corpus size or multi-tenant scale demands it (see §5) |
| Embeddings | Voyage AI (`voyage-3`) | Anthropic's recommended embedding partner; good clause-level retrieval quality |
| External data (fares/FX) | Stubbed adapters first, real sandbox APIs later | See §4 — hackathon judging cares about the reasoning loop, not live airline inventory |
| External data (visa/advisories) | User-owned scraping pipeline (§10) feeding the same DB tables the stubs use | You're building this part yourself; the agent's tools just read whatever the scraper populates, so the orchestrator is unaffected by which pipeline feeds it |
| Frontend | Next.js (React) + Tailwind | Single chat-style intake form + itinerary/approval-memo viewer; nothing fancier is needed |
| Auth | Stubbed single-tenant login (hardcoded demo user/company) | Multi-tenant auth is a scaling concern (§5), not a build-out concern |
| Observability | Structured JSON logs of every retrieval + tool call + re-plan trigger, viewable in the UI as a "trace" panel; Langfuse (self-hosted, open source) for LLM-call cost/latency tracking | Makes the re-planning loop demonstrable, and lets you actually measure the Claude-vs-open-model cost split instead of guessing |
| Deployment (dev) | Docker Compose (Postgres + FastAPI + Next.js + LiteLLM proxy) | One-command local spin-up |

---

## 3. Architecture

```
                         ┌─────────────────────┐
  Employee intent  ───▶  │   Intake / Chat UI   │
                         └──────────┬───────────┘
                                    ▼
                         ┌─────────────────────┐
                         │   Agent Orchestrator │◀────────────┐
                         │  (plan/replan loop)  │              │
                         └──────────┬───────────┘              │
                                    │ tool calls                │ re-plan
                    ┌───────────────┼────────────────┐          │ triggered
                    ▼               ▼                ▼          │
           ┌────────────┐  ┌────────────────┐ ┌─────────────┐   │
           │ Policy RAG │  │ Negotiated Rate │ │ Visa/Advisory│  │
           │  retrieval │  │    lookup       │ │   lookup     │  │
           └────────────┘  └────────────────┘ └─────────────┘   │
                    │               │                │          │
                    ▼               ▼                ▼          │
           ┌────────────┐  ┌────────────────┐ ┌─────────────┐   │
           │ Fare search│  │   FX rate tool  │ │ Conflict     │──┘
           │    tool    │  │                 │ │ check engine │
           └────────────┘  └────────────────┘ └──────┬───────┘
                                                       │ no conflict
                                                       ▼
                                          ┌─────────────────────────┐
                                          │ Approval memo generator │
                                          │ + duty-of-care brief    │
                                          └─────────────────────────┘
```

### Agent loop (explicit state machine, not implicit ReAct)

```
state = DRAFTING
itinerary = initial_plan(intent)

loop:
  policy_clauses      = retrieve_policy(itinerary)
  negotiated_rates    = retrieve_rates(itinerary.route)
  visa_advisory       = retrieve_visa_advisory(traveler, itinerary)
  fares, fx           = call_market_tools(itinerary)   # parallel

  conflicts = check_conflicts(itinerary, policy_clauses, visa_advisory, fares)

  if conflicts is empty:
      state = APPROVED
      break
  elif re-plan attempts < MAX_REPLANS:
      itinerary = replan(itinerary, conflicts)   # e.g. swap cabin class, shift dates
      continue
  else:
      state = NEEDS_HUMAN_REVIEW
      break

emit approval_memo(itinerary, policy_clauses, trace)
emit duty_of_care_brief(visa_advisory, itinerary)
```

Every retrieval call is logged with: query, source clause IDs, and which loop
iteration triggered it. This log **is** the audit trail and also the thing you point
at in a demo to show "look, it re-retrieved after the conflict."

### Conflict check engine

Two-tier, not pure LLM judgment:
- **Deterministic rules** for anything expressible as a rule (cabin class vs. flight
  duration thresholds, per-diem caps, advance-booking windows). Fast, auditable,
  no hallucination risk.
- **LLM judgment** only for ambiguous cases the rules don't cover (e.g. "is this
  destination reasonably combinable with the client QBR dates given the advisory
  level"). Always cites the specific clause/advisory text it used.

This split matters for trust: a T&E compliance tool that hallucinates a policy
clause is worse than useless. Deterministic where possible, LLM where necessary,
and every LLM conflict claim must resolve to a retrieved clause ID.

---

## 4. Data & tool stubs (build order)

Since there's no live hackathon deadline, sequence real integrations behind stubs so
the reasoning loop is provable before any external API keys are needed.

**Synthetic seed data to write first:**
- `policy.md` → chunked into clauses with IDs, covering: cabin class rules, per-diem
  by region, advance-booking windows, approval thresholds.
- `negotiated_rates.json` → a handful of airline/hotel contracts per route.
- `visa_rules.json` + `advisories.json` → a handful of nationality × destination pairs,
  including at least one that forces a re-plan (e.g. a destination whose advisory
  level jumped after the draft itinerary was made).

**Tool stubs (all return realistic canned data, swappable later):**
- `policy_lookup(query, filters)` → real RAG over `policy.md` from day one (this is
  cheap to build for real and is the centerpiece of the demo).
- `negotiated_rates_lookup(route)` → stub reading `negotiated_rates.json`.
- `visa_requirements_lookup(nationality, destination, dates)` → stub.
- `travel_advisory_lookup(destination, dates)` → stub, but design the schema to match
  a real source (e.g. US State Dept STEP advisory levels) so swapping later is a
  data-source change, not a schema change.
- `fare_search(origin, destination, dates, cabin_class)` → stub now; real
  integration path is Duffel or Amadeus self-service API (both have sandbox/test
  modes suited to this).
- `fx_rate(pair, date)` → real integration is trivial (e.g. exchangerate.host), do
  this one for real early — it's a good low-risk warm-up tool call.

Real fare/visa/advisory API integration becomes Phase 3 (see §6) once the loop is
proven against stubs.

---

## 5. Safety & compliance guardrails

- **No auto-booking.** The agent's output is always an itinerary + memo for human
  (traveler and/or approver) sign-off. This is a T&E compliance and duty-of-care tool,
  not a purchasing agent — keep it that way even as capability grows.
- **Every policy claim must cite a clause ID.** If the conflict engine or memo
  generator states a policy reason, it must be traceable to a retrieved chunk. Reject
  ungrounded claims at the generation step (regenerate or flag for human review rather
  than emit an uncited justification).
- **PII handling.** Traveler nationality/passport data is sensitive — scope it to the
  minimum needed for visa/advisory lookups, don't log full passport numbers, and keep
  the audit trail (which is otherwise immutable/append-only for compliance) exempt from
  ever storing raw travel-document numbers.

---

## 6. Implementation phases

1. **Phase 0 — Scaffold.** Repo structure, Postgres schema (policies, clauses, rates,
   travelers, itineraries, audit log), Docker Compose, seed synthetic data (§4).
2. **Phase 1 — Loop works on stubs.** Full plan→retrieve→conflict→re-plan loop running
   end-to-end against stubbed tools, with the trace log visible (even just in
   terminal/JSON). This is the milestone that proves the core idea.
3. **Phase 2 — Real policy RAG.** Real chunking/embedding pipeline over `policy.md`
   (and later, real PDF policy docs), pgvector retrieval, citation-checked conflict
   engine.
4. **Phase 3 — Real external tools.** Swap FX (real early, low risk), then visa/
   advisory data — fed by your own scraping pipeline (§10) rather than a live API
   call at agent runtime — then fares (Duffel/Amadeus sandbox), all behind the same
   tool interfaces from Phase 1 so no orchestrator changes are needed if the
   interfaces were respected.
5. **Phase 4 — Approval memo & duty-of-care brief generation.** Structured document
   generation with inline citations; render in UI as well as exportable
   markdown/PDF.
6. **Phase 5 — Frontend polish.** Intake form, itinerary/memo viewer, trace panel
   showing the re-planning loop visually (this is the demo centerpiece).
7. **Phase 6 (stretch) — Multi-traveler/group trips, policy-authoring admin UI,
   multi-turn negotiation with the employee ("I'd rather fly a day later"), Slack/
   email intake instead of a web form.**

---

## 7. Scaling considerations (post build-out)

These are deliberately *not* Phase 0-6 work — they're the path from "working demo" to
"production system," to revisit once the core loop is solid:

- **Multi-tenancy.** Policies, rates, and negotiated agreements are per-company and
  versioned. Schema should key everything by `company_id` + `policy_version` even in
  the single-tenant build-out, so multi-tenancy later is a data-partitioning exercise,
  not a schema rewrite.
- **Vector DB migration.** pgvector is fine until either (a) corpus size per tenant
  gets large, or (b) many tenants' policy corpora need independent scaling/isolation.
  At that point, move to a managed vector store (Qdrant Cloud/Pinecone) — the
  retrieval tool's interface shouldn't change, only its backing store.
- **Async execution.** Itinerary planning with multiple re-plan iterations and
  parallel tool calls can take tens of seconds. Move from synchronous request/response
  to a job queue (e.g. FastAPI background tasks → Celery/RQ if load grows) with the
  frontend polling or subscribing for status, so the UI doesn't block on a long agent
  run.
- **Caching.** Fare and FX lookups are volatile but cacheable for short TTLs (minutes,
  not hours); negotiated rates and policy clauses are cacheable much longer (they only
  change on contract renewal or policy update). Cache at the tool layer, keyed by
  route/date/policy-version.
- **Cost control.** Route simple formatting/extraction sub-tasks to the self-hosted
  open-weight model on Vultr (§11) instead of the Claude API, and reserve Sonnet/Opus
  for the conflict-reasoning and re-planning steps where judgment quality matters.
- **Observability at scale.** Move from JSON log lines to OpenTelemetry traces once
  there's more than one concurrent user, with re-plan count and conflict-type
  distribution as key metrics (they tell you which policy clauses cause the most
  friction — useful product signal, not just engineering telemetry).
- **Rate limiting / backoff** on external fare, FX, and advisory APIs once real
  integrations are live, with graceful degradation (fall back to last-cached value
  rather than failing the whole itinerary).

---

## 10. Data scraping plan (visa & advisory data — user-owned workstream)

Two of the four retrieval sources are inherently synthetic/proprietary and don't
involve scraping at all: **T&E policy clauses** and **negotiated rates** are
company-internal documents, so `policy.md` and `negotiated_rates.json` stay
hand-authored/synthetic through every phase. The two sources that reflect the real
world — **visa requirements** and **travel advisories** — are worth sourcing for
real, and that's the piece you're building yourself.

### Source selection

| Data | Recommended source | Why |
|---|---|---|
| Travel advisories | [travel-advisory.info](https://www.travel-advisory.info) API | Free, no key, JSON, aggregates official government advisory levels for ~250 countries — this is an API call, not a scrape, so it's the easiest and most reliable of the two. Cross-check against travel.state.gov for the US-outbound case if you want a second source. |
| Visa requirements | Wikipedia "Visa policy of `<country>`" pages | CC BY-SA licensed (safe to reuse with attribution), structured tables, comprehensive nationality × destination coverage. |

**Do not scrape IATA Timatic** (the real airline/industry system for visa
requirements) — it's a licensed, paid data feed, and scraping it would violate its
terms of service. Wikipedia is the right substitute for a personal/demo project;
just be explicit in the product that visa data is informational and travelers should
confirm with official consulate sources before booking (this is a duty-of-care
liability point, not just a legal nicety, since bad visa info could strand a
traveler).

### Tooling

Since you're building this part yourself and want the best current option:

- **Firecrawl** (hosted, generous free tier) — first choice. Its `/extract` mode
  takes a JSON schema and returns structured data straight from a page, which maps
  directly onto Wikipedia's visa-policy tables without you writing custom HTML
  parsing. Handles JS-rendered pages too, though Wikipedia doesn't need that.
- **Crawl4AI** (open source, self-hosted, free) — use this instead if you'd rather
  not depend on another hosted API key, or want unlimited runs. Same idea — converts
  pages to clean, LLM-ready markdown/structured output — just running on your own
  machine via Python.
- **Playwright** — fallback only, for the rare page that needs JS interaction
  neither of the above handles well. Not expected to be necessary for these two
  sources.

Pick Firecrawl if you want to move fast and don't mind an API key; pick Crawl4AI if
you'd rather everything run locally and stay free indefinitely. Either output feeds
the same normalization step below.

### Pipeline

1. **Fetch** — Firecrawl/Crawl4AI pulls each country's Wikipedia visa-policy page
   (and the travel-advisory.info API response, which needs no fetch tooling at all,
   just an HTTP call).
2. **Normalize** — parse into the `visa_rules.json` / `advisories.json` schemas
   already defined in §4, keyed by nationality × destination. This is a good place
   to use the self-hosted open model (§11) rather than Claude — cleaning up
   inconsistently formatted table text into structured JSON is exactly the kind of
   high-volume, low-stakes task that doesn't need a frontier model.
3. **Validate** — spot-check a handful of countries against the live source by hand
   before trusting the pipeline; this data affects real travel safety framing even
   in a demo.
4. **Refresh cadence** — advisories change frequently (poll travel-advisory.info
   daily/weekly via a simple cron job or scheduled script); visa policy pages change
   rarely (monthly or on-demand re-scrape is plenty).
5. **Storage** — write straight into the Postgres tables the `visa_requirements_lookup`
   and `travel_advisory_lookup` tools already read from (§4) — the agent's tool
   interfaces don't change regardless of what's feeding them.

### Suggested location

Keep this as an offline job, separate from the live request path:

```
backend/
  scripts/
    scrape_visa_advisory/
      fetch_advisories.py      # travel-advisory.info API pull
      scrape_visa_wiki.py      # Firecrawl/Crawl4AI extraction
      normalize.py             # raw → visa_rules.json / advisories.json schema
      README.md                # your own notes on cadence, gotchas, source quirks
```

### Legal/ethical notes

- Respect `robots.txt` and rate limits on Wikipedia; cache aggressively so you're not
  re-scraping the same page on every agent run (you shouldn't be — this is a batch
  job, not a live tool call).
- Attribute Wikipedia per CC BY-SA if the data or derived text is ever shown to end
  users, not just used internally as retrieval context.
- Keep the "informational, not authoritative" disclaimer visible in the duty-of-care
  brief output, given the source is a community-maintained encyclopedia rather than
  a government feed.

### Deliverable: a teaching guide, not a finished scraper

Since the point of this workstream is for **you** to learn to build it, the
concrete deliverable Fable 5 (or a planning session with me) should produce first
is `backend/scripts/scrape_visa_advisory/SCRAPING_GUIDE.md` — a reference doc you
work through and implement from, not a pre-written script you paste in. It should
teach, in order:

1. **Mental model of a scraping pipeline** — fetch → parse → normalize → validate →
   store, and why each stage is a separate, testable step rather than one script.
2. **Reading the source before touching code** — how to inspect the
   travel-advisory.info API response shape (just JSON, a good warm-up) and how to
   inspect a Wikipedia visa-policy page's table structure (view source / browser
   devtools) before deciding what to extract.
3. **Firecrawl vs. Crawl4AI, hands-on** — a walkthrough of both on the *same* target
   page, so you see the tradeoff directly (hosted API + schema-based `/extract`
   vs. self-hosted markdown extraction) rather than taking the recommendation on
   faith. Include the actual request/response shapes for each.
4. **Defining an extraction schema** — how to go from "I want nationality, country,
   visa-required, allowed-stay-days" to a JSON schema Firecrawl's `/extract` (or a
   parsing function against Crawl4AI's markdown output) can fill in reliably.
5. **Normalizing messy real-world data** — Wikipedia tables are inconsistent across
   countries (different column names, footnotes, merged cells); walk through 2-3
   real examples of this and how to handle them, since this is usually where
   scrapers silently produce bad data.
6. **Rate limiting, caching, and idempotency** — why re-running the scraper
   shouldn't hammer the source or duplicate rows, with a concrete pattern (e.g.
   check-if-exists-then-upsert) rather than just "be polite" as advice.
7. **Validating output** — how to spot-check scraped rows against the live source
   by hand, and a lightweight way to flag suspicious rows (e.g. missing fields,
   unexpected values) for manual review before they reach the agent's tools.
8. **Exercises, not answers** — end each section with a small task for you to
   implement yourself (e.g. "write `fetch_advisories.py` for 5 countries and print
   the normalized JSON") rather than the guide containing the finished
   `scrape_visa_advisory/` scripts. The scripts in the repo tree above are what
   *you* build while working through the guide, not what ships with it.

This guide is the actual first output of the data-scraping workstream — treat
writing it (by Fable 5 or in a follow-up planning pass) as its own small task
before you start implementing.

---

## 11. Open-source model hosting (cost reduction)

### Where an open model fits (and where it doesn't)

The core orchestrator — policy conflict reasoning, re-planning decisions, memo/brief
generation — stays on Claude Sonnet 5 (Opus for hard cases). That's the part where a
wrong or uncited answer is expensive, and it's also comparatively low-volume (one
run per itinerary request). The open model is for **high-volume, low-stakes**
sub-tasks that don't need frontier-level judgment:

- Cleaning scraped visa/advisory data into structured JSON (§10)
- Reformatting/summarizing tool results before they go back into the orchestrator's
  context
- Simple extraction tasks (e.g. pulling structured fields out of a fare-search
  response)

### Hosting: Vultr Serverless Inference

Since you already have credits there, use Vultr Serverless Inference as the host —
it exposes an OpenAI-compatible chat completions endpoint in front of open-weight
models, so no custom inference server code is needed. Check the current model
catalog in the Vultr console when you set this up (it changes over time), but the
right class of model is:

- **Qwen2.5-32B-Instruct** or **Llama 3.3 70B-Instruct** — strong instruction-following
  for structured-extraction tasks at a fraction of Claude's per-token cost. Start with
  the smaller end (Qwen2.5-14B/32B) since these sub-tasks are simple extraction, not
  deep reasoning — quality difference vs. a 70B model won't matter here, and smaller
  means cheaper and faster.
- If Vultr's catalog has a dedicated instruct-tuned extraction/JSON-mode variant,
  prefer it over a general chat model for the normalization step in §10.

### Making the swap painless: LiteLLM

Put [LiteLLM](https://github.com/BerriAI/litellm) (open source, self-hostable) in
front of both backends as a single OpenAI-compatible proxy. Your orchestrator code
calls one interface; LiteLLM's routing config decides whether a given call goes to
Anthropic (Claude) or to the Vultr-hosted endpoint. Benefits:

- No branching logic in the orchestrator for "which provider" — that's config, not
  code.
- Built-in fallback: if the Vultr endpoint is slow/down, route to Claude Haiku as a
  backup for the same sub-task without changing calling code.
- Pairs naturally with Langfuse (also open source, self-hostable) for tracking the
  actual cost/latency split between the two backends — lets you prove out the
  cost-reduction hypothesis with real numbers instead of assuming it.

### Suggested workflow

1. Prototype the sub-task prompts locally against **Ollama** running the same model
   family (e.g. `qwen2.5:32b`) — free, fast iteration without burning Vultr credits.
2. Once the prompt is solid, point LiteLLM's routing config at the Vultr Serverless
   Inference endpoint for that task.
3. Watch Langfuse for a week of real traffic to confirm the open model is actually
   cheaper *and* good enough (no silent quality regression in the scraped-data
   normalization output, since bad JSON there would quietly corrupt visa/advisory
   data) before removing the Claude fallback path entirely.

---

## 12. Suggested repo structure


```
Corporate-Travel-Agent/
  PLAN.md                  (this file)
  docker-compose.yml
  backend/
    app/
      orchestrator/        # the plan/retrieve/check/replan loop
      tools/                # policy_lookup, rates_lookup, visa/advisory, fares, fx
      conflict_engine/      # deterministic rules + LLM fallback
      memo/                 # approval memo + duty-of-care brief generation
      db/                   # models, migrations
    scripts/
      scrape_visa_advisory/    # your own scraping workstream (§10) — offline, not on the request path
    seed_data/
      policy.md
      negotiated_rates.json
      visa_rules.json           # placeholder until §10's pipeline populates it for real
      advisories.json           # placeholder until §10's pipeline populates it for real
  frontend/
    (Next.js app: intake form, itinerary viewer, trace panel)
  litellm_config.yaml        # routing rules: Claude for core reasoning, Vultr-hosted model for cheap sub-tasks (§11)
```

## 13. What to hand Fable 5 first

Start with Phase 0 + Phase 1 as a single unit of work: scaffold the repo, seed the
synthetic data, and get the plan→retrieve→conflict→re-plan loop running end-to-end
against stubbed tools with a visible trace log. That's the smallest slice that proves
the concept and is the right checkpoint before investing in real RAG or real external
APIs. The data-scraping (§10) and open-model-hosting (§11) workstreams are yours to
build in parallel — Fable 5's build-out just needs the tool interfaces respected
(§4) so either piece can be swapped in without touching the orchestrator.

For the data-scraping workstream specifically, ask Fable 5 to write
`SCRAPING_GUIDE.md` (§10's "Deliverable" subsection) *before* any scraper code —
it's a teaching reference for you to implement from, not something to hand off as
finished code.
