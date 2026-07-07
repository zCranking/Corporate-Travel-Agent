"""Run the full visa/advisory pipeline: fetch -> normalize -> validate -> store.

Usage (from this directory):
    python run.py                # US nationality, cached fetches when fresh
    python run.py --force        # re-fetch even if fixtures are fresh
    python run.py --nationality GB
"""

from __future__ import annotations

import argparse
import sys

sys.stdout.reconfigure(encoding="utf-8")

from fetch_advisories import fetch_advisories
from scrape_visa_wiki import PAGE_BY_NATIONALITY, fetch_visa_page_html
from normalize import normalize_advisories, normalize_visa_rules
from validate import validate_advisories, validate_visa_rules
from store import store_advisories, store_visa_rules


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--nationality", default="US",
                        choices=sorted(PAGE_BY_NATIONALITY))
    parser.add_argument("--force", action="store_true",
                        help="ignore fixture cache and re-fetch")
    args = parser.parse_args()

    print("== advisories ==")
    raw_adv = fetch_advisories(force=args.force)
    adv_rows, adv_unmapped = normalize_advisories(raw_adv)
    adv_warnings = validate_advisories(adv_rows)
    store_advisories(adv_rows)

    print("\n== visa rules ==")
    html = fetch_visa_page_html(args.nationality, force=args.force)
    visa_rows, visa_unmapped = normalize_visa_rules(
        html, args.nationality, PAGE_BY_NATIONALITY[args.nationality])
    visa_warnings = validate_visa_rules(visa_rows)
    store_visa_rules(visa_rows)

    print("\n== report ==")
    print(f"advisories: {len(adv_rows)} rows, {len(adv_unmapped)} unmapped")
    print(f"visa rules: {len(visa_rows)} rows, {len(visa_unmapped)} unmapped")
    for issue in adv_unmapped + visa_unmapped:
        print(f"  unmapped: {issue}")
    for warning in adv_warnings + visa_warnings:
        print(f"  warning: {warning}")


if __name__ == "__main__":
    main()
