"""Merge all batch CSVs into a single clean dataset."""

import argparse
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src.config import LOG_DATE_FORMAT, LOG_FORMAT, RAW_DIR, SALARIES_CSV


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge batch CSVs into final salaries.csv"
    )
    parser.add_argument(
        "--raw-dir",
        type=str,
        default=str(RAW_DIR),
        help="Directory containing batch_*.csv files",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(SALARIES_CSV),
        help="Output path for merged CSV",
    )
    args = parser.parse_args()

    level_name = os.environ.get("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(level=level, format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
    logger = logging.getLogger(__name__)

    raw_dir = Path(args.raw_dir)
    batch_files = sorted(raw_dir.glob("batch_*.csv"))

    if not batch_files:
        logger.error("No batch_*.csv files found in %s", raw_dir)
        sys.exit(1)

    logger.info("Found %d batch files to merge", len(batch_files))

    # Read and concatenate all batches
    frames: list[pd.DataFrame] = []
    for f in batch_files:
        df = pd.read_csv(f)
        if df.empty:
            logger.info("  %s: 0 rows (skipped)", f.name)
            continue
        frames.append(df)
        logger.info("  %s: %d rows", f.name, len(df))

    if not frames:
        logger.error("All batch files were empty – nothing to merge")
        sys.exit(1)

    merged = pd.concat(frames, ignore_index=True)
    logger.info("Total rows after concat: %d", len(merged))

    # Deduplicate by (company_slug, role_slug, location)
    dedup_cols = ["company_slug", "role_slug", "location"]
    existing_cols = [c for c in dedup_cols if c in merged.columns]
    before = len(merged)
    merged = merged.drop_duplicates(subset=existing_cols, keep="last")
    logger.info(
        "Dedup: %d -> %d rows (removed %d dupes)",
        before,
        len(merged),
        before - len(merged),
    )

    # Clean & type-cast
    float_cols = [
        "avg_salary",
        "min_salary",
        "max_salary",
        "typical_min_salary",
        "typical_max_salary",
    ]
    for col in float_cols:
        if col in merged.columns:
            merged[col] = pd.to_numeric(merged[col], errors="coerce")

    int_cols = ["min_experience", "max_experience", "datapoints"]
    for col in int_cols:
        if col in merged.columns:
            merged[col] = pd.to_numeric(merged[col], errors="coerce").astype("Int64")

    str_cols = [
        "company_slug",
        "company_name",
        "industry",
        "job_role",
        "role_slug",
        "location",
    ]
    for col in str_cols:
        if col in merged.columns:
            merged[col] = merged[col].fillna("").astype(str)

    # Add derived columns
    if "avg_salary" in merged.columns:
        merged["salary_lakhs"] = (merged["avg_salary"] / 100_000).round(2)

    if "min_experience" in merged.columns and "max_experience" in merged.columns:
        merged["mid_experience"] = (
            (
                merged["min_experience"].astype(float)
                + merged["max_experience"].astype(float)
            )
            / 2
        ).round(1)

    if "min_salary" in merged.columns and "max_salary" in merged.columns:
        merged["salary_range_width"] = (
            merged["max_salary"] - merged["min_salary"]
        ).round(2)

    # Sort for readability
    sort_cols = [
        c for c in ["company_name", "job_role", "location"] if c in merged.columns
    ]
    if sort_cols:
        merged = merged.sort_values(sort_cols).reset_index(drop=True)

    # Save
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(output_path, index=False)
    logger.info("Saved %d records to %s", len(merged), output_path)

    # Summary stats
    logger.info("--- Summary ---")
    logger.info(
        "Companies: %d",
        merged["company_slug"].nunique() if "company_slug" in merged.columns else 0,
    )
    logger.info(
        "Roles: %d", merged["job_role"].nunique() if "job_role" in merged.columns else 0
    )
    logger.info(
        "Locations: %d",
        merged["location"].nunique() if "location" in merged.columns else 0,
    )
    if "salary_lakhs" in merged.columns:
        logger.info(
            "Salary range: %.1f L – %.1f L (median: %.1f L)",
            merged["salary_lakhs"].min(),
            merged["salary_lakhs"].max(),
            merged["salary_lakhs"].median(),
        )


if __name__ == "__main__":
    main()
