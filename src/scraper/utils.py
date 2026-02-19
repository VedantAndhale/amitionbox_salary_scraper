"""HTTP utilities: session management, User-Agent rotation, delays, retries."""

import logging
import os
import random
import re
import time

from curl_cffi import requests
from bs4 import BeautifulSoup

from src.config import (
    DELAY_MAX,
    DELAY_MIN,
    MAX_RETRIES,
    REQUEST_TIMEOUT,
    RETRY_BACKOFF,
    SCRAPER_PROXY,
)

logger = logging.getLogger(__name__)

# Adaptive rate-limit tracking: increments on 429/503, adds extra sleep
# once a threshold is exceeded. Tunable via env vars for CI.
_rate_limit_hits = 0
_RATE_LIMIT_THROTTLE_THRESHOLD = int(os.getenv("RATE_LIMIT_THROTTLE_THRESHOLD", "12"))
_RATE_LIMIT_EXTRA_SLEEP = float(os.getenv("RATE_LIMIT_EXTRA_SLEEP", "8"))

# Browser impersonation targets for curl_cffi
_IMPERSONATE_TARGETS = ["chrome131", "firefox135", "edge101"]

_DEFAULT_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}


def get_session() -> requests.Session:
    """Create a curl_cffi session that impersonates a real browser TLS fingerprint."""
    target = random.choice(_IMPERSONATE_TARGETS)
    session = requests.Session(impersonate=target)
    session.headers.update(_DEFAULT_HEADERS)
    if SCRAPER_PROXY:
        session.proxies.update({"http": SCRAPER_PROXY, "https": SCRAPER_PROXY})
        logger.debug("Using proxy: %s", SCRAPER_PROXY.split("@")[-1])
    logger.debug("Session impersonating: %s", target)
    return session


def random_delay() -> None:
    """Sleep for a random duration between DELAY_MIN and DELAY_MAX seconds."""
    duration = random.uniform(DELAY_MIN, DELAY_MAX)
    time.sleep(duration)


def rotate_impersonate(session: requests.Session) -> None:
    """Rotate the browser impersonation target."""
    session.impersonate = random.choice(_IMPERSONATE_TARGETS)


def _reset_session(session: requests.Session) -> None:
    """Reset a session's connection pool to recover from HTTP/2 stream errors."""
    session.impersonate = random.choice(_IMPERSONATE_TARGETS)
    try:
        session.close()
    except Exception:
        pass
    # Re-init in-place (curl_cffi sessions support this to reset HTTP/2 state)
    session.__init__(impersonate=session.impersonate)
    session.headers.update(_DEFAULT_HEADERS)
    if SCRAPER_PROXY:
        session.proxies.update({"http": SCRAPER_PROXY, "https": SCRAPER_PROXY})


def _handle_bot_challenge(session: requests.Session, resp: requests.Response, url: str) -> requests.Response:
    """Follow meta-refresh bot verification redirects (bm-verify).

    Some pages return a small HTML stub with a meta http-equiv="refresh"
    that includes a bm-verify token. We wait the specified delay, then
    follow the redirect URL which sets a verification cookie.
    """
    text = resp.text
    if len(text) > 10000 or "bm-verify" not in text:
        return resp

    match = re.search(
        r'http-equiv=["\']refresh["\']\s+content=["\'](\d+);\s*URL=["\']?([^"\'>\s]+)',
        text, re.IGNORECASE,
    )
    if not match:
        return resp

    delay = int(match.group(1))
    redirect_path = match.group(2)

    # Build absolute URL
    if redirect_path.startswith("/"):
        from src.config import BASE_URL
        redirect_url = f"{BASE_URL}{redirect_path}"
    elif redirect_path.startswith("http"):
        redirect_url = redirect_path
    else:
        redirect_url = f"{url.rsplit('/', 1)[0]}/{redirect_path}"

    logger.debug("Bot challenge detected, waiting %ds then following redirect", delay)
    time.sleep(delay + 1)

    verify_resp = session.get(redirect_url, timeout=REQUEST_TIMEOUT)
    logger.debug("Verification redirect: %d (%d bytes)", verify_resp.status_code, len(verify_resp.text))

    if len(verify_resp.text) > 10000:
        return verify_resp

    # Re-fetch the original URL with the new cookies
    time.sleep(1)
    final_resp = session.get(url, timeout=REQUEST_TIMEOUT)
    logger.debug("Re-fetch after verification: %d (%d bytes)", final_resp.status_code, len(final_resp.text))
    return final_resp


def _fetch_with_retries(session: requests.Session, url: str) -> requests.Response | None:
    """Fetch a URL with retries, handling 429/503 with exponential backoff.

    Returns the successful Response object, or None on failure.
    """
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            rotate_impersonate(session)
            resp = session.get(url, timeout=REQUEST_TIMEOUT)

            if resp.status_code == 200:
                resp = _handle_bot_challenge(session, resp, url)
                if resp.status_code == 200:
                    random_delay()
                    return resp

            if resp.status_code == 404:
                logger.warning("404 Not Found: %s", url)
                return None

            if resp.status_code in (429, 503):
                global _rate_limit_hits
                _rate_limit_hits += 1

                wait = RETRY_BACKOFF**attempt + random.uniform(0, 1)
                logger.warning(
                    "Got %d on %s – retrying in %.1fs (attempt %d/%d) (rl_hits=%d)",
                    resp.status_code, url, wait, attempt, MAX_RETRIES, _rate_limit_hits,
                )

                if _rate_limit_hits >= _RATE_LIMIT_THROTTLE_THRESHOLD:
                    extra = min(60, _RATE_LIMIT_EXTRA_SLEEP * (_rate_limit_hits - _RATE_LIMIT_THROTTLE_THRESHOLD + 1))
                    logger.warning(
                        "High rate-limit activity (%d). Sleeping extra %ds.",
                        _rate_limit_hits, int(extra),
                    )
                    time.sleep(extra)

                time.sleep(wait)
                continue

            logger.error("HTTP %d on %s", resp.status_code, url)
            return None

        except requests.RequestsError as exc:
            wait = RETRY_BACKOFF**attempt
            if "stream" in str(exc).lower():
                logger.warning("HTTP/2 stream error, resetting session")
                _reset_session(session)
                wait = max(wait, 5)
            logger.warning(
                "Request error on %s: %s – retrying in %.1fs (attempt %d/%d)",
                url, exc, wait, attempt, MAX_RETRIES,
            )
            time.sleep(wait)

    logger.error("All %d retries exhausted for %s", MAX_RETRIES, url)
    return None


def fetch_page(session: requests.Session, url: str) -> BeautifulSoup | None:
    """Fetch a URL and return parsed BeautifulSoup, or None on failure."""
    resp = _fetch_with_retries(session, url)
    return BeautifulSoup(resp.text, "lxml") if resp else None


def fetch_html(session: requests.Session, url: str) -> str | None:
    """Fetch a URL and return raw HTML string, or None on failure."""
    resp = _fetch_with_retries(session, url)
    return resp.text if resp else None
