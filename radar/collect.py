"""Search every source in parallel, then deduplicate. Used by the API and the CLI."""

from __future__ import annotations

import asyncio
import logging
import unicodedata
from dataclasses import dataclass, field

import httpx

from .adapters import DEFAULT_SOURCES, REGISTRY
from .models import UNKNOWN_COMPANY, Job

log = logging.getLogger("job-radar")

# Several default terms, because Brazilian internship ads do not share one
# vocabulary: each of these returns a different set.
DEFAULT_KEYWORDS = [
    "estágio desenvolvimento de software",
    "estágio desenvolvedor",
    "estagiário programação",
]


@dataclass
class Result:
    jobs: list[Job]
    before_dedup: int
    by_source: dict[str, int]
    notes: dict[str, list[str]] = field(default_factory=dict)


def _plain(text: str) -> str:
    """Lower case without accents, so "Estágio" and "ESTAGIO" match."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def dedup(jobs: list[Job]) -> list[Job]:
    """Drop repeats by canonical URL and by (title, company).

    The second key matters: the same posting shows up on LinkedIn and Gupy
    with completely different URLs.
    """
    seen: set = set()
    out: list[Job] = []
    for job in jobs:
        keys = {job.dedup_key}
        if job.company != UNKNOWN_COMPANY:
            keys.add((_plain(job.title), _plain(job.company)))
        if keys & seen:
            continue
        seen |= keys
        out.append(job)
    return out


async def collect(
    client: httpx.AsyncClient,
    *,
    keywords: list[str] | None = None,
    sources: list[str] | None = None,
    location: str = "Brazil",
    since_days: int = 7,
    remote_only: bool = False,
    limit_per_source: int = 25,
    fetch_details: bool = True,
) -> Result:
    keywords, sources = keywords or DEFAULT_KEYWORDS, sources or DEFAULT_SOURCES
    pairs = [(source, keyword) for source in sources for keyword in keywords]
    results = await asyncio.gather(
        *(
            REGISTRY[source].search(
                client,
                keywords=keyword,
                location=location,
                since_days=since_days,
                remote_only=remote_only,
                limit=limit_per_source,
                fetch_details=fetch_details,
            )
            for source, keyword in pairs
        ),
        return_exceptions=True,
    )

    raw: list[Job] = []
    by_source = dict.fromkeys(sources, 0)
    notes: dict[str, set[str]] = {s: set() for s in sources}
    for (source, _), result in zip(pairs, results, strict=True):
        if isinstance(result, BaseException):
            log.error("adapter %s failed", source, exc_info=result)
            notes[source].add(f"error: {type(result).__name__}")
            continue
        jobs, note = result
        raw.extend(jobs)
        by_source[source] += len(jobs)
        notes[source].add(note)

    # Any note other than "ok" says why a source did not deliver.
    return Result(dedup(raw), len(raw), by_source, {s: sorted(n) for s, n in notes.items()})
