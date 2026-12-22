"""reach-bridge: job search over HTTP, used by the n8n workflow.

Routes:
    GET  /health   status per source, without searching
    GET  /sources  registered sources and which ones run by default
    POST /search   search, deduplicate and return normalized postings
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from adapters import DEFAULT_SOURCES, REGISTRY
from http_utils import make_client
from models import UNKNOWN_COMPANY, Job

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("reach-bridge")

API_KEY = os.getenv("BRIDGE_API_KEY", "").strip()

# Several default terms, because Brazilian internship ads do not share one
# vocabulary: each of these returns a different set.
DEFAULT_KEYWORDS = [
    "estágio desenvolvimento de software",
    "estágio desenvolvedor",
    "estagiário programação",
]

_state: dict[str, httpx.AsyncClient] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["client"] = make_client()
    if not API_KEY:
        log.warning("BRIDGE_API_KEY is empty: the service is open. Do not expose the port.")
    yield
    await _state["client"].aclose()


app = FastAPI(title="reach-bridge", version="1.0.0", lifespan=lifespan)


def require_key(x_api_key: str | None = Header(default=None)) -> None:
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")


class SearchRequest(BaseModel):
    keywords: list[str] = Field(default_factory=lambda: list(DEFAULT_KEYWORDS))
    sources: list[str] = Field(default_factory=lambda: list(DEFAULT_SOURCES))
    location: str = "Brazil"
    since_days: int = Field(default=7, ge=1, le=30)
    remote_only: bool = False
    limit_per_source: int = Field(default=25, ge=1, le=100)
    fetch_details: bool = True


def _dedup(jobs: list[Job]) -> list[Job]:
    """Drop repeats by canonical URL and by (title, company).

    The second key matters: the same posting shows up on LinkedIn and Gupy
    with completely different URLs.
    """
    seen_url: set[str] = set()
    seen_pair: set[tuple[str, str]] = set()
    out: list[Job] = []
    for job in jobs:
        pair = (job.title.casefold(), job.company.casefold())
        if job.dedup_key in seen_url:
            continue
        if job.company != UNKNOWN_COMPANY and pair in seen_pair:
            continue
        seen_url.add(job.dedup_key)
        seen_pair.add(pair)
        out.append(job)
    return out


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "auth_required": bool(API_KEY),
        "jina_api_key_set": bool(os.getenv("JINA_API_KEY", "").strip()),
        "sources": {
            name: {"default": name in DEFAULT_SOURCES, "requires_auth": mod.REQUIRES_AUTH}
            for name, mod in REGISTRY.items()
        },
    }


@app.get("/sources")
async def sources() -> dict:
    return {"available": sorted(REGISTRY), "default": DEFAULT_SOURCES}


@app.post("/search", dependencies=[Depends(require_key)])
async def search(req: SearchRequest) -> dict:
    unknown = [s for s in req.sources if s not in REGISTRY]
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"unknown source: {unknown}. Available: {sorted(REGISTRY)}",
        )

    client = _state["client"]
    tasks, labels = [], []
    for source in req.sources:
        for kw in req.keywords:
            tasks.append(
                REGISTRY[source].search(
                    client,
                    keywords=kw,
                    location=req.location,
                    since_days=req.since_days,
                    remote_only=req.remote_only,
                    limit=req.limit_per_source,
                    fetch_details=req.fetch_details,
                )
            )
            labels.append(source)

    results = await asyncio.gather(*tasks, return_exceptions=True)

    raw: list[Job] = []
    notes: dict[str, set[str]] = {s: set() for s in req.sources}
    by_source: dict[str, int] = {s: 0 for s in req.sources}

    for source, result in zip(labels, results):
        if isinstance(result, BaseException):
            log.exception("adapter %s failed", source, exc_info=result)
            notes[source].add(f"error: {type(result).__name__}")
            continue
        jobs, note = result
        raw.extend(jobs)
        by_source[source] += len(jobs)
        notes[source].add(note)

    deduped = _dedup(raw)
    return {
        "jobs": [j.to_dict() for j in deduped],
        "stats": {
            "total": len(deduped),
            "before_dedup": len(raw),
            "by_source": by_source,
            # Any note other than "ok" says why a source did not deliver.
            "notes": {s: sorted(n) for s, n in notes.items()},
            "keywords": req.keywords,
        },
    }
