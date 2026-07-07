import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

BACKEND = Path(__file__).parents[1]
sys.path.insert(0, str(BACKEND))

from app.models import TripIntent                       # noqa: E402
from app.tools import (                                 # noqa: E402
    AirportDirectory,
    FlightMarket,
    FxService,
    HotelMarket,
    PolicyStore,
    RatesStore,
    VisaAdvisoryStore,
)


@pytest.fixture(scope="session")
def seed():
    return BACKEND / "seed_data"


@pytest.fixture(scope="session")
def policy(seed):
    return PolicyStore(seed / "policy.md")


@pytest.fixture(scope="session")
def rates(seed):
    return RatesStore(seed / "negotiated_rates.json")


@pytest.fixture(scope="session")
def visa_advisory(seed):
    return VisaAdvisoryStore(seed / "visa_rules.json", seed / "advisories.json")


@pytest.fixture(scope="session")
def airports():
    return AirportDirectory(BACKEND / "data" / "airports.json")


@pytest.fixture(scope="session")
def flights(airports):
    return FlightMarket(airports)


@pytest.fixture(scope="session")
def hotels(rates):
    return HotelMarket(rates)


@pytest.fixture(scope="session")
def fx():
    return FxService(BACKEND / "data" / "fx_cache.json")


@pytest.fixture
def sao_paulo_intent():
    today = date.today()
    return TripIntent(
        traveler_name="Test Traveler",
        traveler_nationality="US",
        origin_airport="LAX",
        destination_city="São Paulo",
        destination_airport="GRU",
        destination_country="BR",
        purpose="Client QBR",
        depart_date=today + timedelta(days=60),
        return_date=today + timedelta(days=62),
        booking_date=today,
        cabin_preference="business",
    )
