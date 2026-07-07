"""Airport directory backed by the OurAirports open dataset (public domain).

Resolves IATA codes and free-text city names to real airports, and provides
coordinates for great-circle flight modeling. Refresh the underlying data
with `python scripts/fetch_airports.py`.
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path


def _fold(text: str) -> str:
    """Casefold + strip accents so 'Sao Paulo' matches 'São Paulo'."""
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(c for c in normalized if not unicodedata.combining(c)).casefold()


class AirportDirectory:
    def __init__(self, data_path: Path) -> None:
        payload = json.loads(data_path.read_text(encoding="utf-8"))
        self.source = payload["source"]
        self.airports: list[dict] = payload["airports"]
        self.by_iata: dict[str, dict] = {a["iata"]: a for a in self.airports}

        # city (accent-folded) -> best airport (large beats medium)
        self._by_city: dict[str, dict] = {}
        for airport in self.airports:
            if not airport["city"]:
                continue
            key = _fold(airport["city"])
            current = self._by_city.get(key)
            if current is None or (
                airport["size"] == "large_airport" and current["size"] != "large_airport"
            ):
                self._by_city[key] = airport

        # Sorted longest-first so multi-word cities win substring scans.
        self._city_keys = sorted(self._by_city, key=len, reverse=True)

    def get(self, iata: str) -> dict | None:
        return self.by_iata.get(iata.strip().upper())

    def resolve_city(self, city: str) -> dict | None:
        return self._by_city.get(_fold(city))

    def find_city_in_text(self, text: str, exclude_iatas: set[str] = frozenset()) -> dict | None:
        """Longest city-name match appearing in free text (accent-insensitive).
        Only considers cities with large airports first, then medium."""
        folded = _fold(text)
        best: dict | None = None
        for key in self._city_keys:
            if len(key) < 4:  # too short to match reliably in prose
                continue
            if key in folded:
                airport = self._by_city[key]
                if airport["iata"] in exclude_iatas:
                    continue
                if best is None or (
                    airport["size"] == "large_airport" and best["size"] != "large_airport"
                ) or (airport["size"] == best["size"] and len(key) > len(_fold(best["city"]))):
                    best = airport
                    if airport["size"] == "large_airport":
                        # longest large-airport match wins outright
                        break
        return best
