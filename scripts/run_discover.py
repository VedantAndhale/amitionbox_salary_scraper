"""CLI script to discover all company slugs from AmbitionBox."""

import argparse
import logging
import os
import sys
from pathlib import Path

# Allow running as `python scripts/run_discover.py` from project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src.config import (
    COMPANIES_CSV,
    DATA_DIR,
    DEFAULT_LOCATIONS,
    LOG_DATE_FORMAT,
    LOG_FORMAT,
    MAX_LISTING_PAGES,
)
from src.scraper.discover import discover_companies
from src.scraper.utils import get_session


def main() -> None:
    parser = argparse.ArgumentParser(description="Discover companies from AmbitionBox")
    parser.add_argument(
        "--max-pages",
        type=int,
        default=MAX_LISTING_PAGES,
        help=f"Max listing pages to crawl (default: {MAX_LISTING_PAGES})",
    )
    parser.add_argument(
        "--target",
        type=int,
        default=0,
        help="Minimum number of companies to discover (default: 0 — fetch all from main listing)",
    )
    parser.add_argument(
        "--locations",
        type=str,
        default=DEFAULT_LOCATIONS,
        help=(
            "Comma-separated city slugs for location filtering "
            f"(default: {DEFAULT_LOCATIONS})"
        ),
    )
    parser.add_argument(
        "--no-locations",
        action="store_true",
        default=False,
        help="Disable location filtering (discover companies from all locations)",
    )
    args = parser.parse_args()

    level_name = os.environ.get("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(level=level, format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
    logger = logging.getLogger(__name__)

    locations = "" if args.no_locations else args.locations

    logger.info("Starting company discovery (max %d pages, target %d, locations=%s)",
                 args.max_pages, args.target, locations or "ALL")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    session = get_session()

    companies = discover_companies(
        session, max_pages=args.max_pages, target=args.target, locations=locations,
    )

    if not companies:
        logger.error("No companies discovered!")
        sys.exit(1)

    df = pd.DataFrame(companies)
    df.to_csv(COMPANIES_CSV, index=False)
    logger.info("Saved %d companies to %s", len(df), COMPANIES_CSV)


if __name__ == "__main__":
    main()
