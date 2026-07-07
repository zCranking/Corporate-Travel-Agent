"""Constants derived from the T&E policy corpus (seed_data/policy.md).

Shared by the conflict engine (checks), the hotel tool (rate-cap-relative
market modeling), and the orchestrator (per-diem assignment) so the numbers
can never drift apart between checking and planning.
"""

from __future__ import annotations

# T&E-2.2
BUSINESS_CLASS_MIN_HOURS = 8.0
# T&E-1.1
ADVANCE_BOOKING_DAYS = 14
# T&E-5.1
ADVISORY_APPROVAL_LEVEL = 3

# T&E-3.1 — city rate caps (USD/night, room only)
TIER_A_CITIES = {"New York", "London", "Tokyo", "San Francisco"}
TIER_B_CITIES = {"São Paulo", "Chicago", "Berlin", "Singapore"}
TIER_A_CAP_USD = 450
TIER_B_CAP_USD = 300
DEFAULT_RATE_CAP_USD = 200


def hotel_rate_cap(city: str) -> int:
    if city in TIER_A_CITIES:
        return TIER_A_CAP_USD
    if city in TIER_B_CITIES:
        return TIER_B_CAP_USD
    return DEFAULT_RATE_CAP_USD


# T&E-4.1 — per-diem by region (USD/day)
PER_DIEM_BY_REGION = {
    "North America": 75,
    "Latin America": 60,
    "Europe": 80,
    "Asia-Pacific": 70,
    "Other regions": 65,
}

_NORTH_AMERICA = {"US", "CA"}
_EUROPE = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE", "GB", "CH", "NO", "IS", "RS", "BA", "AL", "MK", "ME",
    "UA", "MD", "XK",
}
_ASIA_PACIFIC = {
    "JP", "CN", "KR", "KP", "IN", "SG", "MY", "TH", "VN", "PH", "ID", "AU",
    "NZ", "HK", "TW", "MO", "KH", "LA", "MM", "BD", "LK", "NP", "BT", "MN",
    "BN", "FJ", "PG", "WS", "TO", "SB", "VU", "PK",
}
_LATIN_AMERICA = {
    "MX", "BR", "AR", "CL", "CO", "PE", "EC", "UY", "PY", "BO", "VE", "PA",
    "CR", "GT", "SV", "HN", "NI", "BZ", "DO", "CU", "JM", "TT", "BS", "BB",
    "HT", "GY", "SR", "GD", "LC", "VC", "KN", "AG", "DM", "AW", "CW", "SX",
    "BQ", "PR", "GP", "MQ",
}


def per_diem_region(country_iso: str) -> str:
    if country_iso in _NORTH_AMERICA:
        return "North America"
    if country_iso in _LATIN_AMERICA:
        return "Latin America"
    if country_iso in _EUROPE:
        return "Europe"
    if country_iso in _ASIA_PACIFIC:
        return "Asia-Pacific"
    return "Other regions"
