"""Modelo normalizado de vaga, compartilhado por todos os adapters."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

# Termos que indicam trabalho remoto em PT-BR e EN, usados quando a fonte
# nao expoe um campo estruturado de modalidade.
_REMOTE_HINTS = re.compile(
    r"\b(remoto?a?|remote|home\s*office|anywhere|100%\s*remoto|teletrabalho)\b",
    re.IGNORECASE,
)

# Modalidades que sao explicitamente NAO-remotas. Checadas antes das hints
# porque um anuncio hibrido costuma citar "remoto" no texto.
_ONSITE_HINTS = re.compile(
    r"\b(presencial|on\s*site|h[ií]brido|hybrid)\b",
    re.IGNORECASE,
)


def today_iso() -> str:
    """Data de hoje em UTC no formato YYYY-MM-DD (o que o Notion espera)."""
    return datetime.now(timezone.utc).date().isoformat()


def detect_remote(*fragments: str) -> bool:
    """Infere modalidade a partir de pedacos de texto (local, titulo, descricao).

    Presencial/hibrido tem precedencia: uma vaga hibrida quase sempre menciona
    "remoto" em algum lugar do texto e nao deve ser marcada como remota.
    """
    blob = " ".join(f for f in fragments if f)
    if _ONSITE_HINTS.search(blob):
        return False
    return bool(_REMOTE_HINTS.search(blob))


def canonical_url(url: str) -> str:
    """URL sem query/fragment, usada como chave de deduplicacao.

    As tres fontes anexam parametros de tracking diferentes na mesma vaga
    (`?refId=`, `?jobBoardSource=`, `?from=`), entao comparar a URL crua
    geraria duplicata no Notion.
    """
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip().lower()
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), host, path, "", ""))


@dataclass
class Job:
    """Uma vaga normalizada, pronta pro scoring e pro Notion."""

    title: str
    company: str
    url: str
    source: str  # "linkedin" | "gupy" | "indeed" | "programathor"
    location: str = ""
    remote: bool = False
    posted_at: str | None = None  # ISO YYYY-MM-DD, quando a fonte informa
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
