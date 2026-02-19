"""Scrape salary data for individual companies from AmbitionBox."""

import logging

from curl_cffi import requests
from bs4 import BeautifulSoup

from src.config import SALARY_PAGE_URL, MAX_SALARY_PAGES, METRO_LOCATIONS
from src.scraper.parser import (
    build_salary_record,
    matches_role_filter,
    parse_company_name_from_html,
    parse_location_list,
    parse_salary_roles_from_nuxt,
    parse_salary_table_html,
    parse_total_pages,
)
from src.scraper.utils import fetch_html

logger = logging.getLogger(__name__)


def scrape_company_salaries(
    session: requests.Session,
    slug: str,
    industry: str = "",
    location: str = "",
    max_pages: int | None = None,
    role_keywords: frozenset[str] | None = None,
) -> list[dict]:
    """Scrape all salary roles for a single company (all pages).

    Args:
        session: Configured requests session.
        slug: Company URL slug (e.g. "tcs").
        industry: Industry label from the discovery phase.
        location: Optional location filter slug (e.g. "bangalore").
        max_pages: Optional override for maximum pages to fetch (defaults to
                   `src.config.MAX_SALARY_PAGES`).

    Returns:
        List of flat salary record dicts.
    """
    base_url = SALARY_PAGE_URL.format(slug=slug)
    loc_base = f"{base_url}/{location}-location" if location else base_url

    # Fetch page 1 to get company name & total pages
    first_url = loc_base
    first_html = fetch_html(session, first_url)
    if not first_html:
        logger.warning("Could not fetch salary page for %s", slug)
        return []

    soup = BeautifulSoup(first_html, "lxml")
    company_name = parse_company_name_from_html(soup) or slug
    effective_max = MAX_SALARY_PAGES if max_pages is None else int(max_pages)
    total_pages = min(parse_total_pages(first_html), effective_max)

    logger.info(
        "Scraping %s (%s) – %d pages%s",
        company_name,
        slug,
        total_pages,
        f" [location={location}]" if location else "",
    )

    all_records: list[dict] = []

    # Process page 1
    page_records = _extract_page_records(
        first_html, soup, company_name, slug, industry, location,
        role_keywords=role_keywords,
    )
    all_records.extend(page_records)

    # Process remaining pages
    for page_num in range(2, total_pages + 1):
        page_url = f"{loc_base}?page={page_num}"

        page_html = fetch_html(session, page_url)
        if not page_html:
            logger.warning("Failed page %d for %s, stopping", page_num, slug)
            break

        page_soup = BeautifulSoup(page_html, "lxml")
        records = _extract_page_records(
            page_html, page_soup, company_name, slug, industry, location,
            role_keywords=role_keywords,
        )

        if not records:
            logger.info("No roles on page %d for %s, stopping", page_num, slug)
            break

        all_records.extend(records)
        logger.debug("Page %d/%d: %d roles", page_num, total_pages, len(records))

    logger.info(
        "Scraped %d roles for %s%s",
        len(all_records),
        slug,
        f" (location={location})" if location else "",
    )
    return all_records


def _extract_page_records(
    html: str,
    soup: BeautifulSoup,
    company_name: str,
    slug: str,
    industry: str,
    location: str,
    role_keywords: frozenset[str] | None = None,
) -> list[dict]:
    """Extract salary records from a single page using NUXT data or HTML fallback."""
    # Try __NUXT__ first (has exact numeric values including avgCtc)
    nuxt_roles = parse_salary_roles_from_nuxt(html)
    if nuxt_roles:
        records = [
            build_salary_record(role, company_name, slug, industry, location)
            for role in nuxt_roles
        ]
    else:
        # Fallback to HTML table parsing
        logger.debug("NUXT extraction failed for %s, falling back to HTML", slug)
        html_roles = parse_salary_table_html(soup)
        records = [
            {
                **role,
                "company_slug": slug,
                "company_name": company_name,
                "industry": industry,
                "location": location,
            }
            for role in html_roles
        ]

    # Apply role filter if specified
    if role_keywords:
        before = len(records)
        records = [
            r for r in records
            if matches_role_filter(r.get("job_role", ""), role_keywords)
        ]
        if before != len(records):
            logger.debug(
                "Role filter: %d -> %d records for %s",
                before, len(records), slug,
            )

    return records


def scrape_company_with_locations(
    session: requests.Session,
    slug: str,
    industry: str = "",
    max_pages: int | None = None,
    role_keywords: frozenset[str] | None = None,
    metro_only: bool = True,
) -> list[dict]:
    """Scrape salary data for a company across available locations.

    First scrapes the base page (no location filter) to discover available
    locations, then scrapes each location separately.

    Args:
        session: Configured requests session.
        slug: Company URL slug.
        industry: Industry label from the discovery phase.
        max_pages: Override for maximum salary pages per location.
        metro_only: If True (default), only scrape metro city locations.
                    If False, scrape all available locations.
    """
    # Fetch base page to discover locations
    base_url = SALARY_PAGE_URL.format(slug=slug)
    base_html = fetch_html(session, base_url)
    if not base_html:
        logger.warning("Could not fetch base salary page for %s", slug)
        return []

    # Get the list of available location slugs
    locations = parse_location_list(base_html)
    if metro_only:
        metro_set = set(METRO_LOCATIONS)
        locations = [loc for loc in locations if loc in metro_set]

    if not locations:
        logger.info("No location filters found for %s, skipping", slug)
        return []

    logger.debug("Scraping %d locations for %s", len(locations), slug)

    all_records: list[dict] = []
    seen_keys: set[tuple] = set()

    for loc_slug in locations:
        loc_records = scrape_company_salaries(
            session, slug, industry, location=loc_slug, max_pages=max_pages,
            role_keywords=role_keywords,
        )
        for record in loc_records:
            # Deduplicate by (company, role, location)
            key = (
                record["company_slug"],
                record.get("role_slug", ""),
                record["location"],
            )
            if key not in seen_keys:
                seen_keys.add(key)
                all_records.append(record)

    logger.info(
        "Total %d unique records for %s across %d locations",
        len(all_records),
        slug,
        len(locations),
    )
    return all_records
