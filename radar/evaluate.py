"""Compare the scores with labelled postings."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .models import Job
from .scoring import Outcome


@dataclass
class Case:
    job: Job
    low: int
    high: int


def load(path: str | Path) -> tuple[str, list[Case]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = [
        Case(
            Job(company="Example", url=f"https://example.com/{i}", source="example", **case["job"]),
            *case["expected"],
        )
        for i, case in enumerate(data["cases"])
    ]
    return data["profile"], cases


def report(cases: list[Case], outcomes: list[Outcome], cut: int) -> dict:
    """Errors at the cut matter most: a false alarm wastes time, a miss loses a job."""
    in_range = false_alarms = misses = failed = 0
    wrong = []
    for case, outcome in zip(cases, outcomes, strict=True):
        if outcome.score is None:
            failed += 1
            wrong.append((case.job.title, f"expected {case.low} to {case.high}", outcome.error))
            continue
        got = outcome.score.score
        in_range += case.low <= got <= case.high
        false_alarms += got >= cut > case.high
        misses += got < cut <= case.low
        if not case.low <= got <= case.high:
            wrong.append((case.job.title, f"expected {case.low} to {case.high}", f"got {got}"))
    return {
        "cases": len(cases),
        "in_range": in_range,
        "false_alarms": false_alarms,
        "misses": misses,
        "failed": failed,
        "wrong": wrong,
    }
