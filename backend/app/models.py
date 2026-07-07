"""Core domain models for the plan -> retrieve -> check -> replan loop."""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field


class TripIntent(BaseModel):
    """Structured form of the employee's natural-language request."""

    traveler_name: str
    traveler_nationality: str  # ISO country code, e.g. "US"
    origin_airport: str        # IATA, e.g. "LAX"
    destination_city: str      # e.g. "São Paulo"
    destination_airport: str   # e.g. "GRU"
    destination_country: str   # ISO, e.g. "BR"
    purpose: str
    depart_date: date
    return_date: date
    booking_date: date         # "today" for advance-booking checks
    cabin_preference: Literal["economy", "business"] = "business"


class FlightSegment(BaseModel):
    origin: str
    destination: str
    duration_hours: float
    flight_number: str
    cabin: Literal["economy", "business"]


class FlightBooking(BaseModel):
    option_id: str
    carrier: str
    route: str                 # e.g. "LAX-GRU"
    segments: list[FlightSegment]
    fare_usd: float
    negotiated_contract: Optional[str] = None


class HotelBooking(BaseModel):
    option_id: str
    property: str
    city: str
    nightly_rate_usd: float
    nights: int
    negotiated: bool
    negotiated_contract: Optional[str] = None
    modeled: bool = False  # True when the rate is model-derived, not sourced


class Itinerary(BaseModel):
    revision: int = 0
    outbound: FlightBooking
    inbound: FlightBooking
    hotel: HotelBooking
    per_diem_region: str = "Latin America"
    per_diem_daily_usd: float = 60.0

    @property
    def total_air_usd(self) -> float:
        return self.outbound.fare_usd + self.inbound.fare_usd

    @property
    def total_hotel_usd(self) -> float:
        return self.hotel.nightly_rate_usd * self.hotel.nights


class PolicyClause(BaseModel):
    clause_id: str             # e.g. "T&E-2.2"
    title: str
    text: str


class Conflict(BaseModel):
    code: str                  # machine-readable, e.g. "CABIN_CLASS_SEGMENT"
    clause_id: str             # policy clause the conflict is grounded in
    severity: Literal["blocking", "needs_approval", "advisory"]
    message: str
    # Hint the replanner uses to fix the itinerary deterministically.
    fix_hint: dict = Field(default_factory=dict)


class VisaStatus(BaseModel):
    requirement: str           # visa_free | evisa | eta | visa_required | unknown
    allowed_stay_days: Optional[int] = None
    processing_days: Optional[int] = None
    notes: str = ""
    source: str = ""


class AdvisoryStatus(BaseModel):
    level: int
    level_name: str
    summary: str
    regional_cautions: list[str] = Field(default_factory=list)
    emergency_contacts: dict[str, str] = Field(default_factory=dict)
    source: str = ""


class LoopResult(BaseModel):
    state: Literal["APPROVED", "NEEDS_HUMAN_REVIEW"]
    iterations: int
    itinerary: Itinerary
    open_conflicts: list[Conflict] = Field(default_factory=list)
    visa: VisaStatus
    advisory: AdvisoryStatus
    cited_clauses: list[PolicyClause] = Field(default_factory=list)
