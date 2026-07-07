"""Negotiated rate agreement lookup (stub reading negotiated_rates.json)."""

from __future__ import annotations

import json
from pathlib import Path


class RatesStore:
    def __init__(self, rates_path: Path) -> None:
        self._data = json.loads(rates_path.read_text(encoding="utf-8"))

    def air_contract_for_route(self, route: str) -> dict | None:
        for contract in self._data["air"]:
            if route in contract["routes"]:
                return contract
        return None

    def hotel_contracts_for_city(self, city: str) -> list[dict]:
        return [c for c in self._data["hotel"] if c["city"] == city]
