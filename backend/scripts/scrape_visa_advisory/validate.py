"""Stage 3: validate normalized rows before they reach the agent's data files.

Raises ValueError with a specific message on structural problems; returns a
warnings list for soft issues (e.g. unknown requirements kept for review).
"""

from __future__ import annotations

VALID_REQUIREMENTS = {
    "visa_free", "evisa", "eta", "visa_on_arrival", "visa_required",
    "admission_refused", "unknown",
}


def validate_advisories(rows: list[dict]) -> list[str]:
    warnings: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for field in ("country", "level", "level_name", "summary", "source", "as_of"):
            if row.get(field) in (None, ""):
                raise ValueError(f"advisory row missing {field!r}: {row}")
        if not (1 <= row["level"] <= 4):
            raise ValueError(f"advisory level out of range 1-4: {row}")
        if len(row["country"]) != 2:
            raise ValueError(f"advisory country is not ISO alpha-2: {row}")
        if row["country"] in seen:
            raise ValueError(f"duplicate advisory for {row['country']}")
        seen.add(row["country"])
    if len(rows) < 150:
        warnings.append(
            f"only {len(rows)} advisories — State Dept feed usually has ~200+; "
            "source may be incomplete")
    return warnings


def validate_visa_rules(rows: list[dict]) -> list[str]:
    warnings: list[str] = []
    seen: set[tuple[str, str]] = set()
    unknown = 0
    for row in rows:
        for field in ("nationality", "destination_country", "requirement",
                      "source", "as_of"):
            if row.get(field) in (None, ""):
                raise ValueError(f"visa row missing {field!r}: {row}")
        if row["requirement"] not in VALID_REQUIREMENTS:
            raise ValueError(
                f"requirement {row['requirement']!r} outside controlled vocabulary: {row}")
        key = (row["nationality"], row["destination_country"])
        if key in seen:
            raise ValueError(f"duplicate visa rule for {key}")
        seen.add(key)
        if row["requirement"] == "unknown":
            unknown += 1
    if unknown:
        warnings.append(f"{unknown} visa row(s) have requirement='unknown' — "
                        "review the unmapped-wording report")
    if len(rows) < 100:
        warnings.append(f"only {len(rows)} visa rows — the Wikipedia table "
                        "usually covers ~190 destinations")
    return warnings
