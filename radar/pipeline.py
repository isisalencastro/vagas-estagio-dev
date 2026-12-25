"""One run of the radar: search, keep what is new, score it. Shared by the CLI and the web app."""

from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from . import scoring
from .collect import collect
from .store import Store


@dataclass
class Report:
    found: int | None  # None when n8n does not say
    unique: int | None
    new: int
    scored: int = 0
    warnings: list[str] = field(default_factory=list)
    scoring_error: str = ""


async def run(client: httpx.AsyncClient, store: Store, *, profile: str = "", max_score: int = 40, **search):
    """Without a profile, nothing is sent to the model."""
    result = await collect(client, **search)
    report = Report(result.before_dedup, len(result.jobs), store.add(result.jobs))
    report.warnings = [f"{s}: {note}" for s, notes in result.notes.items() for note in notes if note != "ok"]
    if not profile.strip():
        return report
    try:
        outcomes = await scoring.score_jobs(store.pending(max_score), profile)
    except scoring.ScoringUnavailable as exc:
        report.scoring_error = str(exc)
        return report
    for outcome in outcomes:
        if outcome.score:
            store.save_score(outcome.job, outcome.score, scoring.MODEL)
            report.scored += 1
        else:
            report.warnings.append(f"not scored: {outcome.job.title}: {outcome.error}")
    return report
