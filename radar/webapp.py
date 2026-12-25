"""The web interface and its API, on top of the same SQLite file the CLI uses."""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import n8n, pipeline
from .http_utils import make_client
from .models import Job
from .store import STATUSES, Store, data_dir

log = logging.getLogger("job-radar")
WEB = Path(__file__).parent / "web"
CSP = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"

api = APIRouter(prefix="/api")
pages = APIRouter(include_in_schema=False)
_run: dict = {"task": None, "report": None, "error": ""}


def open_store() -> Store:
    return Store(Path(os.getenv("JOB_RADAR_DB") or data_dir() / "jobs.db"))


def profile_file() -> Path:
    return Path(os.getenv("JOB_RADAR_DB") or data_dir() / "jobs.db").parent / "profile.md"


def read_profile() -> str:
    return profile_file().read_text(encoding="utf-8") if profile_file().exists() else ""


class RunRequest(BaseModel):
    keywords: list[str] = Field(default_factory=list, max_length=10)
    since_days: int = Field(default=7, ge=1, le=30)
    remote_only: bool = False
    score: bool = False


class Delivered(BaseModel):
    """One posting as the n8n workflow sends it, already scored."""

    title: str = Field(min_length=1, max_length=500)
    company: str = Field(default="", max_length=500)
    url: str = Field(pattern=r"^https?://", max_length=2000)
    source: str = Field(max_length=50)
    location: str = Field(default="", max_length=500)
    remote: bool = False
    posted_at: str | None = Field(default=None, max_length=40)
    found_at: str = Field(max_length=40)
    description: str = Field(default="", max_length=100_000)
    score: int | None = Field(default=None, ge=0, le=100)
    reason: str = Field(default="", max_length=5000)


class Delivery(BaseModel):
    jobs: list[Delivered] = Field(max_length=1000)


class StatusChange(BaseModel):
    status: Literal[STATUSES]


class Profile(BaseModel):
    text: str = Field(max_length=8000)


@api.get("/jobs")
def jobs() -> list[dict]:
    with open_store() as store:
        return [
            {k: row[k] for k in row.keys() if k != "key"} | {"remote": bool(row["remote"])}
            for row in store.everything()
        ]


@api.post("/jobs")
def receive_jobs(delivery: Delivery) -> dict:
    """The n8n workflow delivers its results here."""
    with open_store() as store:
        before, _ = store.counts()
        store.deliver(
            [
                (Job(**item.model_dump(exclude={"score", "reason"})), item.score, item.reason, "n8n")
                for item in delivery.jobs
            ]
        )
        after, _ = store.counts()
    return {"received": len(delivery.jobs), "new": after - before}


@api.get("/backend")
def backend() -> dict:
    """What does the work behind the button, and when n8n last delivered."""
    with open_store() as store:
        return {"n8n": bool(n8n.webhook_url()), "last_delivery": store.last_delivery()}


@api.patch("/jobs/{job_id}")
def change_status(job_id: int, change: StatusChange) -> dict:
    with open_store() as store:
        if not store.mark(job_id, change.status):
            raise HTTPException(404, "posting not found")
    return {"id": job_id, "status": change.status}


@api.get("/profile")
def get_profile() -> dict:
    return {"text": read_profile()}


@api.put("/profile")
def save_profile(profile: Profile) -> dict:
    profile_file().parent.mkdir(parents=True, exist_ok=True)
    profile_file().write_text(profile.text, encoding="utf-8")
    return {"text": profile.text}


async def _search(req: RunRequest) -> None:
    try:
        if n8n.webhook_url():
            options = {"since_days": req.since_days, "remote_only": req.remote_only}
            if req.keywords:
                options["keywords"] = req.keywords
            with open_store() as store:
                _run["report"] = asdict(await n8n.run(store, options))
            return
        async with make_client() as client:
            with open_store() as store:
                report = await pipeline.run(
                    client,
                    store,
                    profile=read_profile() if req.score else "",
                    keywords=req.keywords or None,
                    since_days=req.since_days,
                    remote_only=req.remote_only,
                )
        _run["report"] = asdict(report)
    except n8n.WorkflowError as exc:
        _run["error"] = str(exc)
    except Exception:
        log.exception("search failed")
        _run["error"] = "The search failed. The server log has the details."


def run_state() -> dict:
    task = _run["task"]
    return {"running": bool(task and not task.done()), "report": _run["report"], "error": _run["error"]}


@api.post("/run", status_code=202)
async def start_run(req: RunRequest) -> dict:
    """Start a search in the background. Only one at a time, so nothing is paid for twice."""
    if run_state()["running"]:
        raise HTTPException(409, "a search is already running")
    if req.score and not n8n.webhook_url() and not read_profile().strip():
        raise HTTPException(400, "write your profile before asking for scores")
    _run.update(report=None, error="", task=asyncio.create_task(_search(req)))
    return run_state()


@api.get("/run")
async def get_run() -> dict:
    return run_state()


@pages.get("/")
@pages.get("/{name}")
def page(request: Request, name: str = "index.html") -> FileResponse:
    if name not in {"index.html", "app.js", "style.css", "outfit.woff2", "icon.svg"}:
        raise HTTPException(404)
    headers = {
        "Content-Security-Policy": CSP,
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-cache",
    }
    return FileResponse(WEB / name, headers=headers)
