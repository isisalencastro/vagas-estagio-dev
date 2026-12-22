"""Gupy public portal, read through Jina Reader.

The portal is a single-page app, so the raw HTML comes empty; Jina renders it
and returns the Markdown parsed here.
"""

from __future__ import annotations

import re
from urllib.parse import quote

import httpx

from ..http_utils import fetch_jina, looks_blocked
from ..markdown_utils import iter_links
from ..models import UNKNOWN_COMPANY, Job, detect_remote

NAME = "gupy"
REQUIRES_AUTH = False

SEARCH_URL = "https://portal.gupy.io/job-search/term={term}"
_JOB_URL_RE = r"https://[\w.-]+\.gupy\.io/job/[^)\s]+"

# The portal answers in English or Portuguese depending on the locale.
_MODALITY_RE = re.compile(r"\b(On\s*site|Remote|Hybrid|Presencial|Remoto|H[ií]brido)\b", re.IGNORECASE)
_DATE_RE = re.compile(r"(?:Published on|Publicada?\s+em)\s*:?\s*(\d{2})/(\d{2})/(\d{4})")
# "... Campinas - SP" at the end: separates city and state from the title.
# The leading `.*` is greedy on purpose, so the city takes the last possible
# match; `_split_location` then brings back the first words of longer names.
_LOCATION_RE = re.compile(r"^(?P<head>.*)\s+(?P<city>[A-ZÀ-Ú][^-/]{1,40}?)\s+-\s+(?P<uf>[A-Z]{2})\s*$")
_CITY_FIRST_WORDS = frozenset(
    (
        "São Santo Santa Belo Boa Campo Campina João Lauro Montes Nova Novo Passo "
        "Ponta Porto Praia Ribeirão Sete Vila Volta"
    ).split()
)
# Words that come before "de", "do", "da" or "dos" in a city name.
_CITY_BEFORE_OF = frozenset(
    (
        "Aparecida Bernardo Caetano Cachoeiro Caxias Duque Embu Feira Foz Itapecerica "
        "Jaboatão Jaraguá José Juiz Mogi Rio Santana Taboão Vitória"
    ).split()
)
# Badge the portal prints right after the title of a talent pool.
_BADGE_RE = re.compile(r"\s+(Talent Pool|Banco de Talentos)$")
_REMOTE_MODALITIES = {"remote", "remoto"}


def _split_location(head: str) -> tuple[str, str]:
    """Split "Dev Intern São José dos Campos - SP" into title and location."""
    match = _LOCATION_RE.match(head)
    if not match:
        return head, ""
    title, city = match["head"].split(), match["city"].split()
    if len(title) > 2 and title[-1] in {"de", "do", "da", "dos", "das"} and title[-2] in _CITY_BEFORE_OF:
        city = title[-2:] + city
        title = title[:-2]
    if len(title) > 1 and title[-1] in _CITY_FIRST_WORDS:
        city.insert(0, title.pop())
    return " ".join(title), f"{' '.join(city)} - {match['uf']}"


def _parse_card(text: str, url: str) -> Job | None:
    if "###" in text:
        company, _, rest = text.partition("###")
    else:
        company, rest = "", text
    company = company.strip(" -|") or UNKNOWN_COMPANY
    rest = rest.strip()
    if not rest:
        return None

    posted_at = None
    if dm := _DATE_RE.search(rest):
        day, month, year = dm.groups()
        posted_at = f"{year}-{month}-{day}"

    modality = ""
    if mm := _MODALITY_RE.search(rest):
        modality = mm.group(1)
        head = rest[: mm.start()].strip()  # title + location
    else:
        head = _DATE_RE.split(rest)[0].strip()

    head, location = _split_location(_BADGE_RE.sub("", head))
    title = head.strip(" -|")
    if not title:
        return None

    normalized = modality.replace(" ", "").lower()
    remote = normalized in _REMOTE_MODALITIES or detect_remote(location, title)

    return Job(
        title=title,
        company=company,
        url=url.split("?")[0],
        source=NAME,
        location=location,
        remote=remote,
        posted_at=posted_at,
        # The card has no description; keep what exists as context for scoring.
        description=" ".join(x for x in (modality, rest[:800]) if x),
    )


async def search(
    client: httpx.AsyncClient,
    *,
    keywords: str,
    location: str = "Brazil",
    since_days: int = 7,
    remote_only: bool = False,
    limit: int = 25,
    fetch_details: bool = True,
) -> tuple[list[Job], str]:
    url = SEARCH_URL.format(term=quote(keywords))
    try:
        md = await fetch_jina(client, url)
    except httpx.HTTPError as exc:
        return [], f"could not read the portal through Jina: {type(exc).__name__}"

    if looks_blocked(md):
        return [], "Jina returned an anti-bot challenge page"

    jobs: list[Job] = []
    for text, job_url in iter_links(md, _JOB_URL_RE):
        job = _parse_card(text, job_url)
        if job:
            jobs.append(job)

    if remote_only:
        jobs = [j for j in jobs if j.remote]
    note = "ok" if jobs else "no postings on the portal for this term"
    return jobs[:limit], note
