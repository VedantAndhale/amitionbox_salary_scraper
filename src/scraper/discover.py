"""Discover company slugs by paginating /list-of-companies (top companies only)."""

import logging
import re

from curl_cffi import requests
from bs4 import BeautifulSoup

from src.config import COMPANIES_LIST_URL, DEFAULT_LOCATIONS, MAX_LISTING_PAGES
from src.scraper.utils import fetch_page

logger = logging.getLogger(__name__)


def _extract_companies_from_page(soup: BeautifulSoup) -> list[dict]:
    """Extract company slug, name, and industry from a single listing page.

    Each company card uses Schema.org ListItem microdata with:
    - ``<meta itemprop="name" content="TCS">``
    - ``<meta itemprop="url" content="https://.../overview/tcs-overview">``
    - ``<meta itemprop="alternateName" content="Tata Consultancy Services">``
    """
    companies: list[dict] = []

    # Primary: structured microdata cards
    cards = soup.select('[itemtype*="ListItem"]')

    if cards:
        for card in cards:
            name_meta = card.find(attrs={"itemprop": "name"})
            url_meta = card.find(attrs={"itemprop": "url"})

            if not url_meta:
                continue

            url_content = url_meta.get("content", "")
            slug = _extract_slug_from_href(url_content)
            if not slug:
                continue

            name = ""
            if name_meta:
                name = name_meta.get("content", "") or name_meta.get_text(strip=True)

            # Try alternateName for a fuller name
            alt_meta = card.find(attrs={"itemprop": "alternateName"})
            alt_name = alt_meta.get("content", "") if alt_meta else ""
            # Strip common suffixes like "overview" from alternateName
            alt_name = re.sub(
                r"\s*(overview|salaries|reviews)$", "", alt_name, flags=re.IGNORECASE
            ).strip()

            industry = _extract_industry(card)

            companies.append(
                {
                    "slug": slug,
                    "name": name or alt_name or slug,
                    "full_name": alt_name or name or slug,
                    "industry": industry,
                }
            )
    else:
        # Fallback: scan all links for salary/overview patterns
        companies = _fallback_extract(soup)

    return companies


def _extract_slug_from_href(href: str) -> str | None:
    """Extract company slug from URLs like /overview/tcs-overview or /salaries/tcs-salaries."""
    # /overview/{slug}-overview
    match = re.search(r"/overview/([\w-]+)-overview", href)
    if match:
        return match.group(1)
    # /salaries/{slug}-salaries
    match = re.search(r"/salaries/([\w-]+)-salaries", href)
    if match:
        return match.group(1)
    return None


def _extract_industry(card) -> str:
    """Try to extract industry information from the card context."""
    # Primary: the interLinking span contains "IT Services & Consulting | Bengaluru ..."
    inter = card.select_one("span.companyCardWrapper__interLinking")
    if inter:
        text = inter.get_text(strip=True)
        # Industry is the part before the pipe separator
        parts = text.split("|")
        if parts:
            return parts[0].strip()

    # Fallback: check common class patterns
    parent = card
    for _ in range(8):
        if parent is None:
            break
        industry_el = parent.select_one(
            ".industry, .company-type, [class*='industry'], [class*='type']"
        )
        if industry_el:
            return industry_el.get_text(strip=True)
        parent = getattr(parent, "parent", None)
    return ""


def _fallback_extract(soup: BeautifulSoup) -> list[dict]:
    """Fallback: scan all links on the page for company salary/overview URLs."""
    companies: list[dict] = []
    seen: set[str] = set()

    for link in soup.find_all(
        "a", href=re.compile(r"/(overview|salaries)/[\w-]+-(overview|salaries)")
    ):
        href = link.get("href", "")
        slug = _extract_slug_from_href(href)
        if slug and slug not in seen:
            seen.add(slug)
            name = link.get("title", "") or link.get_text(strip=True)
            name = re.sub(
                r"\s*(Overview|Salaries|Reviews)$", "", name, flags=re.IGNORECASE
            ).strip()
            companies.append({"slug": slug, "name": name or slug, "full_name": name or slug, "industry": ""})

    return companies


def _paginate_listing(
    session: requests.Session,
    base_url: str,
    max_pages: int,
    seen_slugs: set[str],
    all_companies: list[dict],
    label: str = "",
    target: int = 0,
) -> int:
    """Paginate through a listing URL and accumulate new companies.

    Returns the number of new companies added.
    """
    added = 0
    consecutive_empty = 0

    for page in range(1, max_pages + 1):
        if target and len(all_companies) >= target:
            logger.info("%s: reached target %d, stopping at page %d", label, target, page)
            break
        sep = "&" if "?" in base_url else "?"
        url = f"{base_url}{sep}page={page}" if page > 1 else base_url

        soup = fetch_page(session, url)
        if soup is None:
            logger.warning("%s: failed page %d, stopping", label, page)
            break

        page_companies = _extract_companies_from_page(soup)

        if not page_companies:
            logger.debug("%s: no companies on page %d, stopping", label, page)
            break

        new_count = 0
        for company in page_companies:
            if company["slug"] not in seen_slugs:
                seen_slugs.add(company["slug"])
                all_companies.append(company)
                new_count += 1
                added += 1

        logger.info(
            "%s page %d: %d companies (%d new, %d total)",
            label,
            page,
            len(page_companies),
            new_count,
            len(all_companies),
        )

        if new_count == 0:
            consecutive_empty += 1
            if consecutive_empty >= 2:
                logger.debug("%s: 2 consecutive pages with no new companies, stopping", label)
                break
        else:
            consecutive_empty = 0

    return added


def discover_companies(
    session: requests.Session,
    max_pages: int = MAX_LISTING_PAGES,
    target: int = 0,
    locations: str = DEFAULT_LOCATIONS,
) -> list[dict]:
    """Discover companies from the main listing (top companies only).

    Scrapes /list-of-companies and returns the companies found on the
    main listing page(s). Industry category pages are intentionally
    skipped so we only collect the top/featured companies.

    Args:
        session: Configured requests session.
        max_pages: Max pages for the main listing.
        target: Minimum number of companies to aim for (0 = fetch all main-listing pages).
        locations: Comma-separated city slugs for location filtering.
            Pass an empty string to disable location filtering.

    Returns:
        List of dicts with keys: slug, name, full_name, industry.
    """
    all_companies: list[dict] = []
    seen_slugs: set[str] = set()

    # Build listing URL with optional location filter
    listing_url = COMPANIES_LIST_URL
    if locations:
        listing_url = f"{COMPANIES_LIST_URL}&locations={locations}"

    # Phase 1: Main /list-of-companies
    logger.info("=== Phase 1: Main company listing ===")
    if locations:
        logger.info("Location filter: %s", locations)
    _paginate_listing(
        session, listing_url, max_pages, seen_slugs, all_companies,
        label="Main", target=target,
    )
    logger.info("After main listing: %d companies", len(all_companies))

    if target and len(all_companies) >= target:
        logger.info("Discovery complete: %d companies found (target=%d)", len(all_companies), target)
        return all_companies

    logger.info("Discovery complete: %d companies found", len(all_companies))
    return all_companies
