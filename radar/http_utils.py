"""HTTP helpers shared by the adapters.

* `fetch_html`: direct GET, for sources with a stable public endpoint.
* `fetch_jina`: GET through r.jina.ai, which renders the page and returns
  Markdown. Used where the raw HTML is an empty single-page app.
"""

from __future__ import annotations

import asyncio
import os
from urllib.parse import quote

import httpx

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

JINA_PREFIX = "https://r.jina.ai/"
TIMEOUT = httpx.Timeout(60.0, connect=15.0)
RETRY_WAITS = (1, 4)  # seconds
MAX_WAIT = 20

# Signs of an anti-bot challenge page: content arrived, but not the postings.
_BLOCK_MARKERS = (
    "just a moment",
    "enable javascript and cookies",
    "checking your browser",
    "attention required",
    "access denied",
    "cf-chl",
)


def looks_blocked(text: str) -> bool:
    head = (text or "")[:2000].lower()
    return any(m in head for m in _BLOCK_MARKERS)


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"},
    )


async def _get(client: httpx.AsyncClient, url: str, **kwargs) -> httpx.Response:
    """GET that waits and tries again when the site is busy or the network fails."""
    for wait in (*RETRY_WAITS, None):
        try:
            r = await client.get(url, **kwargs)
        except httpx.TransportError:
            if wait is None:
                raise
        else:
            if wait is None or r.status_code not in (429, 502, 503, 504):
                r.raise_for_status()
                return r
            after = r.headers.get("retry-after", "")
            if after.isdigit():
                wait = min(int(after), MAX_WAIT)
        await asyncio.sleep(wait)
    raise AssertionError("unreachable")


async def fetch_html(client: httpx.AsyncClient, url: str, *, params: dict | None = None) -> str:
    return (await _get(client, url, params=params)).text


async def fetch_jina(client: httpx.AsyncClient, url: str) -> str:
    """Read a URL through Jina Reader. JINA_API_KEY is optional."""
    # Reader answers 403 to a browser User-Agent, while the shared client needs
    # one for LinkedIn, so it is overridden per request.
    headers = {"Accept": "text/plain", "User-Agent": "job-radar/2.0"}
    key = os.getenv("JINA_API_KEY", "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
        headers["X-Return-Format"] = "markdown"
        # Job pages load the list after the first paint.
        headers["X-Wait-For-Selector"] = "body"

    return (await _get(client, JINA_PREFIX + quote(url, safe=":/?&=%"), headers=headers)).text
