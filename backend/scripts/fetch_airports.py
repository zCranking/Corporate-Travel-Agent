"""Fetch the OurAirports open dataset (public domain) and build the compact
airport reference the agent uses for route resolution and flight modeling.

Keeps large + medium airports with scheduled service and an IATA code
(~2,500 rows): iata, name, city, country (ISO), lat, lon.

Usage (from backend/):
    python scripts/fetch_airports.py
"""

from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

import requests

sys.stdout.reconfigure(encoding="utf-8")

SOURCE = "https://davidmegginson.github.io/ourairports-data/airports.csv"
DEST = Path(__file__).parents[1] / "data" / "airports.json"
USER_AGENT = "CorporateTravelAgent-demo/0.1 (educational project)"


def main() -> None:
    print(f"downloading {SOURCE} ...")
    resp = requests.get(SOURCE, timeout=120, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()

    reader = csv.DictReader(io.StringIO(resp.text))
    airports = []
    for row in reader:
        if (
            row["type"] in ("large_airport", "medium_airport")
            and row["scheduled_service"] == "yes"
            and row["iata_code"]
        ):
            airports.append({
                "iata": row["iata_code"].strip().upper(),
                "name": row["name"],
                "city": row["municipality"],
                "country": row["iso_country"],
                "lat": float(row["latitude_deg"]),
                "lon": float(row["longitude_deg"]),
                "size": row["type"],
            })

    DEST.parent.mkdir(exist_ok=True)
    DEST.write_text(json.dumps({
        "source": SOURCE,
        "license": "Public domain (OurAirports)",
        "airports": airports,
    }, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {len(airports)} airports -> {DEST}")


if __name__ == "__main__":
    main()
