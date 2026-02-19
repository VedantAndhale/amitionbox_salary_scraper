"""CLI script to scrape salary data from AmbitionBox in batches."""

import argparse
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src.config import (
    BATCH_SIZE,
    COMPANIES_CSV,
    CS_IT_DATA_ROLE_KEYWORDS,
    LOG_DATE_FORMAT,
    LOG_FORMAT,
    RAW_DIR,
)
from src.scraper.salary import scrape_company_salaries, scrape_company_with_locations
from src.scraper.utils import get_session


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scrape AmbitionBox salary data in batches"
    )
    parser.add_argument(
        "--start",
        type=int,
        default=0,
        help="Starting index in companies.csv (default: 0)",
    )
    parser.add_argument(
        "--size",
        type=int,
        default=BATCH_SIZE,
        help=f"Number of companies to scrape in this batch (default: {BATCH_SIZE})",
    )
    parser.add_argument(
        "--with-locations",
        action="store_true",
        help="Also scrape per-location salary data (much slower)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Number of worker threads to use (default: min(8, batch size))",
    )
    parser.add_argument(
        "--max-salary-pages",
        type=int,
        default=None,
        help="Override maximum salary pages per company (defaults to config)",
    )
    parser.add_argument(
        "--cs-only",
        action="store_true",
        help="Only keep CS/IT/Data roles (filter by keyword match on job_role)",
    )
    parser.add_argument(
        "--all-locations",
        action="store_true",
        help="When --with-locations is set, scrape ALL available locations (not just metro cities)",
    )
    args = parser.parse_args()

    level_name = os.environ.get("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(level=level, format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
    logger = logging.getLogger(__name__)

    # Resolve role filter
    role_keywords = CS_IT_DATA_ROLE_KEYWORDS if args.cs_only else None
    if role_keywords:
        logger.info("Role filter active: CS/IT/Data only (%d keywords)", len(role_keywords))

    # Load companies
    if not COMPANIES_CSV.exists():
        logger.error(
            "companies.csv not found at %s – run discover first!", COMPANIES_CSV
        )
        sys.exit(1)

    companies_df = pd.read_csv(COMPANIES_CSV)
    total = len(companies_df)

    batch = companies_df.iloc[args.start : args.start + args.size]
    if batch.empty:
        logger.info(
            "No companies in range [%d, %d). Nothing to do.",
            args.start,
            args.start + args.size,
        )
        return

    logger.info(
        "Scraping batch: companies %d–%d of %d (size=%d, locations=%s)",
        args.start,
        args.start + len(batch) - 1,
        total,
        len(batch),
        args.with_locations,
    )

    RAW_DIR.mkdir(parents=True, exist_ok=True)

    all_records: list[dict] = []

    # Choose workers: CLI override → sensible default (min(8, batch size))
    workers = args.workers if args.workers is not None else min(8, max(1, args.size))

    # Use a thread pool to scrape multiple companies concurrently. Each worker
    # uses its own session to avoid shared connection / cookie state.
    if workers > 1 and len(batch) > 1:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        logger.debug("Running concurrent scrape with %d workers", workers)

        def _scrape_one(item):
            idx, row = item
            slug = row["slug"]
            industry = row.get("industry", "") or ""
            company_num = idx + 1
            logger.info("--- Company %d/%d: %s ---", company_num, total, slug)
            session = get_session()
            try:
                if args.with_locations:
                    records = scrape_company_with_locations(
                        session, slug, industry, max_pages=args.max_salary_pages,
                        role_keywords=role_keywords,
                        metro_only=not args.all_locations,
                    )
                else:
                    records = scrape_company_salaries(
                        session, slug, industry, max_pages=args.max_salary_pages,
                        role_keywords=role_keywords,
                    )
                logger.info("Got %d records for %s", len(records), slug)
                return idx, records
            except Exception:
                logger.exception("Error scraping %s", slug)
                return idx, []

        futures = []
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for item in batch.iterrows():
                futures.append(ex.submit(_scrape_one, item))

            for fut in as_completed(futures):
                idx, records = fut.result()
                all_records.extend(records)
    else:
        # Sequential fallback (original behaviour)
        for idx, row in batch.iterrows():
            slug = row["slug"]
            industry = row.get("industry", "") or ""
            company_num = idx + 1

            logger.debug("--- Company %d/%d: %s ---", company_num, total, slug)

            # Fresh session per company to avoid stale cookies / rate-limit state
            session = get_session()

            try:
                if args.with_locations:
                    records = scrape_company_with_locations(
                        session, slug, industry, max_pages=args.max_salary_pages,
                        role_keywords=role_keywords,
                        metro_only=not args.all_locations,
                    )
                else:
                    records = scrape_company_salaries(
                        session, slug, industry, max_pages=args.max_salary_pages,
                        role_keywords=role_keywords,
                    )

                all_records.extend(records)
                logger.debug("Got %d records for %s (running total: %d)", len(records), slug, len(all_records))

            except Exception:
                logger.exception("Error scraping %s", slug)
                continue

    # Save batch CSV (even if empty, so artifact upload succeeds)
    output_file = RAW_DIR / f"batch_{args.start}.csv"
    df = pd.DataFrame(all_records)
    df.to_csv(output_file, index=False)

    if not all_records:
        logger.warning("No records scraped in this batch – wrote empty CSV to %s", output_file)
    else:
        logger.info("Saved %d records to %s", len(df), output_file)


if __name__ == "__main__":
    main()
