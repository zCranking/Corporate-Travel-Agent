"""Natural-language trip-intent parsing.

Two implementations behind one function:
- **Claude** (`ANTHROPIC_API_KEY` set): tool-forced extraction, then the
  destination is resolved against the real airport directory (the model
  proposes, the dataset disposes — an unknown airport can't slip through).
- **Local** (no key): deterministic parser — destination city found by
  scanning the message against the airport directory's real city names
  (accent-insensitive), dates from common patterns ("Mar 3-5",
  "March 3 to 7", "2027-03-03 to 2027-03-05", "3/3-3/5").

Both return the same TripIntent; `source` in the result says which ran.
"""

from __future__ import annotations

import os
import re
from datetime import date

from .models import TripIntent
from .tools.airports import AirportDirectory

MODEL = os.environ.get("TRAVEL_AGENT_MODEL", "claude-sonnet-5")

_MONTHS = {m.lower(): i + 1 for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"])}
_MONTHS.update({m[:3].lower(): i for m, i in
                [(k.capitalize(), v) for k, v in _MONTHS.items()]})


class IntentParseError(ValueError):
    """Raised when the local parser can't extract a destination or dates."""


# ---------------------------------------------------------------- local mode

def _next_occurrence(month: int, day: int, today: date) -> date:
    candidate = date(today.year, month, day)
    return candidate if candidate > today else date(today.year + 1, month, day)


def _parse_dates(message: str, today: date) -> tuple[date, date] | None:
    text = message.lower()

    # ISO range: 2027-03-03 to/– 2027-03-05
    m = re.search(r"(\d{4}-\d{2}-\d{2})\s*(?:to|through|–|-)\s*(\d{4}-\d{2}-\d{2})", text)
    if m:
        return date.fromisoformat(m.group(1)), date.fromisoformat(m.group(2))

    # "Mar 3-5", "March 3 - 5", "Mar 3 to Mar 5", "March 3 to April 2"
    month_pattern = "|".join(sorted(_MONTHS, key=len, reverse=True))
    m = re.search(
        rf"({month_pattern})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?"
        rf"\s*(?:-|–|to|through)\s*(?:({month_pattern})\.?\s+)?(\d{{1,2}})(?:st|nd|rd|th)?",
        text)
    if m:
        month1 = _MONTHS[m.group(1)]
        day1 = int(m.group(2))
        month2 = _MONTHS[m.group(3)] if m.group(3) else month1
        day2 = int(m.group(4))
        depart = _next_occurrence(month1, day1, today)
        ret = date(depart.year, month2, day2)
        if ret < depart:
            ret = date(depart.year + 1, month2, day2)
        return depart, ret

    # numeric: 3/3-3/5 or 3/3 to 3/5
    m = re.search(r"(\d{1,2})/(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})/(\d{1,2})", text)
    if m:
        depart = _next_occurrence(int(m.group(1)), int(m.group(2)), today)
        ret = date(depart.year, int(m.group(3)), int(m.group(4)))
        if ret < depart:
            ret = date(depart.year + 1, int(m.group(3)), int(m.group(4)))
        return depart, ret

    return None


def _parse_local(
    message: str, traveler_name: str, nationality: str,
    origin_airport: str, booking_date: date, directory: AirportDirectory,
) -> TripIntent:
    origin = directory.get(origin_airport)
    if origin is None:
        raise IntentParseError(
            f"Unknown origin airport {origin_airport!r} — use an IATA code "
            f"like LAX, JFK, or LHR.")

    # An explicit IATA code in the message wins ("... to GRU next week")
    dest = None
    for token in re.findall(r"\b[A-Z]{3}\b", message):
        if token != origin_airport and directory.get(token):
            dest = directory.get(token)
            break
    if dest is None:
        dest = directory.find_city_in_text(message, exclude_iatas={origin["iata"]})
    if dest is None or dest["iata"] == origin["iata"]:
        raise IntentParseError(
            "Couldn't find a destination city in the request. Name a city "
            "with a scheduled-service airport (e.g. 'São Paulo', 'London', "
            "'Tokyo') or give an IATA code.")

    dates = _parse_dates(message, booking_date)
    if dates is None:
        raise IntentParseError(
            "Couldn't find travel dates. Use a form like 'Mar 3-5', "
            "'March 3 to 7', or '2027-03-03 to 2027-03-05'.")
    depart, ret = dates

    cabin = "economy" if re.search(r"\beconomy\b", message.lower()) else "business"
    return TripIntent(
        traveler_name=traveler_name,
        traveler_nationality=nationality,
        origin_airport=origin["iata"],
        destination_city=dest["city"],
        destination_airport=dest["iata"],
        destination_country=dest["country"],
        purpose=message.strip()[:140],
        depart_date=depart,
        return_date=ret,
        booking_date=booking_date,
        cabin_preference=cabin,
    )


# --------------------------------------------------------------- claude mode

_INTENT_TOOL = {
    "name": "record_trip_intent",
    "description": "Record the structured trip request extracted from the employee's message.",
    "input_schema": {
        "type": "object",
        "properties": {
            "destination_city": {"type": "string", "description": "Destination city name"},
            "destination_airport": {"type": "string", "description": "Main IATA airport for the destination"},
            "purpose": {"type": "string", "description": "Business purpose, short"},
            "depart_date": {"type": "string", "description": "YYYY-MM-DD"},
            "return_date": {"type": "string", "description": "YYYY-MM-DD"},
            "cabin_preference": {"type": "string", "enum": ["economy", "business"]},
        },
        "required": ["destination_city", "destination_airport", "purpose",
                     "depart_date", "return_date"],
    },
}


def _parse_claude(
    message: str, traveler_name: str, nationality: str,
    origin_airport: str, booking_date: date, directory: AirportDirectory,
) -> TripIntent:
    import anthropic

    client = anthropic.Anthropic()
    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=(
            "You extract structured corporate-travel requests. Today's date is "
            f"{booking_date.isoformat()}. The traveler departs from {origin_airport}. "
            "If the request omits the year, choose the next future occurrence "
            "of the stated dates. Always call the tool."
        ),
        tools=[_INTENT_TOOL],
        tool_choice={"type": "tool", "name": "record_trip_intent"},
        messages=[{"role": "user", "content": message}],
    )
    data = dict(next(b for b in response.content if b.type == "tool_use").input)

    # Ground the model's answer in the real airport directory.
    dest = directory.get(data.get("destination_airport", "")) \
        or directory.resolve_city(data["destination_city"])
    if dest is None:
        raise IntentParseError(
            f"Destination {data.get('destination_city')!r} doesn't resolve to "
            f"a scheduled-service airport in the directory.")

    return TripIntent(
        traveler_name=traveler_name,
        traveler_nationality=nationality,
        origin_airport=origin_airport,
        destination_city=dest["city"],
        destination_airport=dest["iata"],
        destination_country=dest["country"],
        purpose=data.get("purpose", message[:140]),
        depart_date=data["depart_date"],
        return_date=data["return_date"],
        booking_date=booking_date,
        cabin_preference=data.get("cabin_preference", "business"),
    )


# ----------------------------------------------------------------- dispatch

def parse_intent(
    message: str, traveler_name: str, nationality: str,
    origin_airport: str, booking_date: date, directory: AirportDirectory,
) -> tuple[TripIntent, str]:
    """Returns (intent, source) where source is 'claude' or 'local'."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return _parse_claude(message, traveler_name, nationality,
                             origin_airport.upper(), booking_date, directory), "claude"
    return _parse_local(message, traveler_name, nationality,
                        origin_airport.upper(), booking_date, directory), "local"
