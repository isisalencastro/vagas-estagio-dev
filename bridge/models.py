"""Normalized job posting, shared by every adapter."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit, urlunsplit

UNKNOWN_COMPANY = "Not informed"

# Remote-work terms in Portuguese and English, used when the source has no
# structured field for it.
_REMOTE_HINTS = re.compile(
    r"\b(remoto?a?|remote|home\s*office|anywhere|100%\s*remoto|teletrabalho)\b",
    re.IGNORECASE,
)

# Explicitly NOT remote. Checked first, because a hybrid posting usually
# mentions "remote" somewhere in the text.
_ONSITE_HINTS = re.compile(
    r"\b(presencial|on\s*site|h[ií]brido|hybrid)\b",
    re.IGNORECASE,
)


def today_iso() -> str:
    """Today in UTC as YYYY-MM-DD (the format Notion expects)."""
    return datetime.now(timezone.utc).date().isoformat()


def detect_remote(*fragments: str) -> bool:
    """Guess whether a posting is remote. On-site and hybrid terms win."""
    blob = " ".join(f for f in fragments if f)
    if _ONSITE_HINTS.search(blob):
        return False
    return bool(_REMOTE_HINTS.search(blob))


def canonical_url(url: str) -> str:
    """URL without tracking parameters, used as the deduplication key.

    Indeed is the exception: there the posting id lives in the query (`jk`).
    """
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip().lower()
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    job_key = parse_qs(parts.query).get("jk") if host.endswith("indeed.com") else None
    query = f"jk={job_key[0]}" if job_key else ""
    return urlunsplit((parts.scheme.lower(), host, path, query, ""))


@dataclass
class Job:
    """One normalized posting, ready for scoring and for Notion."""

    title: str
    company: str
    url: str
    source: str  # "linkedin" | "gupy" | "indeed"
    location: str = ""
    remote: bool = False
    posted_at: str | None = None  # ISO YYYY-MM-DD, when the source provides it
    description: str = ""
    found_at: str = field(default_factory=today_iso)

    def __post_init__(self) -> None:
        self.title = " ".join(self.title.split())
        self.company = " ".join(self.company.split())
        self.location = " ".join(self.location.split())

    @property
    def dedup_key(self) -> str:
        return canonical_url(self.url)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["dedup_key"] = self.dedup_key
        return d
