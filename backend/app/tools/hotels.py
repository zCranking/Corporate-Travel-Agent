"""Hotel availability: negotiated contracts (company corpus) + modeled market
options.

Negotiated properties come from seed_data/negotiated_rates.json — real
companies hold these contracts privately, so this file plays the role of the
firm's contract store. For cities without a contract, market options are
modeled relative to the destination's T&E rate cap (clearly labeled as
modeled; a hotel-content API is the Phase-3 swap-in).
"""

from __future__ import annotations

from ..policy_constants import hotel_rate_cap
from .rates_lookup import RatesStore

# Market model: (label, multiplier vs. the city's T&E rate cap)
MARKET_TIERS = [
    ("Premium International", 1.30),   # what an unconstrained draft picks
    ("Business District", 0.95),
    ("Midscale Corporate", 0.72),
]


class HotelMarket:
    def __init__(self, rates: RatesStore) -> None:
        self.rates = rates

    def hotel_search(self, city: str, policy_compliant_only: bool = False) -> list[dict]:
        cap = hotel_rate_cap(city)
        options: list[dict] = []

        for contract in self.rates.hotel_contracts_for_city(city):
            options.append({
                "option_id": contract["contract_id"],
                "property": contract["property"],
                "nightly_rate_usd": contract["negotiated_rate_usd"],
                "negotiated": True,
                "contract_id": contract["contract_id"],
                "modeled": False,
            })

        for label, multiplier in MARKET_TIERS:
            options.append({
                "option_id": f"MKT-{city[:3].upper()}-{label.split()[0][:4].upper()}",
                "property": f"{label} Hotel {city}",
                "nightly_rate_usd": round(cap * multiplier),
                "negotiated": False,
                "contract_id": None,
                "modeled": True,
            })

        if policy_compliant_only:
            negotiated = [h for h in options if h["negotiated"]]
            # T&E-3.2: negotiated property when one exists; otherwise any
            # option within the T&E-3.1 cap.
            options = negotiated or [
                h for h in options if h["nightly_rate_usd"] <= cap]

        options.sort(key=lambda h: h["nightly_rate_usd"])
        return options
