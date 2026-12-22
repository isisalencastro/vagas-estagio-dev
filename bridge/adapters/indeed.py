"""Indeed Brazil: best effort, usually blocked by Cloudflare.

This adapter never invents a result. When it hits the challenge page it returns
an empty list and a note with the reason, which reaches the /search response.
JINA_API_KEY improves the odds, without a guarantee.
"""

from __future__ import annotations

from urllib.parse import urlencode

import httpx

from http_utils import fetch_jina, looks_blocked
from markdown_utils import iter_links
from models import UNKNOWN_COMPANY, Job, detect_remote

NAME = "indeed"
REQUIRES_AUTH = False

BASE = "https://br.indeed.com/jobs"
_JOB_URL_RE = r"https://br\.indeed\.com/(?:viewjob\?jk=|rc/clk\?jk=)[^)\s]+"

BLOCKED_NOTE = (
    "blocked by Cloudflare: set JINA_API_KEY to try the Reader tier that "
    "renders JavaScript"
)


async def search(
    client: httpx.AsyncClient,
    *,
    keywords: str,
    location: str = "Brasil",
    since_days: int = 7,
    remote_only: bool = False,
    limit: int = 25,
    fetch_details: bool = True,
) -> tuple[list[Job], str]:
    query = {"q": keywords, "l": location, "fromage": max(since_days, 1)}
    if remote_only:
        query["sc"] = "0kf:attr(DSQF7)"  # Indeed "remote" filter
    url = f"{BASE}?{urlencode(query)}"

    try:
        md = await fetch_jina(client, url)
    except httpx.HTTPError as exc:
        return [], f"could not read Indeed: {type(exc).__name__}"

    if looks_blocked(md):
        return [], BLOCKED_NOTE

    jobs: list[Job] = []
    for text, job_url in iter_links(md, _JOB_URL_RE):
        title = text.strip()
        if not title:
            continue
        jobs.append(
            Job(
                title=title,
                company=UNKNOWN_COMPANY,
                url=job_url.split("&")[0],
                source=NAME,
                remote=detect_remote(title),
            )
        )

    if remote_only:
        jobs = [j for j in jobs if j.remote]
    note = "ok" if jobs else "page loaded but no card was recognized"
    return jobs[:limit], note
