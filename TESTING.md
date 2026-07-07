# Testing Guide

Every scenario below works in **local mode** (no API key). The last section
covers what changes in **Claude mode** and how to verify it.

## 0. Setup

```powershell
cd backend
pip install -r requirements.txt
```

## 1. Automated tests (no network, no key)

```powershell
python -m pytest tests/ -q
```

Expected: **68 passed**. Coverage:

| File | What it proves |
|---|---|
| `tests/test_tools.py` | airport IATA/city resolution (accent-insensitive), haversine against a known LAX–JFK distance, fare ordering/determinism, hotel compliance filtering, policy clause parsing/search, real US→BR visa row, FX rates & fallbacks |
| `tests/test_conflict_rules.py` | every deterministic rule fires on the right input with the right clause ID and severity — and stays silent on clean input |
| `tests/test_loop.py` | the São Paulo scenario re-plans to APPROVED with all segments T&E-2.2-compliant; retrieval re-runs every iteration; unfixable conflicts escalate immediately; memos cite every conflict clause |
| `tests/test_intent_parser.py` | date patterns (incl. year rollover, Dec→Jan wrap), city extraction, IATA-in-message, error messages for missing city/dates |
| `tests/test_scraper_pipeline.py` | Niger≠Nigeria mapping, controlled vocabulary, unmapped wording returns None (never a guess), full normalize+validate over the cached real fixtures |

## 2. CLI demo — local mode

```powershell
python run_demo.py
```

Expected: trace shows **iteration 0** with 4 blocking conflicts
(`CABIN_CLASS_SEGMENT` ×2, `HOTEL_NOT_NEGOTIATED`, `HOTEL_RATE_CAP`), a
`replan`, then **iteration 1** clean → `State: APPROVED after 2 iteration(s)`.
Outputs written to `out/trace.json`, `out/approval_memo.md`,
`out/duty_of_care.md`.

Other scenarios:

```powershell
# Any destination — business class allowed (12h direct legs), JPY total via live FX
python run_demo.py --message "Vendor audit in Tokyo, Nov 10-14"

# Escalation: e-visa needs ~7 days processing, trip is sooner + inside the
# 14-day booking window -> NEEDS_HUMAN_REVIEW without burning replan iterations
python run_demo.py --message "Urgent escalation in Sao Paulo next week, Jul 13-15"

# Different traveler nationality (real scraped GB rules) and origin
python run_demo.py --nationality GB --origin LHR --message "Board meeting in New York, Oct 6-9"

# Friendly failure: no destination found
python run_demo.py --message "I need to travel somewhere nice"
```

## 3. Web app — local mode

```powershell
python -m uvicorn server:app --port 8000
```

- Open <http://localhost:8000> — header badge should read **local mode (no API key)**.
- Click each example prompt and **Plan trip**. Check:
  - **São Paulo QBR** → APPROVED after 2 iterations; trace shows red conflict
    lines in iteration 0 and an amber replan line; hotel is the negotiated
    Hilton; total shows ≈ BRL at a live rate.
  - **Tokyo audit** → business cabin kept (legs ≥ 8h); "modeled rate" tag on
    the hotel; ≈ JPY total.
  - **Short-notice Mexico City** → NEEDS HUMAN REVIEW with `T&E-1.1
    ADVANCE_BOOKING` (and visa items depending on nationality).
  - Nonsense origin (`QQQ`) or a message without a city/date → readable error
    under the button, not a stack trace.
- API check without the UI:

```powershell
curl http://localhost:8000/api/health
curl -X POST http://localhost:8000/api/plan -H "Content-Type: application/json" `
  -d '{"message": "Client workshop in London, Sep 2-4"}'
```

## 4. Data pipeline

```powershell
python scripts/fetch_airports.py                 # ~3,300 airports
cd scripts/scrape_visa_advisory
python run.py --force                            # re-fetch advisories + US visa rules
```

Expected: report ends with `0 unmapped` for both sources. If Wikipedia has
edited a table since, a new wording may appear as
`unmapped: visa wording not in vocabulary: ...` — that's the fail-loud design
working; add the phrase to `_REQUIREMENT_PATTERNS` in `normalize.py` and
re-run.

## 5. Claude mode

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."
python -m uvicorn server:app --port 8000
```

What changes (and how to verify):

1. **Header badge** reads `Claude mode · claude-sonnet-5`
   (`/api/health` → `"mode": "claude"`).
2. **Intent parsing** — try messages the local parser can't handle:
   *"My QBR got moved to the first week of March — get me to our Brazil
   office, back by Friday"*. The result card shows `intent parsed by claude`.
   The destination still must resolve against the real airport directory —
   Claude cannot invent an airport.
3. **Tier-2 review** — the trace may show a violet `llm conflict_review`
   line; any findings appear in the memo under *"Reviewer notes (AI judgment
   tier, clause-grounded)"* and as violet pills. Every one cites a clause ID
   from the retrieved set (ungrounded findings are dropped and counted in the
   trace line).
4. **Memo summary** — the memo header reads `Executive summary (claude)` with
   prose specific to the itinerary instead of the fixed template line.

Cost note: a plan request in Claude mode makes 2-3 small Sonnet calls
(parse, review, summary) — roughly a cent-scale operation. Unset the key
(`Remove-Item Env:ANTHROPIC_API_KEY`) and restart to return to local mode.

## 6. Known-good regression snapshot

After any change, this one command is the quickest confidence check:

```powershell
cd backend
python -m pytest tests/ -q && python run_demo.py | Select-String "State:"
```

Expected: `68 passed` and `State: APPROVED after 2 iteration(s)`.
