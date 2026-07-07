"""End-to-end CLI demo of the plan -> retrieve -> check -> replan loop.

Usage (from the backend/ directory):
    python run_demo.py
    python run_demo.py --message "I need to be in Tokyo for a vendor audit, Nov 10-14"
    python run_demo.py --nationality IN --origin DEL --message "Client workshop in London, Sep 2-4"

Without ANTHROPIC_API_KEY everything runs locally (deterministic parser,
template memo summary, no LLM review tier). With a key set, Claude
(claude-sonnet-5) parses the message, reviews the final itinerary, and writes
the executive summary.

Outputs: trace summary to stdout; out/trace.json, out/approval_memo.md,
out/duty_of_care.md.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

from app.intent_parser import IntentParseError, parse_intent
from app.llm import MODEL, have_key
from app.memo import build_approval_memo, build_duty_of_care_brief
from app.orchestrator import run_loop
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
OUT = BACKEND / "out"

DEFAULT_MESSAGE = "I need to be in São Paulo for the client QBR, Mar 3-5."


def main() -> None:
    parser = argparse.ArgumentParser(description="Corporate Travel Agent demo")
    parser.add_argument("--message", default=DEFAULT_MESSAGE,
                        help="The employee's natural-language trip request")
    parser.add_argument("--traveler", default="Alex Rivera")
    parser.add_argument("--nationality", default="US", choices=["US", "GB", "IN"])
    parser.add_argument("--origin", default="LAX", help="Origin IATA code")
    args = parser.parse_args()

    print(f"Intent: {args.message!r}")
    print(f"Mode: {'claude (' + MODEL + ')' if have_key() else 'local (no ANTHROPIC_API_KEY)'}")

    policy = PolicyStore(SEED / "policy.md")
    rates = RatesStore(SEED / "negotiated_rates.json")
    visa_advisory = VisaAdvisoryStore(SEED / "visa_rules.json", SEED / "advisories.json")
    airports = AirportDirectory(BACKEND / "data" / "airports.json")
    flights = FlightMarket(airports)
    hotels = HotelMarket(rates)
    fx = FxService(BACKEND / "data" / "fx_cache.json")

    try:
        intent, source = parse_intent(
            args.message, args.traveler, args.nationality, args.origin,
            date.today(), airports)
    except IntentParseError as exc:
        print(f"\nCould not parse the request: {exc}")
        sys.exit(1)

    print(f"Parsed intent ({source}): {intent.origin_airport} -> "
          f"{intent.destination_airport} ({intent.destination_city}, "
          f"{intent.destination_country}), {intent.depart_date} to "
          f"{intent.return_date}, cabin pref: {intent.cabin_preference}")

    trace = Trace()
    result = run_loop(intent, policy, rates, visa_advisory,
                      flights, hotels, fx, trace)

    print("\n================ TRACE ================")
    trace.print_summary()

    print("\n================ RESULT ================")
    print(f"State: {result.state} after {result.iterations} iteration(s)")
    it = result.itinerary
    print(f"Outbound: {it.outbound.carrier} "
          + " / ".join(f"{s.origin}->{s.destination} ({s.cabin})" for s in it.outbound.segments)
          + f" — USD {it.outbound.fare_usd:,.2f}")
    print(f"Return:   {it.inbound.carrier} "
          + " / ".join(f"{s.origin}->{s.destination} ({s.cabin})" for s in it.inbound.segments)
          + f" — USD {it.inbound.fare_usd:,.2f}")
    print(f"Hotel:    {it.hotel.property} — USD {it.hotel.nightly_rate_usd:,.0f}/night "
          f"x {it.hotel.nights} night(s)")
    local_ccy = fx.currency_for_country(intent.destination_country)
    rate = fx.rate(local_ccy)
    total = it.total_air_usd + it.total_hotel_usd
    print(f"Total:    USD {total:,.2f}"
          + (f" (≈ {local_ccy} {total * rate:,.0f}, "
             f"{'live' if fx.is_live else 'cached'} FX)"
             if rate and local_ccy != 'USD' else ""))
    if result.open_conflicts:
        print("Open items:")
        for c in result.open_conflicts:
            print(f"  - [{c.severity}] [{c.clause_id}] {c.message}")

    OUT.mkdir(exist_ok=True)
    (OUT / "trace.json").write_text(trace.to_json(), encoding="utf-8")
    (OUT / "approval_memo.md").write_text(
        build_approval_memo(intent, result, local_ccy, rate), encoding="utf-8")
    (OUT / "duty_of_care.md").write_text(
        build_duty_of_care_brief(intent, result), encoding="utf-8")
    print(f"\nWrote {OUT / 'trace.json'}")
    print(f"Wrote {OUT / 'approval_memo.md'}")
    print(f"Wrote {OUT / 'duty_of_care.md'}")


if __name__ == "__main__":
    main()
