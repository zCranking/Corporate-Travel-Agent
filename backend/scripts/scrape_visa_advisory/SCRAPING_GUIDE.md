# Scraping Guide: Visa & Advisory Data

This is a **teaching document**, not a finished pipeline. It won't hand you working
scripts — it walks you through the concepts, shows you both tool options side by
side, and ends each section with something to build yourself. The scripts you end
up with (`fetch_advisories.py`, `scrape_visa_wiki.py`, `normalize.py`) are the
*output* of working through this guide, not an attachment to it.

Read this alongside [PLAN.md](../../../PLAN.md) §10 for the source selection
rationale (why travel-advisory.info and Wikipedia, why not IATA Timatic) and §4 for
the exact `visa_rules.json` / `advisories.json` schemas you're populating.

APIs and page structures drift over time — before you write code against anything
below, open the actual page/endpoint in your browser and confirm the shape matches
what's described here. Treat every concrete field name in this guide as "probably
right, verify it" rather than gospel.

---

## 1. The mental model: five separate stages

A scraper that works is really five small, independently-testable stages glued
together. Beginners tend to write one script that does everything, which makes it
impossible to tell *where* it broke when the output looks wrong. Keep them separate
from day one:

```
FETCH        →   PARSE        →   NORMALIZE       →   VALIDATE      →   STORE
(get raw      (pull structure   (reshape into        (sanity-check    (write to
 HTML/JSON     out of raw        your target          before it        Postgres)
 off the       response)         schema)               reaches the
 network)                                               agent)
```

Why this matters in practice: if `visa_rules.json` has garbage in it, you want to
be able to ask "was the fetch wrong, the parse wrong, or the normalize step wrong?"
independently — and you can only do that if each stage is a function you can call
and inspect on its own, with its own test data. Resist the urge to write a single
`scrape_everything()` function.

**Exercise:** before writing any real code, sketch these five stages as empty
Python functions with type hints (e.g. `def fetch_advisory_json(country_code: str) -> dict: ...`)
for the advisories source. Don't implement them yet — just get the shape of the
pipeline down on paper/in a file.

---

## 2. Read the source before you touch code

### travel-advisory.info (advisories — this one's just an API call)

This is the easier of your two sources because there's no HTML to parse — it's a
JSON API. Before writing a fetch function:

1. Open `https://www.travel-advisory.info/api` in a browser and read the docs page.
2. Hit the endpoint directly (e.g. `https://www.travel-advisory.info/api?countrycode=BR`
   for Brazil) and look at the raw JSON. Note the exact field names and nesting —
   don't guess, look.
3. Check what a *missing* or *unknown* country looks like in the response (this
   matters for your normalize/validate stages later — you need to know what
   "no data" looks like versus "data with a zero value").

**Exercise:** using `curl` or your browser, pull the raw JSON for three countries —
one with a high advisory level, one with a low one, and one you expect might be
missing or sparse (a small island nation is a good test case). Save the three raw
responses as fixture files (e.g. `fixtures/advisory_br.json`) — you'll use these to
test your parser without hitting the network every time.

### Wikipedia visa-policy pages (this one needs real HTML inspection)

1. Open `https://en.wikipedia.org/wiki/Visa_policy_of_Brazil` (or your traveler's
   actual nationality) in a browser.
2. Use devtools (right-click → Inspect) on the visa-requirement table. Note:
   - What's the table's CSS class? (Wikipedia commonly uses `wikitable sortable`.)
   - What are the columns, in order? Usually something like: country, visa
     requirement, allowed stay, notes — but **column order and wording differ
     between country pages**, which is exactly the kind of inconsistency your
     normalize stage has to handle later.
   - Are there footnote markers (`[1]`, `[a]`) inside cells? These will show up in
     scraped text and need to be stripped.
3. Compare two different countries' pages side by side. They will not have
   identical table structure. This is the most important thing to notice before
   you write a parser — if you only look at one example page, you'll write a
   parser that breaks on the second country you try.

**Exercise:** manually inspect three different countries' visa-policy pages and
write down (in a scratch file, plain English) every structural difference you find
between their tables. This list becomes your normalize-stage checklist in §5.

---

## 3. Firecrawl vs. Crawl4AI, hands-on

Don't take the recommendation in PLAN.md on faith — try both against the *same*
Wikipedia page and compare what you get back. That comparison will teach you more
about the tradeoff than any description would.

### Option A: Firecrawl (hosted, schema-based extraction)

Firecrawl's `/extract` endpoint takes a URL plus a JSON schema describing what you
want, and returns structured data pulled straight from the page — you don't write
HTML-parsing code at all. Sign up for a free API key at firecrawl.dev first.

Rough shape of the call (verify current parameter names against their docs — this
API evolves):

```python
import requests

response = requests.post(
    "https://api.firecrawl.dev/v1/extract",
    headers={"Authorization": f"Bearer {FIRECRAWL_API_KEY}"},
    json={
        "urls": ["https://en.wikipedia.org/wiki/Visa_policy_of_Brazil"],
        "schema": {
            "type": "object",
            "properties": {
                "visa_requirements": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "country": {"type": "string"},
                            "requirement": {"type": "string"},
                            "allowed_stay": {"type": "string"},
                        },
                    },
                }
            },
        },
    },
)
print(response.json())
```

**What to notice:** you're describing the *shape you want*, and an LLM behind the
API does the extraction. That's powerful but means you should sanity-check the
output against the actual page rather than trusting it blindly — it can
misinterpret an ambiguous table just like a person skimming quickly could.

### Option B: Crawl4AI (self-hosted, markdown-first)

Crawl4AI fetches the page and hands you back clean markdown (or you can ask it for
structured extraction too, but its core strength is markdown conversion). Install
locally with `pip install crawl4ai` and run it against the same page:

```python
import asyncio
from crawl4ai import AsyncWebCrawler

async def main():
    async with AsyncWebCrawler() as crawler:
        result = await crawler.arun(url="https://en.wikipedia.org/wiki/Visa_policy_of_Brazil")
        print(result.markdown)

asyncio.run(main())
```

**What to notice:** you get markdown, not pre-structured JSON — the table becomes
a markdown table in text form. You (or a small LLM call — this is a good candidate
for the Vultr-hosted open model from §11 of PLAN.md) still have to parse that
markdown table into your schema. More manual work, but free, self-hosted, and you
can see exactly what transformation happened at each step.

**Exercise:** run both against the same three country pages you inspected in §2.
Write down: which one required less code to get to your target schema? Which one's
failure mode was easier to debug when it got a country's table wrong? There's no
single right answer — this is about you forming your own opinion instead of taking
PLAN.md's recommendation as fixed.

---

## 4. Defining an extraction schema

Whichever tool you land on, you need to decide the *shape* you're extracting into
before you write extraction code. Work backward from the target schema in
PLAN.md §4 (`visa_rules.json`), something like:

```json
{
  "nationality": "BR",
  "destination": "US",
  "requirement": "visa_required",
  "allowed_stay_days": null,
  "notes": "ESTA not applicable; standard B1/B2 visa required",
  "source": "wikipedia",
  "source_url": "https://en.wikipedia.org/wiki/Visa_policy_of_Brazil",
  "scraped_at": "2026-07-05"
}
```

Two fields worth thinking hard about, because they're where ambiguity lives:

- `requirement` — Wikipedia tables use inconsistent wording across countries
  ("visa not required", "visa-free", "e-Visa", "Visa on arrival"...). Decide your
  own small controlled vocabulary (e.g. `visa_free`, `evisa`, `visa_on_arrival`,
  `visa_required`) and map every page's wording onto it — don't just copy the raw
  text into a field your conflict-checker will later try to reason over.
- `source` / `source_url` / `scraped_at` — carry provenance through every row. When
  something looks wrong six months from now, you want to know instantly which page
  and when, not have to re-derive it.

**Exercise:** write the JSON Schema (or a Pydantic model, which is more useful
since you'll validate against it in §7) for one row of `visa_rules.json`, including
your own controlled vocabulary for `requirement`. Do the same for one row of
`advisories.json`.

---

## 5. Normalizing messy real-world data

This is where scrapers quietly go wrong, so it deserves its own pass separate from
extraction. Take the structural differences you wrote down in §2 and handle them
explicitly rather than hoping they don't matter:

- **Footnote markers** (`[1]`, `[note 2]`) inside cell text — strip with a regex
  before anything else touches the string.
- **Inconsistent wording** for the same underlying fact ("Not required", "visa not
  required", "Visa-free") — this is exactly what your controlled vocabulary from
  §4 is for. Write a mapping function and *fail loudly* (raise, don't silently
  default) on any wording you haven't seen before, so you notice new edge cases
  instead of miscategorizing them.
- **Missing data** — some countries' pages won't have a row for some destinations.
  Decide explicitly: does that mean "definitely visa-free" or "unknown, look it
  up manually"? These are very different in a duty-of-care context — don't let
  "missing" silently become "no requirement."
- **Merged cells / regional groupings** (e.g. a single row covering "Schengen
  Area" rather than one row per country) — decide whether you expand these into
  one row per country or keep them grouped and expand at query time. Expanding at
  scrape time is usually simpler for the agent's lookup tool.

**Exercise:** take one real Wikipedia page you inspected earlier and, by hand,
normalize its raw table into 5-10 rows of your target schema — no code yet, just
you doing the transformation manually in a text file. If you can't do it correctly
by hand, you're not ready to automate it. Once you can, write `normalize.py`
against your own hand-worked example as the first test case.

---

## 6. Rate limiting, caching, and idempotency

This is a batch job that runs on a schedule, not a live call in the agent's request
path — so "be polite to the source" isn't just courtesy, it's the actual design:

- **Rate limit yourself** on the Wikipedia scrape — a small delay between requests
  (e.g. `time.sleep(1)` between pages) is enough for this volume of pages; there's
  no need for anything sophisticated at this scale.
- **Cache raw responses** to disk (the fixture files from §2 are the seed of this)
  so re-running your normalize/validate logic during development doesn't re-hit
  the network every time. Separate "fetch was expensive, cache it" from "parsing
  logic is what I'm iterating on."
- **Idempotent writes** — running the scraper twice on the same day should update
  existing rows, not duplicate them. The pattern: key each row by
  `(nationality, destination)` (or `country_code` for advisories) and upsert
  (`INSERT ... ON CONFLICT DO UPDATE` in Postgres) rather than blind insert.

**Exercise:** write your `fetch_advisories.py` to check for a cached fixture file
first and only hit the network if it's missing or older than N days. This one
habit will save you the most iteration time going forward.

---

## 7. Validating output before it reaches the agent

Bad data here isn't just a bug — a wrong "visa not required" could strand a real
traveler, so validation is not optional polish. Two layers:

1. **Automated sanity checks**, run on every batch before it's written to
   Postgres: required fields present, `requirement` is one of your controlled
   vocabulary values (not raw scraped text that slipped through), no duplicate
   `(nationality, destination)` keys, advisory levels within expected range (e.g.
   1-4 if that's travel-advisory.info's scale — check the actual docs).
2. **Manual spot-checks**, done by you, on a handful of countries per batch —
   open the live Wikipedia page or travel-advisory.info response and compare
   against what your pipeline produced. Do this every time you change the
   parser, not just once at the start.

**Exercise:** write a `validate.py` that takes a batch of normalized rows and
raises (with a specific message, not a generic error) on: missing required
fields, a `requirement` value outside your controlled vocabulary, and duplicate
keys. Feed it your hand-normalized example from §5 first to confirm it passes
clean data, then deliberately break one field and confirm it catches it.

---

## 8. Putting it together

Once you've worked through 1-7, you should have:

```
backend/scripts/scrape_visa_advisory/
  fixtures/                 # raw cached responses from §2, used as test inputs
  fetch_advisories.py       # stage 1+2 for advisories (it's just an API call)
  scrape_visa_wiki.py       # stage 1+2 for visa pages (Firecrawl or Crawl4AI, your choice from §3)
  normalize.py              # stage 3, using the schema from §4 and rules from §5
  validate.py               # stage 4, from §7
  store.py                  # stage 5 — upsert into Postgres, keyed per §6
  README.md                 # your own running notes: gotchas, which tool you picked and why, refresh cadence you settled on
```

Wire these into a single `run.py` only after each piece works on its own against
the fixtures — that ordering (bottom-up, stage by stage, tested independently) is
the actual skill this guide is trying to teach, more so than the scraping specifics
themselves.

**Final exercise:** run the full pipeline end-to-end for 10 countries, then do a
manual spot-check (§7) on all 10 against the live sources. If more than 1-2 look
wrong, go back to §5 — you've found a normalization case you haven't handled yet,
which is the normal and expected way this goes.
