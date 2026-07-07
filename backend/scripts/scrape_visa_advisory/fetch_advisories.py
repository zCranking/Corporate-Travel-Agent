"""Stage 1a: fetch travel advisories.

Source: US State Department Consular Affairs data API (official JSON feed of
all current travel advisories). Originally planned source travel-advisory.info
is serving an invalid TLS certificate as of 2026-07, so the State Dept feed —
the guide's cross-check source — is primary.

Raw responses are cached to fixtures/ so downstream stages can be iterated on
without re-hitting the network.
"""

from __future__ import annotations

import requests

from common import load_cache, save_cache

API_URL = "https://cadataapi.state.gov/api/TravelAdvisories"
USER_AGENT = "CorporateTravelAgent-demo/0.1 (educational project)"


def fetch_advisories(force: bool = False) -> list[dict]:
    if not force:
        cached = load_cache("advisories_raw.json")
        if cached is not None:
            print(f"fetch_advisories: using cache ({len(cached)} records)")
            return cached
    resp = requests.get(API_URL, timeout=60, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    data = resp.json()
    save_cache("advisories_raw.json", data)
    print(f"fetch_advisories: fetched {len(data)} records from State Dept API")
    return data


if __name__ == "__main__":
    records = fetch_advisories()
    print("sample:", records[0]["Title"])
