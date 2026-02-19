"""Project-wide configuration constants."""

import os
from pathlib import Path

# --- Paths ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
COMPANIES_CSV = DATA_DIR / "companies.csv"
SALARIES_CSV = DATA_DIR / "salaries.csv"

# --- URLs ---
BASE_URL = "https://www.ambitionbox.com"
# Default to the "popular" sort on the companies listing so discovery
# returns the site’s featured/popular companies first.
COMPANIES_LIST_URL = f"{BASE_URL}/list-of-companies?sortBy=popular&featuredCompanies=true"
SALARY_PAGE_URL = f"{BASE_URL}/salaries/{{slug}}-salaries"

# --- Location filtering for company discovery ---
METRO_LOCATIONS: tuple[str, ...] = (
    "new-delhi",
    "mumbai",
    "bengaluru",
    "hyderabad",
    "pune",
    "chennai",
    "kolkata",
    "gurgaon",
    "noida",
    "ahmedabad",
)
DEFAULT_LOCATIONS = os.environ.get("DISCOVERY_LOCATIONS", ",".join(METRO_LOCATIONS))

# --- Role filtering: CS/IT/Data keywords ---
# Lowercase substrings matched against job_role (case-insensitive).
# A role is included if ANY keyword appears as a substring in its name.
CS_IT_DATA_ROLE_KEYWORDS: frozenset[str] = frozenset({
    # Core CS/IT
    "software engineer",
    "software developer",
    "programmer",
    "full stack",
    "fullstack",
    "frontend",
    "front end",
    "front-end",
    "backend",
    "back end",
    "back-end",
    "mobile developer",
    "mobile engineer",
    "android",
    "ios developer",
    "devops",
    "sre",
    "site reliability",
    "cloud engineer",
    "cloud architect",
    "quality assurance",
    "test engineer",
    "test lead",
    "test analyst",
    "sdet",
    "automation engineer",
    "dba",
    "database admin",
    "system admin",
    "systems admin",
    "system engineer",
    "systems engineer",
    "network engineer",
    "infrastructure engineer",
    "web developer",
    "application developer",
    "application development",
    "java developer",
    "python developer",
    ".net developer",
    "dotnet",
    "react developer",
    "angular developer",
    "node developer",
    "php developer",
    "ruby developer",
    "developer",
    # Data & AI
    "data analyst",
    "data scientist",
    "data engineer",
    "machine learning",
    "ml engineer",
    "ai engineer",
    "artificial intelligence",
    "deep learning",
    "nlp",
    "bi analyst",
    "business intelligence",
    "analytics",
    "big data",
    "data architect",
    "data modeler",
    # Tech-adjacent
    "product manager",
    "scrum master",
    "agile coach",
    "technical writer",
    "ui/ux",
    "ui designer",
    "ux designer",
    "ux researcher",
    "it support",
    "cybersecurity",
    "cyber security",
    "information security",
    "security engineer",
    "security analyst",
    "erp consultant",
    "erp developer",
    # IT Consulting
    "it analyst",
    "it consultant",
    "technology analyst",
    "technology consultant",
    "sap consultant",
    "sap developer",
    "technical lead",
    "tech lead",
    "solution architect",
    "specialist programmer",
    "architect",
})

# --- Scraping behaviour ---
# Allow overrides via environment variables (useful to speed CI runs)
DELAY_MIN = float(os.environ.get("DELAY_MIN", "1.0"))  # seconds
DELAY_MAX = float(os.environ.get("DELAY_MAX", "3.0"))
MAX_RETRIES = int(os.environ.get("MAX_RETRIES", "5"))
RETRY_BACKOFF = float(os.environ.get("RETRY_BACKOFF", "2.0"))  # exponential backoff multiplier
REQUEST_TIMEOUT = int(os.environ.get("REQUEST_TIMEOUT", "60"))  # seconds
MAX_LISTING_PAGES = int(os.environ.get("MAX_LISTING_PAGES", "500"))  # /list-of-companies caps at 500 pages
MAX_SALARY_PAGES = int(os.environ.get("MAX_SALARY_PAGES", "50"))  # max pages per company (50 × 20 = 1000 roles)

# --- Proxy (set SCRAPER_PROXY env var for CI) ---
SCRAPER_PROXY = os.environ.get("SCRAPER_PROXY", "")

# --- Batch defaults ---
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "10"))

# --- Logging ---
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
