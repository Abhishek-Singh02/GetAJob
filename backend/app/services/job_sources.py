"""Job source discovery and fetching beyond classic job portals.

The portal scraper (JobSpy) only knows Indeed/Naukri/LinkedIn-style boards.
Most large companies publish roles on an Applicant Tracking System (ATS) or on
their own career site instead. This module:

* detects which ATS a company uses (Greenhouse, Lever, Ashby, SmartRecruiters,
  Workday, Jobvite, Recruitee, Personio, Teamtailor, Workable);
* turns a company domain into a concrete career/ATS board URL;
* fetches those boards and returns normalised job rows.

Every ATS exposes a public JSON endpoint, so no browser automation is needed.
"""

from __future__ import annotations

import html
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from bs4 import BeautifulSoup

from backend.app.services import ats_backends
from backend.app.services.http_client import (
    USER_AGENT,
    FetchError,
    NotModified,
    get_client,
)

logger = logging.getLogger(__name__)

__all__ = [
    "ATS_PATTERNS",
    "ATS_HOST_HINTS",
    "FetchError",
    "NotModified",
    "ScrapedJob",
    "board_root_url",
    "career_page_candidates",
    "detect_provider",
    "discover_sources",
    "fetch_career_page",
    "fetch_jobs",
    "normalise_slug",
    "provider_url",
]

# Where to look for a company's jobs, per ATS. The placeholder {slug} is the
# ATS board token (usually the company name or its Greenhouse/Lever token).
ATS_PATTERNS: list[tuple[str, str]] = [
    ("greenhouse", "https://boards.greenhouse.io/{slug}"),
    ("lever", "https://jobs.lever.co/{slug}"),
    ("ashby", "https://jobs.ashbyhq.com/{slug}"),
    ("smartrecruiters", "https://careers.smartrecruiters.com/{slug}"),
    ("workday", "https://{slug}.wd5.myworkdayjobs.com/en-US/External"),
    ("jobvite", "https://{slug}.jobs.jobvite.com"),
    ("recruitee", "https://{slug}.recruitee.com"),
    ("personio", "https://{slug}.jobs.personio.de"),
    ("teamtailor", "https://{slug}.teamtailor.com"),
    ("workable", "https://apply.workable.com/{slug}/"),
    ("jazzhr", "https://{slug}.jazzhr.com"),
    ("breezy", "https://{slug}.breezy.hr"),
]

# Domains that reveal the ATS from any URL on the page.
ATS_HOST_HINTS: dict[str, str] = {
    "greenhouse.io": "greenhouse",
    "lever.co": "lever",
    "ashbyhq.com": "ashby",
    "smartrecruiters.com": "smartrecruiters",
    "myworkdayjobs.com": "workday",
    "myworkdaysite.com": "workday",
    "jobvite.com": "jobvite",
    "recruitee.com": "recruitee",
    "personio.de": "personio",
    "personio.com": "personio",
    "teamtailor.com": "teamtailor",
    "workable.com": "workable",
    "jazzhr.com": "jazzhr",
    "breezy.hr": "breezy",
}

CAREER_PATHS = [
    "/careers",
    "/careers/jobs",
    "/jobs",
    "/join-us",
    "/open-positions",
    "/vacancies",
]

# HTML noise that should never be treated as a company name.
_GENERIC_TITLES = {
    "company",
    "the company",
    "about us",
    "about",
    "home",
    "careers",
    "jobs",
    "job openings",
    "open positions",
    "work with us",
    "join us",
    "join our team",
    "vacancies",
    "search jobs",
    "search",
}


@dataclass
class ScrapedJob:
    """A normalised job posting from any source."""

    title: str
    company: str
    url: str
    location: str = ""
    description: str = ""
    source: str = "career_page"
    date_posted: str | None = None
    is_remote: bool = False
    provider: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str = ""
    salary_period: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def as_row(self) -> dict[str, Any]:
        return {
            "site": self.source,
            "job_url": self.url,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "description": self.description,
            "date_posted": self.date_posted,
            "is_remote": self.is_remote,
            "salary_min": self.salary_min,
            "salary_max": self.salary_max,
            "salary_currency": self.salary_currency,
            "salary_period": self.salary_period,
        }


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(value))
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _html_to_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str) and "<" in value and ">" in value:
        soup = BeautifulSoup(value, "html.parser")
        return _clean_text(soup.get_text(" "))
    return _clean_text(value)


def _first(*values: Any) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
        if value not in (None, "", [], {}):
            return str(value)
    return ""


def _location_from(fields: dict[str, Any]) -> str:
    raw = None
    for key in ("location", "locations", "jobLocation", "office", "city"):
        value = fields.get(key)
        if value not in (None, "", [], {}):
            raw = value
            break

    if isinstance(raw, list):
        parts = []
        for entry in raw:
            if isinstance(entry, dict):
                parts.append(_first(entry.get("name"), entry.get("addressLocality"), entry.get("city")))
            else:
                parts.append(str(entry))
        raw = ", ".join(p for p in parts if p)
    elif isinstance(raw, dict):
        address = raw.get("address")
        if isinstance(address, list):
            address = address[0] if address else {}
        if isinstance(address, dict):
            raw = _first(
                raw.get("name"),
                address.get("addressLocality"),
                address.get("addressRegion"),
                address.get("addressCountry"),
            )
        else:
            raw = _first(raw.get("name"), raw.get("city"))
    return _clean_text(raw)


def _is_remote(location: str, description: str) -> bool:
    haystack = f"{location} {description[:400]}".lower()
    return any(token in haystack for token in ("remote", "work from home", "wfh", "anywhere"))


def normalise_slug(company: str) -> str:
    """Turn a company name into an ATS board token."""
    slug = re.sub(r"[^a-z0-9]+", "", str(company or "").lower())
    return slug


def detect_provider(url: str) -> str | None:
    """Return the ATS provider behind a URL, if any."""
    lowered = (url or "").lower()
    for host, provider in ATS_HOST_HINTS.items():
        if host in lowered:
            return provider
    return None


def provider_url(provider: str, slug: str) -> str | None:
    for name, template in ATS_PATTERNS:
        if name == provider and slug:
            return template.format(slug=slug)
    return None


def career_page_candidates(domain: str) -> list[str]:
    """Likely career-page URLs for a company domain."""
    domain = (domain or "").strip().lower()
    if not domain:
        return []
    if not domain.startswith("http"):
        domain = f"https://{domain}"
    domain = domain.rstrip("/")
    return [f"{domain}{path}" for path in CAREER_PATHS]


def discover_sources(domain: str, company: str, timeout: float = 10.0) -> list[dict[str, str]]:
    """
    Find the job boards for one company.

    Returns a list of {"kind", "provider", "name", "url"} dicts. ATS boards win
    over generic career pages because they expose structured listings. Only
    boards that actually respond are returned, so a company never accumulates
    dead guessed URLs.
    """
    domain = (domain or "").strip().lower()
    if not domain:
        return []

    results: list[dict[str, str]] = []
    slug = normalise_slug(company or domain.split(".")[0])

    # 1. Probe the company's own pages for ATS links.
    try:
        for candidate in career_page_candidates(domain)[:2]:
            try:
                resp = get_client().get_sync(candidate, timeout=timeout)
            except Exception:  # noqa: BLE001
                continue
            if resp.status_code != 200:
                continue
            results.extend(_sources_from_html(resp.text, company, domain))
            if results:
                break
    except Exception as e:  # noqa: BLE001
        logger.debug("Career page discovery failed for %s: %s", domain, e)

    if results:
        return _dedupe_sources(results)

    # 2. The ats-scrapers company directory knows which board a company uses.
    directory = _directory_sources(company, slug)
    if directory:
        return _dedupe_sources(directory)

    # 3. Fall back to guessing the well-known ATS board URLs, but only keep
    #    the ones that answer with a real board. A guess that 404s (or
    #    redirects to an empty board) is noise, not a source.
    guessed: list[dict[str, str]] = []
    for provider in ("greenhouse", "lever", "ashby"):
        url = provider_url(provider, slug)
        if not url:
            continue
        if not _board_exists(url, provider, timeout):
            continue
        guessed.append(
            {
                "kind": "ats",
                "provider": provider,
                "name": f"{company or domain} ({provider})",
                "url": url,
            }
        )
    return guessed[:3]


def _directory_sources(company: str, slug: str) -> list[dict[str, str]]:
    """Ask the ats-scrapers directory which board a company publishes on."""
    if not ats_backends.available():
        return []
    try:
        entries = ats_backends.find_company(company or slug, limit=3)
    except Exception as e:  # noqa: BLE001
        logger.debug("Company directory lookup failed for %s: %s", company, e)
        return []

    found: list[dict[str, str]] = []
    for entry in entries:
        if not entry.url:
            continue
        found.append(
            {
                "kind": "ats",
                "provider": entry.ats,
                "name": f"{entry.name or company} ({entry.ats})",
                "url": entry.url,
            }
        )
    return found[:3]


def _board_exists(url: str, provider: str, timeout: float) -> bool:
    """True when a guessed ATS board URL resolves to a real board."""
    try:
        resp = get_client().get_sync(url, timeout=timeout)
    except Exception:  # noqa: BLE001
        return False
    if resp.status_code >= 400:
        return False
    if provider == "lever":
        # Lever answers 200 with an empty list for unknown boards.
        try:
            payload = resp.json()
        except Exception:  # noqa: BLE001
            return False
        return isinstance(payload, list) and bool(payload)
    if provider == "ashby":
        try:
            payload = resp.json()
        except Exception:  # noqa: BLE001
            return False
        return isinstance(payload, dict) and bool(payload.get("jobs"))
    if provider == "greenhouse":
        try:
            payload = resp.json()
        except Exception:  # noqa: BLE001
            return False
        return isinstance(payload, dict) and bool(payload.get("jobs"))
    return True


def board_root_url(provider: str, url: str) -> str:
    """
    Normalise a link to an ATS job page into the board root, so we fetch the
    whole board instead of one posting.
    """
    match = re.match(r"https?://([^/]+)(/[^?#]*)", url or "")
    if not match:
        return url
    host = match.group(1)
    path = match.group(2) or ""

    if provider == "greenhouse":
        for prefix in ("boards.greenhouse.io", "job-boards.greenhouse.io"):
            if host.endswith(prefix):
                slug = path.strip("/").split("/")[0]
                if slug:
                    return f"https://{host}/{slug}"
        return url
    if provider == "lever":
        if host.endswith("lever.co"):
            slug = path.strip("/").split("/")[0]
            if slug:
                return f"https://jobs.lever.co/{slug}"
        return url
    if provider == "ashby":
        if host.endswith("ashbyhq.com"):
            slug = path.strip("/").split("/")[0]
            if slug:
                return f"https://jobs.ashbyhq.com/{slug}"
        return url
    if provider == "smartrecruiters":
        slug = path.strip("/").split("/")[0]
        if slug:
            return f"https://careers.smartrecruiters.com/{slug}"
        return url
    if provider == "workday":
        return url
    if provider == "recruitee":
        slug = path.strip("/").split("/")[0]
        if slug:
            return f"https://{slug}.recruitee.com"
        return url
    if provider == "teamtailor":
        slug = path.strip("/").split("/")[0]
        if slug:
            return f"https://{slug}.teamtailor.com"
        return url
    if provider == "workable":
        slug = path.strip("/").strip("/").split("/")[0]
        if slug:
            return f"https://apply.workable.com/{slug}/"
        return url
    if provider == "jazzhr":
        slug = path.strip("/").split("/")[0]
        if slug:
            return f"https://{slug}.jazzhr.com"
        return url
    if provider == "breezy":
        slug = path.strip("/").split("/")[0]
        if slug:
            return f"https://{slug}.breezy.hr"
        return url
    if provider == "personio":
        slug = path.strip("/").split("/")[0]
        if slug:
            return f"https://{slug}.jobs.personio.de"
        return url
    return url


def _sources_from_html(html: str, company: str, domain: str) -> list[dict[str, str]]:
    """Extract ATS/career links from a company page."""
    soup = BeautifulSoup(html, "html.parser")
    found: list[dict[str, str]] = []
    seen: set[str] = set()

    for link in soup.find_all("a", href=True):
        href = link["href"].strip()
        if not href or href.startswith("#") or href.startswith("mailto:"):
            continue
        if href.startswith("/"):
            href = f"https://{domain}{href}"
        provider = detect_provider(href)
        if provider:
            board_url = board_root_url(provider, href)
            if board_url in seen:
                continue
            seen.add(board_url)
            found.append(
                {
                    "kind": "ats",
                    "provider": provider,
                    "name": f"{company or domain} ({provider})",
                    "url": board_url,
                }
            )
            if len(found) >= 3:
                return found

    # No ATS link: keep the page itself as a generic career page source.
    if soup.find(string=re.compile(r"job|opening|position|vacanc", re.I)):
        canonical = soup.find("link", rel="canonical")
        url = None
        if canonical and canonical.get("href"):
            href = canonical["href"].strip()
            # A canonical link pointing at another site (a product page, a
            # partner site) is not a career page for this company.
            if href.startswith(domain) or domain.split(".")[0] in href:
                url = href
        if not url:
            url = f"https://{domain}/careers"
        if url not in seen:
            found.append(
                {
                    "kind": "career_page",
                    "provider": "generic",
                    "name": f"{company or domain} careers",
                    "url": url,
                }
            )
    return found


def _dedupe_sources(sources: Iterable[dict[str, str]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for source in sources:
        key = (source.get("provider", ""), source.get("url", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(source)
    return out


# ---------------------------------------------------------------------------
# Fetchers
# ---------------------------------------------------------------------------
def fetch_greenhouse(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    token = board.rstrip("/").split("/")[-1]
    url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
    data = _get_json(url, timeout)
    jobs = []
    for entry in data.get("jobs", []) if isinstance(data, dict) else []:
        location = _clean_text(entry.get("location", {}).get("name"))
        description = _html_to_text(entry.get("content"))
        jobs.append(
            ScrapedJob(
                title=_clean_text(entry.get("title")),
                company=_clean_text(entry.get("company_name")) or token,
                url=_first(entry.get("absolute_url"), entry.get("url")),
                location=location,
                description=description,
                source="greenhouse",
                provider="greenhouse",
                is_remote=_is_remote(location, description),
            )
        )
    return jobs


def fetch_lever(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    token = board.rstrip("/").split("/")[-1]
    url = f"https://api.lever.co/v0/postings/{token}?mode=json"
    data = _get_json(url, timeout)
    jobs = []
    for entry in data if isinstance(data, list) else []:
        categories = entry.get("categories") or {}
        location = _clean_text(categories.get("location"))
        description = _html_to_text(entry.get("descriptionPlain") or entry.get("description"))
        extra = _html_to_text(entry.get("additionalPlain"))
        jobs.append(
            ScrapedJob(
                title=_clean_text(entry.get("text")),
                company=_clean_text(categories.get("team")) or token,
                url=_first(entry.get("hostedUrl"), entry.get("applyUrl")),
                location=location,
                description=f"{description} {extra}".strip(),
                source="lever",
                provider="lever",
                is_remote=_is_remote(location, description),
            )
        )
    return jobs


def fetch_ashby(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    token = board.rstrip("/").split("/")[-1]
    url = f"https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=true"
    data = _get_json(url, timeout)
    jobs = []
    for entry in data.get("jobs", []) if isinstance(data, dict) else []:
        location = _clean_text(entry.get("location"))
        description = _html_to_text(
            entry.get("descriptionHtml") or entry.get("descriptionPlain") or entry.get("description")
        )
        jobs.append(
            ScrapedJob(
                title=_clean_text(entry.get("title")),
                company=_clean_text(entry.get("companyName")) or token,
                url=_first(entry.get("jobUrl"), entry.get("applyUrl")),
                location=location,
                description=description,
                source="ashby",
                provider="ashby",
                is_remote=_is_remote(location, description),
            )
        )
    return jobs


def fetch_smartrecruiters(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    slug = board.rstrip("/").split("/")[-1]
    url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100"
    data = _get_json(url, timeout)
    jobs = []
    for entry in data.get("content", []) if isinstance(data, dict) else []:
        location = _clean_text(entry.get("location", {}).get("city"))
        country = _clean_text(entry.get("location", {}).get("country"))
        full_location = ", ".join(p for p in (location, country) if p)
        description = _html_to_text(entry.get("sections", {}).get("companyDescription"))
        ref = _first(entry.get("ref"), entry.get("hostedUrl"))
        job_url = ref if ref.startswith("http") else f"https://jobs.smartrecruiters.com/{slug}/{ref}"
        jobs.append(
            ScrapedJob(
                title=_clean_text(entry.get("name")),
                company=_clean_text(entry.get("companyName")) or slug,
                url=job_url,
                location=full_location,
                description=description,
                source="smartrecruiters",
                provider="smartrecruiters",
                is_remote=_is_remote(full_location, description),
            )
        )
    return jobs


def fetch_recruitee(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    slug = board.rstrip("/").split("/")[-1]
    url = f"https://{slug}.recruitee.com/api/offers/"
    data = _get_json(url, timeout)
    jobs = []
    for entry in data.get("offers", []) if isinstance(data, dict) else []:
        location = _clean_text(entry.get("location"))
        description = _html_to_text(entry.get("description"))
        jobs.append(
            ScrapedJob(
                title=_clean_text(entry.get("title")),
                company=_clean_text(entry.get("company_name")) or slug,
                url=_first(entry.get("career_url"), entry.get("url")),
                location=location,
                description=description,
                source="recruitee",
                provider="recruitee",
                is_remote=_is_remote(location, description),
            )
        )
    return jobs


def fetch_personio(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    slug = board.rstrip("/").split("/")[-1]
    url = f"https://{slug}.jobs.personio.de/xml"
    resp = _get_text(url, timeout)
    if not resp:
        return []
    soup = BeautifulSoup(resp, "xml")
    jobs = []
    for entry in soup.find_all("job"):
        location = _clean_text(entry.find("location").get_text()) if entry.find("location") else ""
        description = _html_to_text(entry.find("description").get_text()) if entry.find("description") else ""
        jobs.append(
            ScrapedJob(
                title=_clean_text(entry.find("title").get_text()) if entry.find("title") else "",
                company=_clean_text(entry.find("company").get_text()) or slug,
                url=_first(entry.find("url").get_text() if entry.find("url") else ""),
                location=location,
                description=description,
                source="personio",
                provider="personio",
                is_remote=_is_remote(location, description),
            )
        )
    return jobs


def fetch_teamtailor(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    slug = board.rstrip("/").split("/")[-1]
    url = f"https://{slug}.teamtailor.com/jobs.json?per_page=100"
    data = _get_json(url, timeout)
    jobs = []
    for entry in data.get("jobs", []) if isinstance(data, dict) else []:
        location = _clean_text(entry.get("location"))
        description = _html_to_text(entry.get("description"))
        jobs.append(
            ScrapedJob(
                title=_clean_text(entry.get("title")),
                company=_clean_text(entry.get("company_name")) or slug,
                url=_first(entry.get("url"), entry.get("absolute_url")),
                location=location,
                description=description,
                source="teamtailor",
                provider="teamtailor",
                is_remote=_is_remote(location, description),
            )
        )
    return jobs


def fetch_workable(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    slug = board.rstrip("/").strip("/").split("/")[-1]
    url = f"https://apply.workable.com/api/v3/accounts/{slug}/jobs"
    data = _get_json(url, timeout)
    entries = data if isinstance(data, list) else data.get("jobs", []) if isinstance(data, dict) else []
    jobs = []
    for entry in entries:
        location = _clean_text(entry.get("location"))
        description = _html_to_text(entry.get("description"))
        jobs.append(
            ScrapedJob(
                title=_clean_text(entry.get("title")),
                company=_clean_text(entry.get("client_name")) or slug,
                url=_first(entry.get("url"), entry.get("short_url")),
                location=location,
                description=description,
                source="workable",
                provider="workable",
                is_remote=_is_remote(location, description),
            )
        )
    return jobs


def fetch_jazzhr(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    """JazzHR boards embed their listings as JSON inside the careers page."""
    slug = board.rstrip("/").split("/")[-1]
    url = f"https://{slug}.jazzhr.com/api/v1/boards/{slug}/jobs"
    data = _get_json(url, timeout)
    jobs = []
    for entry in data.get("jobs", []) if isinstance(data, dict) else []:
        location = _clean_text(entry.get("location"))
        description = _html_to_text(entry.get("description"))
        jobs.append(
            ScrapedJob(
                title=_clean_text(entry.get("name") or entry.get("title")),
                company=_clean_text(entry.get("company")) or slug,
                url=_first(entry.get("absolute_url"), entry.get("url")),
                location=location,
                description=description,
                source="jazzhr",
                provider="jazzhr",
                is_remote=_is_remote(location, description),
            )
        )
    if jobs:
        return jobs
    return _fetch_career_page_links(board, slug, provider="jazzhr")


def fetch_breezy(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    """Breezy HR exposes a public JSON jobs endpoint."""
    slug = board.rstrip("/").split("/")[-1]
    url = f"https://{slug}.breezy.hr/json"
    data = _get_json(url, timeout)
    jobs = []
    for entry in data if isinstance(data, list) else []:
        location = _clean_text(entry.get("location", {}).get("name"))
        description = _html_to_text(entry.get("description"))
        jobs.append(
            ScrapedJob(
                title=_clean_text(entry.get("name")),
                company=_clean_text(entry.get("company_name")) or slug,
                url=_first(entry.get("url"), entry.get("absolute_url")),
                location=location,
                description=description,
                source="breezy",
                provider="breezy",
                is_remote=_is_remote(location, description),
            )
        )
    if jobs:
        return jobs
    return _fetch_career_page_links(board, slug, provider="breezy")


def fetch_workday(board: str, timeout: float = 12.0) -> list[ScrapedJob]:
    """
    Workday boards expose a JSON endpoint that needs the tenant and site
    names, which we read from the board page itself.
    """
    host = board.split("/")[2] if "//" in board else board
    tenant = host.split(".")[0]
    site = tenant
    url = (
        f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
        "?limit=20&offset=0"
    )
    data = _get_json(url, timeout)
    jobs = []
    for entry in data.get("jobPostings", []) if isinstance(data, dict) else []:
        title = _clean_text(entry.get("title"))
        external_path = entry.get("externalPath")
        job_url = f"https://{host}{external_path}" if external_path else board
        location = _clean_text(
            entry.get("locationsText") or entry.get("additionalLocations", {}).get("locationsText")
        )
        jobs.append(
            ScrapedJob(
                title=title,
                company=tenant,
                url=job_url,
                location=location,
                description="",
                source="workday",
                provider="workday",
                is_remote=_is_remote(location, ""),
            )
        )
    return jobs


# Anchor text that is navigation, not a job title.
_NOT_A_JOB_TITLE = re.compile(
    r"^(view|see|explore|browse|search|apply|learn more|read more|more|all|featured|"
    r"current|open|openings|positions|jobs|vacancies|careers|join|why|who|about|"
    r"contact|locations?|teams?|life|benefits?|culture|values|perks?|news|blog|"
    r"home|back|next|previous|more info|details?|us openings|uk openings|"
    r"india openings|australia openings|japan openings)$",
    re.I,
)


def _looks_like_job_detail_link(href: str, text: str) -> bool:
    """
    A job link points at one posting, not at a listing or a nav item.

    Career pages use a few common URL shapes for postings:
    /jobs/<slug>, /job/<slug>, /careers/<slug>, /openings/<slug>,
    /position/<slug>, /vacancy/<slug>, /<slug>-job(s)/<id>, and often a
    trailing numeric id.
    """
    if _NOT_A_JOB_TITLE.match(text.strip()):
        return False
    if len(text) < 4 or len(text) > 120:
        return False
    if not re.search(
        r"engineer|developer|designer|manager|analyst|scientist|architect|consultant|"
        r"specialist|lead|senior|junior|intern|associate|director|president|"
        r"programmer|tester|devops|sre|qa|ux|ui|product|marketing|sales|"
        r"recruiter|hr|finance|account|operations|support|technician|"
        r"researcher|writer|content|designer|executive|officer|head of|"
        r"software|full\s*stack|front\s*end|back\s*end|react|node|python|java|",
        text,
        re.I,
    ):
        return False

    path = re.sub(r"^https?://[^/]+", "", href or "")
    path = path.split("?")[0].split("#")[0]
    segments = [s for s in path.split("/") if s]
    if not segments:
        return False
    last = segments[-1].lower()
    if last in ("jobs", "job", "careers", "career", "openings", "positions", "vacancies"):
        return False
    if re.fullmatch(r"\d+", last):
        return len(segments) > 1 and segments[-2].lower() in (
            "jobs",
            "job",
            "careers",
            "openings",
            "positions",
            "vacancies",
            "posting",
            "postings",
        )
    if any(
        seg.lower()
        in ("jobs", "job", "careers", "openings", "positions", "vacancies", "posting", "postings")
        for seg in segments[:-1]
    ):
        return True
    return bool(re.search(r"[-_](job|jobs|position|vacancy|opening)s?[-_]?\d*$", last))


def _fetch_career_page_links(url: str, company: str, provider: str = "generic") -> list[ScrapedJob]:
    """Fallback for ATS boards without a clean JSON API: scrape job links."""
    html = _get_text(url, 12.0)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    jobs: list[ScrapedJob] = []
    seen: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        text = _clean_text(anchor.get_text(" "))
        if not href or not text or href in seen:
            continue
        if not re.search(r"job|role|position|opening|vacanc|engineer|developer|designer|manager", text, re.I):
            continue
        if href.startswith("/"):
            base = re.match(r"https?://[^/]+", url)
            href = f"{base.group(0)}{href}" if base else href
        if not href.startswith("http"):
            continue
        seen.add(href)
        jobs.append(
            ScrapedJob(
                title=text,
                company=company,
                url=href,
                location="",
                description="",
                source=provider,
                provider=provider,
            )
        )
        if len(jobs) >= 50:
            break
    return jobs


def fetch_career_page(url: str, timeout: float = 12.0) -> list[ScrapedJob]:
    """
    Generic career page: read JSON-LD JobPosting blocks when present, else
    fall back to scanning anchor tags that look like individual postings.
    """
    html = _get_text(url, timeout)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    jobs: list[ScrapedJob] = []

    for script in soup.find_all("script", type="application/ld+json"):
        try:
            payload = json.loads(script.string or "{}")
        except (json.JSONDecodeError, TypeError):
            continue
        for block in _iter_ld_blocks(payload):
            if str(block.get("@type", "")).lower() != "jobposting":
                continue
            title = _clean_text(block.get("title"))
            link = _first(block.get("url"), block.get("sameAs"))
            if not title or not link:
                continue
            location = _location_from(block)
            description = _html_to_text(block.get("description"))
            company = _clean_text(
                (block.get("hiringOrganization") or {}).get("name")
                if isinstance(block.get("hiringOrganization"), dict)
                else ""
            )
            jobs.append(
                ScrapedJob(
                    title=title,
                    company=company,
                    url=link,
                    location=location,
                    description=description,
                    source="career_page",
                    provider="generic",
                    is_remote=_is_remote(location, description),
                )
            )
    if jobs:
        return jobs

    company = _company_from_page(soup)
    seen: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        text = _clean_text(anchor.get_text(" "))
        if not href or not text or href in seen:
            continue
        if href.startswith("/"):
            base = re.match(r"https?://[^/]+", url)
            href = f"{base.group(0)}{href}" if base else href
        if not href.startswith("http"):
            continue
        if not _looks_like_job_detail_link(href, text):
            continue
        seen.add(href)
        jobs.append(
            ScrapedJob(
                title=text,
                company=company,
                url=href,
                location="",
                description="",
                source="career_page",
                provider="generic",
            )
        )
        if len(jobs) >= 50:
            break
    return jobs


def _iter_ld_blocks(payload: Any) -> Iterable[dict]:
    if isinstance(payload, dict):
        if "@graph" in payload:
            for entry in payload.get("@graph") or []:
                yield from _iter_ld_blocks(entry)
        elif "@type" in payload:
            yield payload
        else:
            for value in payload.values():
                yield from _iter_ld_blocks(value)
    elif isinstance(payload, list):
        for entry in payload:
            yield from _iter_ld_blocks(entry)


def _company_from_page(soup: BeautifulSoup) -> str:
    for selector in ("h1", "h2", "[class*=logo]", "title"):
        node = soup.select_one(selector)
        if node:
            text = _clean_text(node.get_text(" "))
            if text and text.lower() not in _GENERIC_TITLES and len(text) < 80:
                return text
    og = soup.find("meta", property="og:site_name")
    if og and og.get("content"):
        return _clean_text(og["content"])
    return ""


def _get_json(url: str, timeout: float) -> Any:
    text = _get_text(url, timeout)
    if not text:
        raise FetchError(f"No response from {url}")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise FetchError(f"Invalid JSON from {url}: {e}") from e


def _get_text(url: str, timeout: float) -> str:
    response = get_client().get_sync(url, timeout=timeout)
    if not response.text:
        raise FetchError(f"No response from {url}")
    return response.text


FETCHERS = {
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
    "smartrecruiters": fetch_smartrecruiters,
    "recruitee": fetch_recruitee,
    "personio": fetch_personio,
    "teamtailor": fetch_teamtailor,
    "workable": fetch_workable,
    "workday": fetch_workday,
    "jazzhr": fetch_jazzhr,
    "breezy": fetch_breezy,
}

# ATS types the native readers handle; anything else goes to ats-scrapers.
NATIVE_PROVIDERS = frozenset(FETCHERS)

# Boards where the ats-scrapers backend beats the native reader: Workday's
# native endpoint returns 20 postings with no pagination.
ATS_FIRST_PROVIDERS = frozenset({"workday"})


def fetch_jobs(
    url: str,
    provider: str | None = None,
    timeout: float = 12.0,
    ats_type: str | None = None,
    ats_slug: str | None = None,
) -> list[ScrapedJob]:
    """
    Fetch jobs from one source URL, picking the right ATS parser.

    The native reader wins when we have one for the provider: it is faster,
    understands the payload fully and supports conditional requests. When the
    native reader fails, the ats-scrapers backend takes over for the long tail
    of ATS platforms. Raises FetchError when the board cannot be read.
    """
    provider = provider or detect_provider(url) or "generic"

    try:
        if provider in ATS_FIRST_PROVIDERS:
            resolved = (
                (ats_type, ats_slug)
                if ats_type and ats_slug
                else (ats_backends.resolve(url) if ats_backends.available() else None)
            )
            if resolved:
                jobs = _fetch_with_backend(resolved[0], resolved[1], timeout)
                if jobs is not None:
                    return jobs

        fetcher = FETCHERS.get(provider)
        native_error: FetchError | None = None
        if fetcher:
            try:
                jobs = fetcher(url, timeout=timeout)
                if jobs:
                    return jobs
                logger.debug("Native %s reader returned nothing for %s", provider, url)
            except NotModified:
                return []
            except FetchError as e:
                native_error = e
            except Exception as e:  # noqa: BLE001
                native_error = FetchError(f"Fetcher {provider} failed for {url}: {e}")

        if ats_type and ats_slug:
            jobs = _fetch_with_backend(ats_type, ats_slug, timeout)
            if jobs is not None:
                return jobs
        else:
            resolved = ats_backends.resolve(url) if ats_backends.available() else None
            if resolved:
                jobs = _fetch_with_backend(resolved[0], resolved[1], timeout)
                if jobs is not None:
                    return jobs

        if native_error is not None:
            raise native_error
        return fetch_career_page(url, timeout=timeout)
    except NotModified:
        return []


def _fetch_with_backend(
    ats_type: str,
    ats_slug: str,
    timeout: float,
) -> list[ScrapedJob] | None:
    """Read a board through ats-scrapers; None when it cannot handle the board."""
    if not ats_backends.available():
        return None

    try:
        rows = ats_backends.fetch(ats_type, ats_slug, timeout=max(timeout, 30.0))
    except Exception as e:  # noqa: BLE001
        logger.debug("ats-scrapers could not read %s (%s): %s", ats_slug, ats_type, e)
        return None

    jobs: list[ScrapedJob] = []
    for row in rows:
        url_value = str(row.get("url") or "")
        if not url_value:
            continue
        location = _clean_text(row.get("location"))
        description = _html_to_text(row.get("description"))
        period = str(row.get("salary_period") or "").lower()
        jobs.append(
            ScrapedJob(
                title=_clean_text(row.get("title")),
                company=_clean_text(row.get("company")) or ats_slug,
                url=url_value,
                location=location,
                description=description,
                source=ats_type,
                provider=ats_type,
                is_remote=bool(row.get("is_remote")) or _is_remote(location, description),
                date_posted=row.get("date_posted"),
                salary_min=row.get("salary_min"),
                salary_max=row.get("salary_max"),
                salary_currency=str(row.get("salary_currency") or ""),
                salary_period=period,
                extra={
                    "ats_type": ats_type,
                    "ats_slug": ats_slug,
                },
            )
        )
    return jobs
