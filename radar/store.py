"""Postings already seen, in a local SQLite file."""

from __future__ import annotations

import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from .models import Job
from .scoring import Score

STATUSES = ("new", "saved", "applied", "interview", "offer", "rejected", "dismissed")

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY,
    key         TEXT NOT NULL UNIQUE,
    title       TEXT NOT NULL,
    company     TEXT NOT NULL,
    url         TEXT NOT NULL,
    source      TEXT NOT NULL,
    location    TEXT NOT NULL,
    remote      INTEGER NOT NULL,
    posted_at   TEXT,
    found_at    TEXT NOT NULL,
    description TEXT NOT NULL,
    score       INTEGER,
    reason      TEXT,
    model       TEXT,
    status      TEXT NOT NULL DEFAULT 'new' CHECK (status IN {STATUSES})
);
CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS jobs_score ON jobs (score DESC);
"""


def data_dir() -> Path:
    return Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "job-radar"


class Store:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc) -> None:
        self.db.close()

    def add(self, jobs: list[Job]) -> int:
        """Save postings not seen before and return how many were new."""
        before = self.db.total_changes
        with self.db:
            self.db.executemany(
                """INSERT INTO jobs (key, title, company, url, source, location, remote, posted_at,
                                     found_at, description)
                   VALUES (:dedup_key, :title, :company, :url, :source, :location, :remote, :posted_at,
                           :found_at, :description)
                   ON CONFLICT (key) DO NOTHING""",
                [job.to_dict() for job in jobs],
            )
        return self.db.total_changes - before

    def deliver(self, items: list[tuple[Job, int | None, str, str]]) -> None:
        """Save postings that n8n already scored: (job, score, reason, model).

        A delivery can repeat, so it never touches the status you chose or a score that exists.
        """
        with self.db:
            self.db.executemany(
                """INSERT INTO jobs (key, title, company, url, source, location, remote, posted_at,
                                     found_at, description, score, reason, model)
                   VALUES (:dedup_key, :title, :company, :url, :source, :location, :remote, :posted_at,
                           :found_at, :description, :score, :reason, :model)
                   ON CONFLICT (key) DO UPDATE
                   SET score = excluded.score, reason = excluded.reason, remote = excluded.remote,
                       model = excluded.model
                   WHERE jobs.score IS NULL AND excluded.score IS NOT NULL""",
                [
                    job.to_dict() | {"score": score, "reason": reason, "model": model}
                    for job, score, reason, model in items
                ],
            )
            self.db.execute(
                "INSERT OR REPLACE INTO meta VALUES ('last_delivery', ?)", (datetime.now(UTC).isoformat(),)
            )

    def last_delivery(self) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE name = 'last_delivery'").fetchone()
        return row["value"] if row else None

    def counts(self) -> tuple[int, int]:
        """How many postings exist, and how many have a score."""
        return tuple(self.db.execute("SELECT COUNT(*), COUNT(score) FROM jobs").fetchone())

    def pending(self, limit: int) -> list[Job]:
        """Postings without a score, newest first. A failed one comes back next time."""
        rows = self.db.execute("SELECT * FROM jobs WHERE score IS NULL ORDER BY id DESC LIMIT ?", (limit,))
        fields = Job.__dataclass_fields__
        return [Job(**{k: row[k] for k in row.keys() if k in fields}) for row in rows]

    def save_score(self, job: Job, score: Score, model: str) -> None:
        with self.db:
            self.db.execute(
                "UPDATE jobs SET score = ?, reason = ?, remote = ?, model = ? WHERE key = ?",
                (score.score, score.reason, score.remote, model, job.dedup_key),
            )

    def mark(self, job_id: int, status: str) -> bool:
        with self.db:
            return self.db.execute("UPDATE jobs SET status = ? WHERE id = ?", (status, job_id)).rowcount == 1

    def everything(self):
        return self.db.execute("SELECT * FROM jobs ORDER BY score DESC NULLS LAST, id DESC").fetchall()

    def list(self, *, min_score: int | None = None, status: str | None = None, limit: int = 20):
        where, args = ["1"], []
        if min_score is not None:
            where.append("score >= ?")
            args.append(min_score)
        if status:
            where.append("status = ?")
            args.append(status)
        else:
            where.append("status != 'dismissed'")
        return self.db.execute(
            f"SELECT * FROM jobs WHERE {' AND '.join(where)} ORDER BY score DESC NULLS LAST, id DESC LIMIT ?",
            (*args, limit),
        ).fetchall()
