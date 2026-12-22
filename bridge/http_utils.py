"""HTTP helpers shared by the adapters.

* `fetch_html`: direct GET, for sources with a stable public endpoint.
* `fetch_jina`: GET through r.jina.ai, which renders the page and returns
  Markdown. Used where the raw HTML is an empty single-page app.
"""

from __future__ import annotations

import os
from urllib.parse import quote

import httpx

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

JINA_PREFIX = "https://r.jina.ai/"
TIMEOUT = httpx.Timeout(60.0, connect=15.0)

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


async def fetch_html(
    client: httpx.AsyncClient, url: str, *, params: dict | None = None
) -> str:
    r = await client.get(url, params=params)
    r.raise_for_status()
    return r.text


async def fetch_jina(client: httpx.AsyncClient, url: str) -> str:
    """Read a URL through Jina Reader. JINA_API_KEY is optional."""
    # Reader answers 403 to a browser User-Agent, while the shared client needs
    # one for LinkedIn, so it is overridden per request.
    headers = {"Accept": "text/plain", "User-Agent": "reach-bridge/1.0"}
    key = os.getenv("JINA_API_KEY", "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
        headers["X-Return-Format"] = "markdown"
        # Job pages load the list after the first paint.
        headers["X-Wait-For-Selector"] = "body"

    r = await client.get(JINA_PREFIX + quote(url, safe=":/?&=%"), headers=headers)
    r.raise_for_status()
    return r.text
