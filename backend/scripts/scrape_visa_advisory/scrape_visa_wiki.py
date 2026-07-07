"""Stage 1b: fetch visa-requirement data for a nationality.

Source: Wikipedia "Visa requirements for <nationality> citizens" pages
(CC BY-SA — attribution carried through to the stored rows), fetched via the
MediaWiki API rather than raw page scraping: one polite request per
nationality, no HTML session/robots concerns, and stable parsed HTML output.

Raw page HTML is cached to fixtures/.
"""

from __future__ import annotations

import requests

from common import load_cache, save_cache

API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "CorporateTravelAgent-demo/0.1 (educational project; visa-data pipeline)"

PAGE_BY_NATIONALITY = {
    "US": "Visa requirements for United States citizens",
    "GB": "Visa requirements for British citizens",
    "IN": "Visa requirements for Indian citizens",
}


def fetch_visa_page_html(nationality: str, force: bool = False) -> str:
    page = PAGE_BY_NATIONALITY[nationality]
    cache_name = f"visa_wiki_{nationality}.json"
    if not force:
        cached = load_cache(cache_name)
        if cached is not None:
            print(f"scrape_visa_wiki: using cache for {nationality}")
            return cached["html"]
    resp = requests.get(
        API_URL,
        params={
            "action": "parse", "page": page, "format": "json",
            "prop": "text", "formatversion": 2,
        },
        timeout=60,
        headers={"User-Agent": USER_AGENT},
    )
    resp.raise_for_status()
    payload = resp.json()
    html = payload["parse"]["text"]
    save_cache(cache_name, {"page": page, "html": html})
    print(f"scrape_visa_wiki: fetched {page!r} ({len(html):,} chars)")
    return html


if __name__ == "__main__":
    html = fetch_visa_page_html("US")
    print("fetched", len(html), "chars")
