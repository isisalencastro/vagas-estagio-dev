"""Indeed BR - melhor esforco, bloqueado por Cloudflare na maior parte do tempo.

Testado em 21/08/2026: `https://r.jina.ai/https://br.indeed.com/jobs?...` devolve
a pagina "Just a moment..." do Cloudflare, nao a lista de vagas. O Indeed nao
tem endpoint publico anonimo equivalente ao guest API do LinkedIn, e a API de
publisher deles foi descontinuada.

Este adapter nunca inventa resultado: se cair no desafio, devolve lista vazia e
uma nota explicando o motivo, que sobe ate a resposta do /search.

Unica saida conhecida: JINA_API_KEY. A tier autenticada do Reader renderiza JS
de verdade e as vezes passa - melhora a chance, nao garante. O Programathor
chegou a ser avaliado como substituto e foi descartado: a listagem dele nao
renderiza para o Reader (so links de filtro, nenhum card de vaga).
"""

from __future__ import annotations

from urllib.parse import urlencode

import httpx

from http_utils import fetch_jina, looks_blocked
from markdown_utils import iter_links
from models import Job, detect_remote

NAME = "indeed"
REQUIRES_AUTH = False

BASE = "https://br.indeed.com/jobs"
_JOB_URL_RE = r"https://br\.indeed\.com/(?:viewjob\?jk=|rc/clk\?jk=)[^)\s]+"

BLOCKED_NOTE = (
    "bloqueado por Cloudflare - defina JINA_API_KEY para tentar a tier do "
    "Reader que renderiza JS; sem isso o Indeed nao entrega vagas"
)


async def search(
    client: httpx.AsyncClient,
    *,
    keywords: str,
    location: str = "Brasil",
    since_days: int = 7,
    remote_only: bool = False,
    limit: int = 25,
    fetch_details: bool = True,
) -> tuple[list[Job], str]:
    query = {"q": keywords, "l": location, "fromage": max(since_days, 1)}
    if remote_only:
        query["sc"] = "0kf:attr(DSQF7)"  # filtro "trabalho remoto" do Indeed
    url = f"{BASE}?{urlencode(query)}"

    try:
        md = await fetch_jina(client, url)
    except httpx.HTTPError as exc:
        return [], f"falha ao ler o Indeed: {type(exc).__name__}"

    if looks_blocked(md):
        return [], BLOCKED_NOTE

    jobs: list[Job] = []
    for text, job_url in iter_links(md, _JOB_URL_RE):
        title = text.strip()
        if not title:
            continue
        jobs.append(
            Job(
                title=title,
                company="Nao informado",
                url=job_url.split("&")[0],
                source=NAME,
                remote=detect_remote(title),
            )
        )

    if remote_only:
        jobs = [j for j in jobs if j.remote]
    note = "ok" if jobs else "passou pelo anti-bot mas nenhum card foi reconhecido"
    return jobs[:limit], note
