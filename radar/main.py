"""The HTTP service: the web interface, and the search API that the n8n workflow calls.

Routes:
    GET  /         web interface (its own API is under /api, see webapp.py)
    GET  /health   status per source, without searching
    GET  /sources  registered sources and which ones run by default
    POST /search   search, deduplicate and return normalized postings
"""

from __future__ import annotations

import logging
import os
import secrets
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field

from . import webapp
from .adapters import DEFAULT_SOURCES, REGISTRY
from .collect import DEFAULT_KEYWORDS, collect
from .http_utils import make_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("job-radar")

API_KEY = os.getenv("BRIDGE_API_KEY", "").strip()

_state: dict[str, httpx.AsyncClient] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not API_KEY:
        log.warning("BRIDGE_API_KEY is empty: the service is open. Do not expose the port.")
    async with make_client() as client:
        _state["client"] = client
        yield


app = FastAPI(title="job-radar", version="2.0.0", lifespan=lifespan)


def require_key(x_api_key: str = Header(default="")) -> None:
    if API_KEY and not secrets.compare_digest(x_api_key.encode(), API_KEY.encode()):
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")


def require_owner(request: Request, x_api_key: str = Header(default="")) -> None:
    """The interface reads personal data and can spend API credits.

    With no key it only answers to this computer's own names, so another
    website cannot reach it through DNS tricks.
    """
    require_key(x_api_key)
    if not API_KEY and request.url.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise HTTPException(
            status_code=403, detail="set BRIDGE_API_KEY to use the interface from another address"
        )


class SearchRequest(BaseModel):
    keywords: list[str] = Field(default_factory=lambda: list(DEFAULT_KEYWORDS), min_length=1, max_length=10)
    sources: list[str] = Field(default_factory=lambda: list(DEFAULT_SOURCES), min_length=1)
    location: str = "Brazil"
    since_days: int = Field(default=7, ge=1, le=30)
    remote_only: bool = False
    limit_per_source: int = Field(default=25, ge=1, le=100)
    fetch_details: bool = True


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
            status_code=400, detail=f"unknown source: {unknown}. Available: {sorted(REGISTRY)}"
        )
    result = await collect(_state["client"], **req.model_dump())
    return {
        "jobs": [job.to_dict() for job in result.jobs],
        "stats": {
            "total": len(result.jobs),
            "before_dedup": result.before_dedup,
            "by_source": result.by_source,
            "notes": result.notes,
            "keywords": req.keywords,
        },
    }


app.include_router(webapp.api, dependencies=[Depends(require_owner)])
app.include_router(webapp.pages)  # last: it has a catch-all route
