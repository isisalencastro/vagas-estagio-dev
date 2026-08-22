"""Adapters de fonte de vaga.

Cada adapter expoe:

    NAME: str
    REQUIRES_AUTH: bool
    async def search(client, *, keywords, location, since_days, remote_only,
                     limit, fetch_details) -> tuple[list[Job], str]

O segundo item da tupla e uma nota de status ("ok", ou o motivo da degradacao)
que a rota /health e /search devolvem, para a fonte nunca falhar em silencio.
"""

from . import gupy, indeed, linkedin

REGISTRY = {
    linkedin.NAME: linkedin,
    gupy.NAME: gupy,
    indeed.NAME: indeed,
}

# As tres fontes pedidas. Na pratica LinkedIn e Gupy carregam a busca; o Indeed
# fica atras de Cloudflare e reporta isso em vez de devolver lista vazia muda
# (ver adapters/indeed.py). Mantido ligado para o dia em que abrir.
DEFAULT_SOURCES = ["linkedin", "gupy", "indeed"]

__all__ = ["REGISTRY", "DEFAULT_SOURCES"]
