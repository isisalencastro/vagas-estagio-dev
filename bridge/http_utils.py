"""Utilitarios HTTP compartilhados pelos adapters.

Duas formas de ler a web aqui:

* `fetch_html`  - GET direto. Usado onde a fonte tem endpoint publico estavel
                  (o guest API do LinkedIn).
* `fetch_jina`  - GET via r.jina.ai, que renderiza a pagina e devolve markdown
                  limpo. Usado onde so existe HTML de SPA (Gupy, Programathor).
                  E o mesmo backend que o Agent-Reach usa no canal "web".
"""

from __future__ import annotations

import os
from urllib.parse import quote

import httpx

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

JINA_PREFIX = "https://r.jina.ai/"
TIMEOUT = httpx.Timeout(60.0, connect=15.0)

# Marcadores de bloqueio anti-bot. Se aparecerem, o conteudo veio, mas e uma
# pagina de desafio - nao adianta tentar parsear.
_BLOCK_MARKERS = (
    "just a moment",
    "enable javascript and cookies",
    "checking your browser",
    "attention required",
    "access denied",
    "cf-chl",
)


def looks_blocked(text: str) -> bool:
    head = (text or "")[:2000].lower()
    return any(m in head for m in _BLOCK_MARKERS)


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"},
    )


async def fetch_html(
    client: httpx.AsyncClient, url: str, *, params: dict | None = None
) -> str:
    r = await client.get(url, params=params)
    r.raise_for_status()
    return r.text


async def fetch_jina(client: httpx.AsyncClient, url: str) -> str:
    """Le uma URL via Jina Reader e devolve markdown.

    Sem chave a tier gratuita ja resolve Gupy e Programathor. Com JINA_API_KEY
    o Reader renderiza JS de verdade, o que aumenta (sem garantir) a chance de
    passar por Cloudflare - ver adapters/indeed.py.
    """
    # O Reader responde 403 para User-Agent de browser (anti-hotlink), enquanto
    # o client global usa um UA de Chrome porque o guest API do LinkedIn exige.
    # Por isso o override por request - verificado: Chrome UA -> 403, este -> 200.
    headers = {"Accept": "text/plain", "User-Agent": "reach-bridge/1.0"}
    key = os.getenv("JINA_API_KEY", "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
        headers["X-Return-Format"] = "markdown"
        # Espera a rede ficar ociosa: paginas de vaga carregam a lista via XHR.
        headers["X-Wait-For-Selector"] = "body"

    r = await client.get(JINA_PREFIX + quote(url, safe=":/?&=%"), headers=headers)
    r.raise_for_status()
    return r.text
