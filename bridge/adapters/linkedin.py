"""LinkedIn pelo guest API publico - sem login, sem cookie, sem ToS violado.

Endpoints usados (ambos respondem 200 anonimamente):

  /jobs-guest/jobs/api/seeMoreJobPostings/search  -> lista de cards
  /jobs-guest/jobs/api/jobPosting/{job_id}        -> descricao completa

Esse e o mesmo HTML que o LinkedIn serve pra visitante deslogado, o que evita
o caminho de cookie que o README do Agent-Reach desaconselha.
"""

from __future__ import annotations

import asyncio
import re

import httpx
from bs4 import BeautifulSoup

from http_utils import fetch_html
from models import Job, detect_remote

NAME = "linkedin"
REQUIRES_AUTH = False

SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
DETAIL_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"

PAGE_SIZE = 25
# O guest API 429 rapido se voce paralelizar demais as descricoes.
_DETAIL_SEMAPHORE = asyncio.Semaphore(4)

_JOB_ID_RE = re.compile(r"-(\d{6,})(?:\?|$)")


def _job_id(url: str) -> str | None:
    m = _JOB_ID_RE.search(url)
    return m.group(1) if m else None


def _text(node) -> str:
    return node.get_text(" ", strip=True) if node else ""


def _parse_cards(html: str) -> list[Job]:
    soup = BeautifulSoup(html, "lxml")
    jobs: list[Job] = []
    for card in soup.select("div.base-card, li div.base-search-card"):
        link = card.select_one("a.base-card__full-link")
        title = _text(card.select_one("h3.base-search-card__title"))
        if not link or not title:
            continue
        url = (link.get("href") or "").split("?")[0]
        if not url:
            continue
        company = _text(card.select_one("h4.base-search-card__subtitle a")) or _text(
            card.select_one("h4.base-search-card__subtitle")
        )
        location = _text(card.select_one("span.job-search-card__location"))
        time_node = card.select_one("time.job-search-card__listdate, time")
        posted = time_node.get("datetime") if time_node else None

        jobs.append(
            Job(
                title=title,
                company=company or "Nao informado",
                url=url,
                source=NAME,
                location=location,
                remote=detect_remote(location, title),
                posted_at=posted,
            )
        )
    return jobs


async def _fetch_description(client: httpx.AsyncClient, job: Job) -> None:
    jid = _job_id(job.url)
    if not jid:
        return
    async with _DETAIL_SEMAPHORE:
        try:
            html = await fetch_html(client, DETAIL_URL.format(job_id=jid))
        except httpx.HTTPError:
            return  # descricao e opcional; o score usa o titulo se faltar
    soup = BeautifulSoup(html, "lxml")
    body = soup.select_one("div.show-more-less-html__markup") or soup.select_one(
        "section.description"
    )
    if body:
        job.description = body.get_text(" ", strip=True)[:6000]
        # A descricao costuma dizer a modalidade com mais clareza que o header.
        job.remote = detect_remote(job.location, job.title, job.description)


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
    params = {
        "keywords": keywords,
        "location": location,
        "f_E": "1",  # 1 = Internship (nivel de experiencia "Estagio")
        "f_TPR": f"r{max(since_days, 1) * 86400}",
        "start": "0",
    }
    if remote_only:
        params["f_WT"] = "2"  # 2 = Remote

    collected: list[Job] = []
    note = "ok"
    for start in range(0, max(limit, 1), PAGE_SIZE):
        params["start"] = str(start)
        try:
            html = await fetch_html(client, SEARCH_URL, params=params)
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            note = (
                "rate limit do LinkedIn (429) - reduza a frequencia do schedule"
                if code == 429
                else f"HTTP {code} no guest API"
            )
            break
        except httpx.HTTPError as exc:
            note = f"falha de rede: {type(exc).__name__}"
            break

        page = _parse_cards(html)
        if not page:
            break
        collected.extend(page)
        if len(page) < PAGE_SIZE:
            break

    collected = collected[:limit]
    if fetch_details and collected:
        await asyncio.gather(*(_fetch_description(client, j) for j in collected))
    if remote_only:
        collected = [j for j in collected if j.remote]
    return collected, note
