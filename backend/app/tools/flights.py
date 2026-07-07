"""Flight availability built on real geography, modeled prices.

Routes, distances, and durations come from real airport coordinates
(OurAirports, public domain) via great-circle math — so any city pair with
scheduled-service airports works. Fares are a documented deterministic model
(distance-based, calibrated against typical corporate one-way fares), because
no fare API is available without a commercial key; swap `_price` for a
Duffel/Amadeus call in Phase 3 without touching callers.
"""

from __future__ import annotations

from math import asin, cos, radians, sin, sqrt

from .airports import AirportDirectory

EARTH_RADIUS_KM = 6371.0
CRUISE_KMH = 850.0
GROUND_OVERHEAD_HOURS = 0.7          # taxi, climb, descent
CONNECTION_HOURS = 1.5               # layover added to one-stop totals

# Major connecting hubs (all present in the OurAirports extract) and a
# plausible carrier for itineraries connecting through them.
HUB_CARRIERS = {
    "ATL": "Delta Air Lines", "DFW": "American Airlines",
    "ORD": "United Airlines", "MIA": "American Airlines",
    "IAH": "United Airlines", "JFK": "Delta Air Lines",
    "LAX": "United Airlines", "SFO": "United Airlines",
    "SEA": "Alaska Airlines", "DEN": "United Airlines",
    "BOS": "Delta Air Lines",
    "YYZ": "Air Canada", "MEX": "Aeroméxico",
    "GRU": "LATAM Airlines", "GIG": "LATAM Airlines",
    "EZE": "Aerolíneas Argentinas", "LIM": "LATAM Airlines",
    "BOG": "Avianca", "PTY": "Copa Airlines", "SCL": "LATAM Airlines",
    "LHR": "British Airways", "CDG": "Air France",
    "FRA": "Lufthansa", "MUC": "Lufthansa", "AMS": "KLM", "MAD": "Iberia",
    "ZRH": "Swiss International", "VIE": "Austrian Airlines",
    "DUB": "Aer Lingus", "ARN": "SAS", "HEL": "Finnair",
    "IST": "Turkish Airlines", "DXB": "Emirates", "DOH": "Qatar Airways",
    "AUH": "Etihad Airways", "CAI": "EgyptAir", "NBO": "Kenya Airways",
    "LOS": "Air Peace", "JNB": "South African Airways",
    "ADD": "Ethiopian Airlines",
    "SIN": "Singapore Airlines", "HKG": "Cathay Pacific",
    "NRT": "All Nippon Airways", "HND": "All Nippon Airways",
    "ICN": "Korean Air", "PEK": "Air China", "PVG": "China Eastern",
    "BKK": "Thai Airways", "KUL": "Malaysia Airlines",
    "CGK": "Garuda Indonesia", "MNL": "Philippine Airlines",
    "TPE": "EVA Air", "DEL": "Air India", "BOM": "Air India",
    "SYD": "Qantas", "MEL": "Qantas", "AKL": "Air New Zealand",
}

# Fare model: USD one-way. Calibrated so e.g. LAX-GRU (~9,900 km) economy
# lands near USD 940 and LAX-MIA (~3,760 km) near USD 390.
ECONOMY_BASE_USD = 50.0
ECONOMY_PER_KM_USD = 0.09
BUSINESS_MULTIPLIER = 3.2
ONE_STOP_DISCOUNT = 0.88


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(a))


def _duration_hours(distance_km: float) -> float:
    return round(distance_km / CRUISE_KMH + GROUND_OVERHEAD_HOURS, 1)


def _price(distance_km: float, cabin: str, one_stop: bool) -> float:
    fare = ECONOMY_BASE_USD + ECONOMY_PER_KM_USD * distance_km
    if cabin == "business":
        fare *= BUSINESS_MULTIPLIER
    if one_stop:
        fare *= ONE_STOP_DISCOUNT
    return round(fare, 2)


def _flight_number(carrier: str, origin: str, dest: str) -> str:
    """Deterministic pseudo flight number (stable across runs)."""
    prefix = "".join(w[0] for w in carrier.split()[:2]).upper()
    number = (sum(ord(c) for c in origin + dest) % 900) + 100
    return f"{prefix}{number}"


class FlightMarket:
    def __init__(self, directory: AirportDirectory) -> None:
        self.directory = directory

    def _distance(self, a: dict, b: dict) -> float:
        return haversine_km(a["lat"], a["lon"], b["lat"], b["lon"])

    def _direct_option(self, origin: dict, dest: dict) -> dict:
        dist = self._distance(origin, dest)
        carrier = HUB_CARRIERS.get(dest["iata"]) or HUB_CARRIERS.get(origin["iata"]) \
            or "Star Global Airways"
        return {
            "option_id": f"{origin['iata']}{dest['iata']}-D",
            "carrier": carrier,
            "segments": [{
                "from": origin["iata"], "to": dest["iata"],
                "duration_hours": _duration_hours(dist),
                "flight": _flight_number(carrier, origin["iata"], dest["iata"]),
            }],
            "fares": {
                "economy": _price(dist, "economy", one_stop=False),
                "business": _price(dist, "business", one_stop=False),
            },
            "currency": "USD",
        }

    def _best_hub(self, origin: dict, dest: dict) -> dict | None:
        direct = self._distance(origin, dest)
        best, best_total = None, None
        for hub_iata in HUB_CARRIERS:
            hub = self.directory.get(hub_iata)
            if hub is None or hub_iata in (origin["iata"], dest["iata"]):
                continue
            leg1, leg2 = self._distance(origin, hub), self._distance(hub, dest)
            if min(leg1, leg2) < 300:
                continue
            total = leg1 + leg2
            if total / direct > 1.35:   # unreasonable detour
                continue
            if best_total is None or total < best_total:
                best, best_total = hub, total
        return best

    def _one_stop_option(self, origin: dict, dest: dict) -> dict | None:
        hub = self._best_hub(origin, dest)
        if hub is None:
            return None
        carrier = HUB_CARRIERS[hub["iata"]]
        leg1, leg2 = self._distance(origin, hub), self._distance(hub, dest)
        return {
            "option_id": f"{origin['iata']}{dest['iata']}-1S",
            "carrier": carrier,
            "segments": [
                {"from": origin["iata"], "to": hub["iata"],
                 "duration_hours": _duration_hours(leg1),
                 "flight": _flight_number(carrier, origin["iata"], hub["iata"])},
                {"from": hub["iata"], "to": dest["iata"],
                 "duration_hours": _duration_hours(leg2),
                 "flight": _flight_number(carrier, hub["iata"], dest["iata"])},
            ],
            "fares": {
                "economy": _price(leg1 + leg2, "economy", one_stop=True),
                "business": _price(leg1 + leg2, "business", one_stop=True),
            },
            "currency": "USD",
        }

    def fare_search(self, route: str, cabin: str | None = None) -> list[dict]:
        """Options for 'AAA-BBB', cheapest-first by the requested cabin."""
        origin_iata, dest_iata = route.split("-")
        origin, dest = self.directory.get(origin_iata), self.directory.get(dest_iata)
        if origin is None or dest is None:
            return []
        options = [self._direct_option(origin, dest)]
        one_stop = self._one_stop_option(origin, dest)
        if one_stop:
            options.append(one_stop)
        key = cabin or "economy"
        options.sort(key=lambda opt: opt["fares"][key])
        return options
