#!/usr/bin/env python3
"""
=============================================================
  BUSINESS DATA SCRAPER TOOL
  Grab phone numbers, names, addresses, and other business
  info from Google, Google Maps, JustDial, and more.
=============================================================

Usage:
    python main.py --query "restaurants" --location "Mumbai"
    python main.py --query "plumbers" --location "Delhi" --source all --format excel
    python main.py --query "hotels" --location "Bangalore" --pages 5 --source justdial
"""

import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

from config import (
    DEFAULT_FORMAT,
    DEFAULT_PAGES,
    MAX_RESULTS,
    OUTPUT_DIR,
    REQUEST_DELAY,
)
from scrapers.google_scraper import GoogleScraper
from scrapers.google_maps_scraper import GoogleMapsScraper
from scrapers.justdial_scraper import JustDialScraper
from utils.data_cleaner import clean_phone, clean_text
from utils.exporter import export_to_csv, export_to_excel, export_to_json


# ------------------------------------------------------------------ #
#  Logging
# ------------------------------------------------------------------ #

def setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )


# ------------------------------------------------------------------ #
#  Core scraping workflow
# ------------------------------------------------------------------ #

def scrape(
    query: str,
    location: str,
    sources: list[str],
    num_pages: int,
) -> list[dict]:
    """Run scrapers and return merged results."""
    all_results: list[dict] = []

    if "google" in sources or "all" in sources:
        g = GoogleScraper(delay=REQUEST_DELAY)
        results = g.search_businesses(query, location, num_pages)
        all_results.extend(results)

    if "googlemaps" in sources or "all" in sources:
        gm = GoogleMapsScraper(delay=REQUEST_DELAY)
        results = gm.search_businesses(query, location, num_pages)
        all_results.extend(results)

    if "justdial" in sources or "all" in sources:
        jd = JustDialScraper(delay=REQUEST_DELAY)
        results = jd.search_businesses(query, location, num_pages)
        all_results.extend(results)

    # Clean the data
    for item in all_results:
        item["name"] = clean_text(item.get("name", ""))
        item["phone"] = clean_phone(item.get("phone", ""))
        item["address"] = clean_text(item.get("address", ""))
        # Ensure all columns exist for consistent export
        item.setdefault("rating", "")
        item.setdefault("rating_count", "")
        item.setdefault("area", "")
        item.setdefault("city", "")
        item.setdefault("pincode", "")
        item.setdefault("timing", "")
        item.setdefault("is_open", "")
        item.setdefault("price_for_two", "")
        item.setdefault("category", "")
        item.setdefault("verified", "")
        item.setdefault("website", "")
        item.setdefault("google_maps_url", "")
        item.setdefault("services", "")
        item.setdefault("price_range", "")
        item.setdefault("source", "")
        # Remove internal keys
        item.pop("_docid", None)

    # Cap results (0 = unlimited)
    if MAX_RESULTS and len(all_results) > MAX_RESULTS:
        all_results = all_results[:MAX_RESULTS]

    return all_results


def save_results(
    data: list[dict],
    query: str,
    location: str,
    fmt: str,
) -> str:
    """Save results in the chosen format and return the file path."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"{query}_{location}_{timestamp}".replace(" ", "_")

    if fmt == "json":
        path = os.path.join(OUTPUT_DIR, f"{base}.json")
        return export_to_json(data, path)

    if fmt == "excel":
        path = os.path.join(OUTPUT_DIR, f"{base}.xlsx")
        return export_to_excel(data, path)

    # default: csv
    path = os.path.join(OUTPUT_DIR, f"{base}.csv")
    return export_to_csv(data, path)


# ------------------------------------------------------------------ #
#  Interactive mode (no CLI args)
# ------------------------------------------------------------------ #

def interactive_mode():
    """Prompt the user for inputs when no CLI arguments are given."""
    print("\n" + "=" * 55)
    print("   BUSINESS DATA SCRAPER TOOL")
    print("   Grab business info from Google, Google Maps & JustDial")
    print("=" * 55 + "\n")

    query = input("  What are you searching for? (e.g. restaurants, plumbers): ").strip()
    if not query:
        print("  Error: search query is required.")
        sys.exit(1)

    location = input("  City / Location (e.g. Mumbai, Delhi): ").strip()

    print("\n  Sources available: google, googlemaps, justdial, all")
    source = input("  Choose source [all]: ").strip().lower() or "all"

    pages_str = input("  Number of pages to scrape [10]: ").strip()
    pages = int(pages_str) if pages_str.isdigit() else DEFAULT_PAGES

    print("\n  Export format: csv, json, excel")
    fmt = input("  Choose format [csv]: ").strip().lower() or DEFAULT_FORMAT

    return query, location, [source], pages, fmt


# ------------------------------------------------------------------ #
#  CLI entry point
# ------------------------------------------------------------------ #

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape business data (phone, name, address) from Google, Google Maps & JustDial.",
    )
    parser.add_argument(
        "-q", "--query",
        help="Search query, e.g. 'restaurants', 'plumbers near me'",
    )
    parser.add_argument(
        "-l", "--location",
        default="",
        help="City or location, e.g. 'Mumbai', 'Delhi'",
    )
    parser.add_argument(
        "-s", "--source",
        nargs="+",
        default=["all"],
        choices=["google", "googlemaps", "justdial", "all"],
        help="Which platforms to scrape (default: all)",
    )
    parser.add_argument(
        "-p", "--pages",
        type=int,
        default=DEFAULT_PAGES,
        help=f"Number of pages per source (default: {DEFAULT_PAGES})",
    )
    parser.add_argument(
        "-f", "--format",
        default=DEFAULT_FORMAT,
        choices=["csv", "json", "excel"],
        help=f"Output format (default: {DEFAULT_FORMAT})",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable debug logging",
    )
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    # If --query not provided, go interactive
    if not args.query:
        query, location, sources, pages, fmt = interactive_mode()
        verbose = False
    else:
        query = args.query
        location = args.location
        sources = args.source
        pages = args.pages
        fmt = args.format
        verbose = args.verbose

    setup_logging(verbose)
    logger = logging.getLogger("main")

    print(f"\n  Searching '{query}' in '{location or 'all locations'}'...")
    print(f"  Sources : {', '.join(sources)}")
    print(f"  Pages   : {pages}")
    print(f"  Format  : {fmt}\n")

    # --- Scrape ---
    data = scrape(query, location, sources, pages)

    if not data:
        print("\n  No results found. Try a different query or location.\n")
        sys.exit(0)

    # --- Print summary ---
    print(f"\n  Found {len(data)} results!\n")
    print("  " + "-" * 90)
    print(f"  {'#':>3}  {'Name':<30}  {'Phone':<16}  {'Rating':>6}  {'Address':<25}")
    print("  " + "-" * 90)
    for i, item in enumerate(data[:15], 1):
        rating_str = item.get('rating', '')
        if item.get('rating_count'):
            rating_str += f" ({item['rating_count']})"
        print(f"  {i:>3}. {item.get('name', 'N/A')[:28]:<30}  "
              f"{item.get('phone', 'N/A'):<16}  "
              f"{rating_str:>6}  "
              f"{item.get('address', '')[:25]}")
    if len(data) > 15:
        print(f"\n  ... and {len(data) - 15} more results (see exported file)")
    print("  " + "-" * 90)

    # --- Save ---
    filepath = save_results(data, query, location, fmt)
    if filepath:
        print(f"\n  Data saved to: {filepath}\n")
    else:
        print("\n  Failed to save data.\n")


if __name__ == "__main__":
    main()
