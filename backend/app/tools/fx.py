"""Live FX rates — open.er-api.com primary (160+ currencies, keyless),
frankfurter.dev fallback (ECB), last-good disk cache behind both so the
agent still runs offline.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import requests

CACHE_TTL_HOURS = 12
USER_AGENT = "CorporateTravelAgent-demo/0.1 (educational project)"

# Destination country -> local currency (common business destinations;
# anything unlisted falls back to USD).
CURRENCY_BY_COUNTRY = {
    "US": "USD", "CA": "CAD", "MX": "MXN", "BR": "BRL", "AR": "ARS",
    "CL": "CLP", "CO": "COP", "PE": "PEN", "GB": "GBP", "CH": "CHF",
    "NO": "NOK", "SE": "SEK", "DK": "DKK", "PL": "PLN", "CZ": "CZK",
    "HU": "HUF", "TR": "TRY", "JP": "JPY", "CN": "CNY", "KR": "KRW",
    "IN": "INR", "SG": "SGD", "MY": "MYR", "TH": "THB", "VN": "VND",
    "PH": "PHP", "ID": "IDR", "AU": "AUD", "NZ": "NZD", "HK": "HKD",
    "TW": "TWD", "AE": "AED", "SA": "SAR", "QA": "QAR", "IL": "ILS",
    "EG": "EGP", "ZA": "ZAR", "NG": "NGN", "KE": "KES",
    # Eurozone
    "AT": "EUR", "BE": "EUR", "DE": "EUR", "ES": "EUR", "FI": "EUR",
    "FR": "EUR", "GR": "EUR", "IE": "EUR", "IT": "EUR", "LU": "EUR",
    "NL": "EUR", "PT": "EUR", "SK": "EUR", "SI": "EUR", "EE": "EUR",
    "LV": "EUR", "LT": "EUR", "CY": "EUR", "MT": "EUR", "HR": "EUR",
}


class FxService:
    def __init__(self, cache_path: Path) -> None:
        self.cache_path = cache_path
        self._rates: dict[str, float] | None = None
        self._live = False

    @staticmethod
    def currency_for_country(country_iso: str) -> str:
        return CURRENCY_BY_COUNTRY.get(country_iso, "USD")

    def _load(self) -> None:
        if self._rates is not None:
            return
        # fresh disk cache?
        if self.cache_path.exists():
            cached = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if time.time() - cached["fetched_at"] < CACHE_TTL_HOURS * 3600:
                self._rates = cached["rates"]
                self._live = True  # recent enough to treat as live
                return
        for fetch in (self._fetch_erapi, self._fetch_frankfurter):
            try:
                self._rates = fetch()
                self._live = True
                self.cache_path.parent.mkdir(exist_ok=True)
                self.cache_path.write_text(json.dumps(
                    {"fetched_at": time.time(), "rates": self._rates}),
                    encoding="utf-8")
                return
            except Exception:
                continue
        # stale cache beats nothing
        if self.cache_path.exists():
            self._rates = json.loads(
                self.cache_path.read_text(encoding="utf-8"))["rates"]
            self._live = False
            return
        self._rates = {"USD": 1.0}
        self._live = False

    @staticmethod
    def _fetch_erapi() -> dict[str, float]:
        resp = requests.get("https://open.er-api.com/v6/latest/USD",
                            timeout=15, headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("result") != "success":
            raise RuntimeError("er-api returned non-success")
        return payload["rates"]

    @staticmethod
    def _fetch_frankfurter() -> dict[str, float]:
        resp = requests.get("https://api.frankfurter.dev/v1/latest?base=USD",
                            timeout=15, headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        rates = resp.json()["rates"]
        rates["USD"] = 1.0
        return rates

    def rate(self, currency: str) -> float | None:
        """USD -> currency. None when the currency isn't available."""
        self._load()
        return self._rates.get(currency)

    @property
    def is_live(self) -> bool:
        self._load()
        return self._live
