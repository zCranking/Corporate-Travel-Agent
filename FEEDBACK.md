# FEEDBACK.md — Honest self-review

What's genuinely good, what's modeled or simplified, and what I'd build next.
A reviewer should be able to trust the rest of the docs *because* this file
exists.

## What holds up

- **The re-planning loop is real, not staged.** Conflicts come from
  deterministic rules over live-retrieved data; the replan tightens
  constraints and re-retrieves everything; the trace is the actual execution
  record, not a rendering. The escalation path (unfixable conflict → human
  review, immediately) fell out of a bug found during testing and made the
  design better.
- **The grounding guarantees are structural, not prompt-based.** The LLM
  cannot introduce a policy claim: rules carry clause IDs by construction,
  tier-2 findings are filtered against the retrieved clause set, and the memo
  is assembled from typed objects.
- **The data is as real as keyless data can be.** 207 advisories (US State
  Dept), 580 visa rules across 3 nationalities (Wikipedia, controlled-
  vocabulary normalized), 3,274 airports (OurAirports), live FX with a
  fallback chain.

## Known limitations — read before relying on anything

1. **Fares and non-contract hotel rates are modeled.** Deterministic
   distance-based and rate-cap-relative formulas, labeled as such
   everywhere. There is no keyless fare API; Duffel/Amadeus sandbox is the
   designed swap-in behind the existing `fare_search` / `hotel_search`
   signatures. Do not read the dollar amounts as quotes.
2. **Mixed-cabin fares are approximated** as the mean of the two published
   cabin fares — a placeholder pricing rule that a real fare source would
   replace.
3. **Visa data is Wikipedia.** Excellent coverage, community-maintained,
   CC BY-SA — and explicitly *informational* in every output. A production
   system would license IATA Timatic. Processing times are conservative
   defaults by requirement type (consular ≈ 15 days, e-visa ≈ 7), not
   per-country data.
4. **Advisory coverage has gaps.** The State Dept feed snapshot is missing a
   few countries (Japan, at the time of writing). The system reports
   "Unknown — confirm manually" rather than inventing a level — correct
   behavior, but a second source (e.g. UK FCDO) would close the gap.
5. **Policy retrieval is keyword scoring, not embeddings.** With an
   8-clause corpus it retrieves essentially everything relevant, so pgvector
   would demo nothing today. The `PolicyStore.search()` interface is where
   embeddings land when the corpus grows (PLAN.md Phase 2).
6. **One traveler, one trip, no persistence.** No Postgres, no multi-user
   audit trail, no approval workflow state machine. `PLAN.md` §7 sketches
   that path (schema keyed by company/policy-version, job queue, OTel).
7. **The advisory-level check keys off the destination country only** — a
   layover in a Level-3 country wouldn't trigger T&E-5.1. The tier-2 LLM
   review can catch this in Claude mode, but a rule should own it.
8. **`per_diem_region` and city rate tiers are compact hand mappings.**
   Adequate for a demo; a production build would source both from a
   maintained reference (and put them in the policy corpus itself).

## Tradeoffs I'd defend

- **Deterministic replanning (fix-hints) over LLM replanning.** The seeded
  conflict types have mechanical fixes; using Claude to "decide" them would
  add cost, latency, and nondeterminism for zero demo value. The loop's
  structure doesn't change when an LLM replanner becomes worth it.
- **No agent framework.** The loop is ~200 lines of explicit Python. Every
  framework abstraction it would have used (tool registry, step planner,
  memory) is either trivial here or actively in the way of the trace.
- **Single-file frontend.** React would be more impressive-looking and
  communicate less. The UI's job is to make the loop legible.

## Next steps, in order of value

1. Duffel sandbox fares behind `fare_search` — turns the biggest "modeled"
   into "real" with one file changed.
2. A second advisory source merged by freshness (fills the Japan-style gaps).
3. Layover-country advisory rule (limitation 7).
4. Postgres + itinerary/audit persistence, then the approval workflow.
5. pgvector policy retrieval once there's a real multi-document policy corpus.
