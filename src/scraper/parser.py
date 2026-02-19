"""Parse AmbitionBox salary pages: __NUXT__ extraction and HTML fallback."""

import logging
import re

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# __NUXT__ data extraction
# ---------------------------------------------------------------------------


def extract_nuxt_json(html: str) -> dict | None:
    """Extract the __NUXT__ payload from raw HTML as a Python dict.

    AmbitionBox uses Nuxt.js SSR. The page embeds a self-executing function:
        window.__NUXT__=(function(a,b,c,...){...return {...}})(val1,val2,...)

    Strategy (brace-counting, not regex):
    1. Find ``window.__NUXT__=`` marker.
    2. Find ``(function(params){`` – extract param names.
    3. Count braces to find the matching ``}`` for the function body.
    4. Args are between ``})(`` and the final ``)``.
    5. Parse args with ``_parse_arg_values()``, build param→value map.
    """
    marker = "window.__NUXT__="
    idx = html.find(marker)
    if idx == -1:
        logger.debug("__NUXT__ marker not found in HTML")
        return None

    # Move past the marker to the opening `(function(`
    rest = html[idx + len(marker) :]

    # --- 1. Extract param names ---
    fn_start = rest.find("(function(")
    if fn_start == -1:
        logger.debug("__NUXT__ (function( not found")
        return None

    params_open = rest.index(
        "(", fn_start + len("(function")
    )  # opening ( of param list
    params_close = rest.index(")", params_open)
    param_names_str = rest[params_open + 1 : params_close]
    param_names = [p.strip() for p in param_names_str.split(",")]
    logger.debug("NUXT: %d params extracted", len(param_names))

    # --- 2. Find opening brace of function body ---
    body_open = rest.index("{", params_close)

    # --- 3. Brace-count to find matching closing brace ---
    body_start = body_open
    depth = 0
    in_string = False
    escape_next = False
    quote_char = ""
    i = body_start
    while i < len(rest):
        ch = rest[i]
        if escape_next:
            escape_next = False
            i += 1
            continue
        if ch == "\\":
            escape_next = True
            i += 1
            continue
        if in_string:
            if ch == quote_char:
                in_string = False
            i += 1
            continue
        if ch in ('"', "'", "`"):
            in_string = True
            quote_char = ch
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                break
        i += 1

    body_end = i  # index of the matching `}`
    func_body = rest[body_start : body_end + 1]
    logger.debug("NUXT: function body length = %d", len(func_body))

    # --- 4. Extract args string between })(  ...  ) ---
    # After the body's closing `}` we expect `)(`  then args then `)`
    after_body = rest[body_end + 1 :]
    args_paren_open = after_body.find("(")
    if args_paren_open == -1:
        logger.debug("__NUXT__ args opening paren not found")
        return None

    # Find the matching closing `)` for the args using brace-counting
    args_start = args_paren_open + 1
    depth = 1
    in_string = False
    escape_next = False
    quote_char = ""
    j = args_start
    while j < len(after_body):
        ch = after_body[j]
        if escape_next:
            escape_next = False
            j += 1
            continue
        if ch == "\\":
            escape_next = True
            j += 1
            continue
        if in_string:
            if ch == quote_char:
                in_string = False
            j += 1
            continue
        if ch in ('"', "'", "`"):
            in_string = True
            quote_char = ch
            j += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                break
        j += 1

    args_str = after_body[args_start:j]
    logger.debug("NUXT: args string length = %d", len(args_str))

    # --- 5. Parse args, build var_map ---
    try:
        arg_values = _parse_arg_values(args_str)
        logger.debug(
            "NUXT: %d arg values parsed (expected %d)",
            len(arg_values),
            len(param_names),
        )

        var_map: dict[str, str] = {}
        for k, name in enumerate(param_names):
            if k < len(arg_values):
                var_map[name] = arg_values[k]

        return {"_raw_body": func_body, "_var_map": var_map}
    except Exception as exc:
        logger.debug("Failed to parse __NUXT__ arguments: %s", exc)
        return None


def _parse_arg_values(args_str: str) -> list[str]:
    """Parse the comma-separated argument values of the NUXT IIFE.

    Values can be: strings ("..."), numbers, booleans, null, void 0, objects, arrays.
    We need to handle nested commas inside strings/objects/arrays.
    """
    values: list[str] = []
    depth = 0
    current: list[str] = []
    in_string = False
    escape_next = False
    quote_char = ""

    for ch in args_str:
        if escape_next:
            current.append(ch)
            escape_next = False
            continue

        if ch == "\\":
            current.append(ch)
            escape_next = True
            continue

        if in_string:
            current.append(ch)
            if ch == quote_char:
                in_string = False
            continue

        if ch in ('"', "'"):
            in_string = True
            quote_char = ch
            current.append(ch)
            continue

        if ch in ("(", "[", "{"):
            depth += 1
            current.append(ch)
            continue

        if ch in (")", "]", "}"):
            depth -= 1
            current.append(ch)
            continue

        if ch == "," and depth == 0:
            values.append("".join(current).strip())
            current = []
            continue

        current.append(ch)

    if current:
        values.append("".join(current).strip())

    return values


def _resolve_value(token: str, var_map: dict[str, str]) -> object:
    """Resolve a single variable token to its Python value."""
    token = token.strip()

    # Direct lookup in var_map
    if token in var_map:
        raw = var_map[token]
        return _coerce(raw)

    return _coerce(token)


def _coerce(raw: str) -> object:
    """Coerce a raw JS value string to a Python type."""
    if raw in ("!1", "false"):
        return False
    if raw in ("!0", "true"):
        return True
    if raw in ("null", "void 0"):
        return None
    if raw.startswith('"') and raw.endswith('"'):
        return raw[1:-1]
    if raw.startswith("'") and raw.endswith("'"):
        return raw[1:-1]
    try:
        if "." in raw:
            return float(raw)
        return int(raw)
    except ValueError:
        return raw


# ---------------------------------------------------------------------------
# Structured data extraction from __NUXT__
# ---------------------------------------------------------------------------


def parse_salary_roles_from_nuxt(html: str) -> list[dict]:
    """Extract per-role salary records from the __NUXT__ embedded data.

    The NUXT IIFE passes empty objects ``{}`` as args for each job-profile
    variable, then the function body *mutates* them via property assignments::

        dm.jobProfileId=at;dm.jobProfileName=A;dm.urlName=B;dm.minCtc=do0;...

    The *values* on the right-hand side (``at``, ``A``, ``B``, …) are
    themselves IIFE parameter names that map to concrete arg values.

    Strategy:
    1. Run ``extract_nuxt_json()`` to get the function body + var_map.
    2. Find ``jobProfiles:[dm,du,dB,...]`` to know which vars are profiles.
    3. Scan the body for ``{var}.{prop}={val};`` assignments where ``{var}``
       is one of the profile variable names.
    4. Resolve each ``{val}`` through var_map → build a Python dict per role.
    """
    nuxt = extract_nuxt_json(html)
    if not nuxt:
        return []

    raw_body = nuxt["_raw_body"]
    var_map = nuxt["_var_map"]

    # --- 1. Find jobProfiles:[...] to get the list of variable names ---
    jp_idx = raw_body.find("jobProfiles:")
    if jp_idx == -1:
        logger.debug("jobProfiles key not found in NUXT body")
        return []

    bracket_open = raw_body.index("[", jp_idx)
    depth = 0
    in_str = False
    esc = False
    qc = ""
    bi = bracket_open
    while bi < len(raw_body):
        ch = raw_body[bi]
        if esc:
            esc = False
            bi += 1
            continue
        if ch == "\\":
            esc = True
            bi += 1
            continue
        if in_str:
            if ch == qc:
                in_str = False
            bi += 1
            continue
        if ch in ('"', "'", "`"):
            in_str = True
            qc = ch
            bi += 1
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                break
        bi += 1

    jp_content = raw_body[bracket_open + 1 : bi]
    profile_vars = [v.strip() for v in jp_content.split(",") if v.strip()]
    logger.debug("NUXT: %d jobProfile vars: %s", len(profile_vars), profile_vars[:5])

    if not profile_vars:
        return []

    # --- 2. Parse property assignments from the body ---
    # Pattern: {var}.{propName}={valueToken};
    # Build one dict per profile variable.
    profile_data: dict[str, dict] = {v: {} for v in profile_vars}

    # Regex: word boundary, var name, dot, property name, equals, value up to semicolon
    # The value can itself be a complex expression so we capture up to ; carefully.
    assign_pattern = re.compile(
        r"\b(" + "|".join(re.escape(v) for v in profile_vars) + r")\.(\w+)=([^;]+)"
    )

    for m in assign_pattern.finditer(raw_body):
        var_name = m.group(1)
        prop_name = m.group(2)
        val_token = m.group(3).strip()

        # Resolve the value through var_map
        resolved = _resolve_value(val_token, var_map)
        profile_data[var_name][prop_name] = resolved

    # --- 3. Collect roles ---
    roles: list[dict] = []
    for var_name in profile_vars:
        record = profile_data[var_name]
        if record.get("jobProfileName"):
            roles.append(record)
        else:
            logger.debug(
                "NUXT: profile var %s has no jobProfileName: %s", var_name, record
            )

    logger.debug("NUXT: %d roles extracted from property assignments", len(roles))
    return roles


def build_salary_record(
    role_data: dict,
    company_name: str,
    company_slug: str,
    industry: str = "",
    location: str = "",
) -> dict:
    """Convert a parsed NUXT role object into a flat salary record."""
    return {
        "company_slug": company_slug,
        "company_name": company_name,
        "industry": industry,
        "job_role": role_data.get("jobProfileName", ""),
        "role_slug": role_data.get("urlName", ""),
        "avg_salary": _to_float(role_data.get("avgCtc")),
        "min_salary": _to_float(role_data.get("minCtc")),
        "max_salary": _to_float(role_data.get("maxCtc")),
        "typical_min_salary": _to_float(role_data.get("typicalMinCtc")),
        "typical_max_salary": _to_float(role_data.get("typicalMaxCtc")),
        "min_experience": _to_int(role_data.get("minExperience")),
        "max_experience": _to_int(role_data.get("maxExperience")),
        "datapoints": _to_int(role_data.get("dataPoints")),
        "location": location,
    }


def _to_float(val) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _to_int(val) -> int | None:
    if val is None:
        return None
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# HTML table fallback
# ---------------------------------------------------------------------------


def parse_salary_table_html(soup: BeautifulSoup) -> list[dict]:
    """Fallback: extract salary data from the visible HTML table.

    Uses the designationTable with tr.jobProfiles-table__row rows.
    Note: average salary is blurred/masked in HTML, only range is visible.
    """
    rows = soup.select("tr.jobProfiles-table__row")
    if not rows:
        return []

    results: list[dict] = []
    for row in rows:
        role_name = row.get("data-jobprofilename", "") or row.get(
            "data-jobProfileName", ""
        )
        role_id = row.get("data-jobprofileid", "") or row.get("data-jobProfileId", "")

        # Role link
        link = row.select_one("a[href*='/salaries/']")
        role_slug = ""
        if link:
            href = link.get("href", "")
            slug_match = re.search(r"/salaries/[\w-]+-salaries/([\w-]+)", href)
            if slug_match:
                role_slug = slug_match.group(1)

        # Experience text
        exp_text = ""
        exp_span = row.select_one(".content-wrapper span")
        if exp_span:
            exp_text = exp_span.get_text(strip=True)

        min_exp, max_exp = _parse_experience(exp_text)

        # Salary range text (e.g., "₹5.5 L/yr - ₹6 L/yr")
        salary_el = row.select_one("p.salary-range")
        salary_text = salary_el.get_text(strip=True) if salary_el else ""
        min_sal, max_sal = _parse_salary_range(salary_text)

        # Datapoints
        dp_el = row.select_one("span.datapoints")
        dp_text = dp_el.get_text(strip=True) if dp_el else ""
        datapoints = _parse_datapoints(dp_text)

        results.append(
            {
                "job_role": role_name,
                "role_slug": role_slug,
                "role_id": role_id,
                "min_experience": min_exp,
                "max_experience": max_exp,
                "min_salary": min_sal,
                "max_salary": max_sal,
                "avg_salary": None,  # blurred in HTML
                "typical_min_salary": None,
                "typical_max_salary": None,
                "datapoints": datapoints,
            }
        )

    return results


def _parse_experience(text: str) -> tuple[int | None, int | None]:
    """Parse '0 - 8 years exp.' into (0, 8)."""
    match = re.search(r"(\d+)\s*[-–]\s*(\d+)", text)
    if match:
        return int(match.group(1)), int(match.group(2))
    return None, None


def _parse_salary_range(text: str) -> tuple[float | None, float | None]:
    """Parse '₹5.5 L/yr - ₹6 L/yr' into lakhs (550000, 600000)."""
    amounts = re.findall(r"₹?\s*([\d.]+)\s*([LKCr])", text, re.IGNORECASE)
    values = []
    for amount, unit in amounts:
        val = float(amount)
        unit = unit.upper()
        if unit == "L":
            val *= 100_000
        elif unit == "K":
            val *= 1_000
        elif unit == "C":
            val *= 10_000_000
        values.append(val)

    if len(values) >= 2:
        return values[0], values[1]
    if len(values) == 1:
        return values[0], values[0]
    return None, None


def _parse_datapoints(text: str) -> int | None:
    """Parse '(1.1L salaries)' or '(23K salaries)' into integer count."""
    match = re.search(r"([\d.]+)\s*([LK]?)", text, re.IGNORECASE)
    if not match:
        return None
    val = float(match.group(1))
    unit = match.group(2).upper()
    if unit == "L":
        val *= 100_000
    elif unit == "K":
        val *= 1_000
    return int(val)


# ---------------------------------------------------------------------------
# Pagination & metadata
# ---------------------------------------------------------------------------


def parse_total_pages(html: str) -> int:
    """Extract totalPages from __NUXT__ data for pagination."""
    match = re.search(r"totalPages\s*:\s*(\d+)", html)
    if match:
        return int(match.group(1))
    return 1


def parse_company_name_from_html(soup: BeautifulSoup) -> str:
    """Extract company name from the page title or header."""
    # Title format: "TCS Salaries by 9.8 Lakh+ Employees ..."
    title = soup.find("title")
    if title:
        text = title.get_text(strip=True)
        match = re.match(r"^(.+?)\s+Salaries?\s", text)
        if match:
            return match.group(1).strip()
    return ""


def parse_location_list(html: str, var_map: dict[str, str] | None = None) -> list[str]:
    """Extract available location filter slugs from __NUXT__ data.

    The locationFilterList contains objects like {Name:"Bangalore",UrlName:"bangalore"}.
    Supports both inline string values and variable references resolved via var_map.
    If var_map is not provided, attempts to extract it from the HTML via extract_nuxt_json().
    """
    # If no var_map provided, try to get one
    if var_map is None:
        nuxt = extract_nuxt_json(html)
        if nuxt:
            var_map = nuxt["_var_map"]

    # Find the locationFilterList block — use brace-counting for the outer []
    loc_key = "locationFilterList:"
    loc_idx = html.find(loc_key)
    if loc_idx == -1:
        return []

    bracket_open = html.index("[", loc_idx)

    # Brace-count to find matching ]
    depth = 0
    in_str = False
    esc = False
    qc = ""
    bi = bracket_open
    while bi < len(html):
        ch = html[bi]
        if esc:
            esc = False
            bi += 1
            continue
        if ch == "\\":
            esc = True
            bi += 1
            continue
        if in_str:
            if ch == qc:
                in_str = False
            bi += 1
            continue
        if ch in ('"', "'", "`"):
            in_str = True
            qc = ch
            bi += 1
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                break
        bi += 1

    block = html[bracket_open + 1 : bi]

    # First try: direct string values
    slugs = re.findall(r'UrlName\s*:\s*["\']([^"\']+)["\']', block)

    if not slugs:
        # Second try: resolve variable references for UrlName (allow JS identifier
        # characters such as `$` which appear in some minified pages).
        url_refs = re.findall(r"UrlName\s*:\s*([A-Za-z0-9_$]+)", block)
        if var_map:
            for ref in url_refs:
                val = var_map.get(ref, "")
                if val:
                    resolved = _coerce(val)
                    if isinstance(resolved, str) and resolved:
                        slugs.append(resolved)

    return slugs


# ---------------------------------------------------------------------------
# Role filtering
# ---------------------------------------------------------------------------


def matches_role_filter(job_role: str, keywords: frozenset[str]) -> bool:
    """Check if a job role matches any keyword in the filter set.

    Performs case-insensitive substring matching: returns True if any
    keyword appears anywhere in the lowercased job_role string.
    """
    if not job_role or not keywords:
        return False
    role_lower = job_role.lower()
    return any(kw in role_lower for kw in keywords)
