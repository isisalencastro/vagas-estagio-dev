"""Gupy pelo portal publico, lido via Jina Reader.

A API interna (portal.api.gupy.io) responde 404 para chamadas externas - foi
testada e nao e um caminho viavel. O portal e uma SPA, entao HTML cru vem
vazio; o Jina renderiza e devolve markdown, que e o que parseamos aqui.
"""

from __future__ import annotations

import re
from urllib.parse import quote

import httpx

from http_utils import fetch_jina, looks_blocked
from markdown_utils import iter_links
from models import Job, detect_remote

NAME = "gupy"
REQUIRES_AUTH = False

SEARCH_URL = "https://portal.gupy.io/job-search/term={term}"
_JOB_URL_RE = r"https://[\w.-]+\.gupy\.io/job/[^)\s]+"

# O portal responde em EN ou PT dependendo do locale negociado - casamos os dois.
_MODALITY_RE = re.compile(
    r"\b(On\s*site|Remote|Hybrid|Presencial|Remoto|H[ií]brido)\b", re.IGNORECASE
)
_DATE_RE = re.compile(r"(?:Published on|Publicada?\s+em)\s*:?\s*(\d{2})/(\d{2})/(\d{4})")
# "... Sao Paulo - SP" no fim do trecho: separa cidade/UF do titulo.
# O `.*` inicial e guloso de proposito: empurra a cidade para a ultima
# ocorrencia possivel. Sem isso, um titulo como "Software / Android Embarcado
# Campinas - SP" casaria a partir de "Android" e comeria metade do titulo.
_LOCATION_RE = re.compile(
    r"^(?P<head>.*)\s+(?P<city>[A-ZÀ-Ú][^-/]{1,40}?)\s+-\s+(?P<uf>[A-Z]{2})\s*$"
)
_REMOTE_MODALITIES = {"remote", "remoto"}


def _parse_card(text: str, url: str) -> Job | None:
    if "###" in text:
        company, _, rest = text.partition("###")
    else:
        company, rest = "", text
    company = company.strip(" -|") or "Nao informado"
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
        head = rest[: mm.start()].strip()  # titulo + localidade
    else:
        head = _DATE_RE.split(rest)[0].strip()

    location = ""
    if lm := _LOCATION_RE.match(head):
        location = f"{lm.group('city')} - {lm.group('uf')}"
        head = lm.group("head").strip()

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
        # O card do portal nao traz a descricao; guardamos os metadados que
        # existem para o scorer ter algum contexto alem do titulo.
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
        return [], f"falha ao ler o portal via Jina: {type(exc).__name__}"

    if looks_blocked(md):
        return [], "Jina retornou pagina de desafio anti-bot"

    jobs: list[Job] = []
    for text, job_url in iter_links(md, _JOB_URL_RE):
        job = _parse_card(text, job_url)
        if job:
            jobs.append(job)

    if remote_only:
        jobs = [j for j in jobs if j.remote]
    note = "ok" if jobs else "nenhuma vaga no portal para esse termo"
    return jobs[:limit], note
