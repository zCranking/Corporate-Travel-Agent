"""FastAPI server: intake form -> agent loop -> itinerary/memo/brief + trace.

Run (from backend/):
    python -m uvicorn server:app --port 8000
then open http://localhost:8000

Works with or without ANTHROPIC_API_KEY — see README.md ("Two ways to run").
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.intent_parser import IntentParseError, parse_intent
from app.llm import MODEL, have_key
from app.memo import build_approval_memo, build_duty_of_care_brief
from app.orchestrator import RouteNotServedError, run_loop
from app.tools import (
    AirportDirectory,
    FlightMarket,
    FxService,
    HotelMarket,
    PolicyStore,
    RatesStore,
    VisaAdvisoryStore,
)
from app.trace import Trace

BACKEND = Path(__file__).parent
SEED = BACKEND / "seed_data"
FRONTEND = BACKEND.parent / "frontend" / "index.html"

app = FastAPI(title="Corporate Travel Agent")

# Read-only stores; load once at startup.
policy = PolicyStore(SEED / "policy.md")
rates = RatesStore(SEED / "negotiated_rates.json")
visa_advisory = VisaAdvisoryStore(SEED / "visa_rules.json", SEED / "advisories.json")
airports = AirportDirectory(BACKEND / "data" / "airports.json")
flights = FlightMarket(airports)
hotels = HotelMarket(rates)
fx = FxService(BACKEND / "data" / "fx_cache.json")


class PlanRequest(BaseModel):
    message: str
    traveler_name: str = "Alex Rivera"
    nationality: str = "US"
    origin_airport: str = "LAX"


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "mode": "claude" if have_key() else "local",
        "model": MODEL if have_key() else None,
        "airports_loaded": len(airports.airports),
        "fx_live": fx.is_live,
    }


@app.post("/api/plan")
def plan(req: PlanRequest) -> dict:
    try:
        intent, intent_source = parse_intent(
            req.message, req.traveler_name, req.nationality,
            req.origin_airport, date.today(), airports)
    except IntentParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    trace = Trace()
    try:
        result = run_loop(intent, policy, rates, visa_advisory,
                          flights, hotels, fx, trace)
    except RouteNotServedError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    local_ccy = fx.currency_for_country(intent.destination_country)
    fx_rate = fx.rate(local_ccy)
    total_usd = result.itinerary.total_air_usd + result.itinerary.total_hotel_usd

    return {
        "intent": intent.model_dump(mode="json"),
        "intent_source": intent_source,
        "mode": "claude" if have_key() else "local",
        "state": result.state,
        "iterations": result.iterations,
        "itinerary": result.itinerary.model_dump(mode="json"),
        "totals": {
            "usd": round(total_usd, 2),
            "local_currency": local_ccy,
            "local_amount": round(total_usd * fx_rate, 2) if fx_rate else None,
            "fx_rate": fx_rate,
            "fx_live": fx.is_live,
        },
        "open_conflicts": [c.model_dump() for c in result.open_conflicts],
        "visa": result.visa.model_dump(),
        "advisory": result.advisory.model_dump(),
        "approval_memo": build_approval_memo(intent, result, local_ccy, fx_rate),
        "duty_of_care": build_duty_of_care_brief(intent, result),
        "trace": [
            {"iteration": e.iteration, "kind": e.kind, "name": e.name,
             "detail": e.detail}
            for e in trace.events
        ],
    }
