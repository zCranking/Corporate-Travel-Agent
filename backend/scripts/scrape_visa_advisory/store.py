"""Stage 4: store validated rows into the files the agent's tools read.

Phase 1's "database" is backend/seed_data/*.json — the VisaAdvisoryStore tool
reads these directly, so writing here is the Phase-1 equivalent of the
Postgres upsert described in the guide. Writes are idempotent: rows are keyed
(country for advisories; nationality+destination for visa rules) and replaced,
not appended. Rows from other sources (e.g. hand-written synthetic rows for
nationalities the pipeline hasn't covered) are preserved.
"""

from __future__ import annotations

import json

from common import SEED_DATA


def store_advisories(rows: list[dict]) -> None:
    path = SEED_DATA / "advisories.json"
    existing = json.loads(path.read_text(encoding="utf-8"))["advisories"]
    scraped_countries = {r["country"] for r in rows}
    kept = [a for a in existing if a["country"] not in scraped_countries]
    merged = sorted(kept + rows, key=lambda a: a["country"])
    path.write_text(
        json.dumps({"advisories": merged}, indent=2, ensure_ascii=False),
        encoding="utf-8")
    print(f"store_advisories: wrote {len(rows)} scraped + {len(kept)} kept "
          f"-> {path}")


def store_visa_rules(rows: list[dict]) -> None:
    path = SEED_DATA / "visa_rules.json"
    existing = json.loads(path.read_text(encoding="utf-8"))["rules"]
    scraped_keys = {(r["nationality"], r["destination_country"]) for r in rows}
    kept = [r for r in existing
            if (r["nationality"], r["destination_country"]) not in scraped_keys]
    merged = sorted(kept + rows,
                    key=lambda r: (r["nationality"], r["destination_country"]))
    path.write_text(
        json.dumps({"rules": merged}, indent=2, ensure_ascii=False),
        encoding="utf-8")
    print(f"store_visa_rules: wrote {len(rows)} scraped + {len(kept)} kept "
          f"-> {path}")
