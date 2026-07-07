"""Visa requirement + travel advisory lookup.

Phase 1 stub reads seed JSON. Phase 3 replaces the backing data with the
user-built scraping pipeline (see SCRAPING_GUIDE.md) writing to the same
schema — this interface does not change.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..models import AdvisoryStatus, VisaStatus


class VisaAdvisoryStore:
    def __init__(self, visa_path: Path, advisories_path: Path) -> None:
        self._visa = json.loads(visa_path.read_text(encoding="utf-8"))["rules"]
        self._advisories = json.loads(advisories_path.read_text(encoding="utf-8"))["advisories"]

    def visa_requirements(self, nationality: str, destination_country: str) -> VisaStatus:
        for rule in self._visa:
            if (
                rule["nationality"] == nationality
                and rule["destination_country"] == destination_country
            ):
                return VisaStatus(
                    requirement=rule["requirement"],
                    allowed_stay_days=rule.get("allowed_stay_days"),
                    processing_days=rule.get("processing_days"),
                    notes=rule.get("notes", ""),
                    source=rule.get("source", ""),
                )
        return VisaStatus(
            requirement="unknown",
            notes="No rule on file — traveler must confirm with the consulate before booking.",
            source="none",
        )

    def travel_advisory(self, destination_country: str) -> AdvisoryStatus:
        for adv in self._advisories:
            if adv["country"] == destination_country:
                return AdvisoryStatus(
                    level=adv["level"],
                    level_name=adv["level_name"],
                    summary=adv["summary"],
                    regional_cautions=adv.get("regional_cautions", []),
                    emergency_contacts=adv.get("emergency_contacts", {}),
                    source=adv.get("source", ""),
                )
        return AdvisoryStatus(
            level=0,
            level_name="Unknown",
            summary="No advisory on file — treat as unknown and confirm manually.",
            source="none",
        )
