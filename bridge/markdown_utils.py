"""Parsing do markdown que o Jina Reader devolve.

O Jina achata o card da vaga numa unica linha, no formato:

    [![Image 3](logo.png) v(dev) ### Titulo da vaga Sao Paulo - SP On site
     Internship * * * Published on: 25/05/2026](https://x.gupy.io/job/abc)

Ou seja: um link markdown cujo *texto* contem uma imagem aninhada. Regex
ingenua (`\\[([^\\]]*)\\]`) quebra no `[` do `![Image ...]`, entao fazemos
casamento de colchetes de verdade.
"""

from __future__ import annotations

import re

_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_RE = re.compile(r"\[([^\[\]]*)\]\([^)]*\)")


def _find_opening_bracket(md: str, close_idx: int) -> int:
    """Anda pra tras a partir de um `]` ate achar o `[` correspondente."""
    depth = 0
    for i in range(close_idx, -1, -1):
        ch = md[i]
        if ch == "]":
            depth += 1
        elif ch == "[":
            depth -= 1
            if depth == 0:
                return i
    return -1


def clean_text(text: str) -> str:
    """Remove imagens e links aninhados, deixando so o texto legivel."""
    text = _IMAGE_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(r"\1", text)  # [rotulo](url) -> rotulo
    text = text.replace("*", " ")
    return " ".join(text.split())


def iter_links(md: str, url_pattern: str):
    """Itera (texto_limpo, url) para cada link markdown cuja URL casa o padrao."""
    seen: set[str] = set()
    for m in re.finditer(url_pattern, md):
        # A URL precisa estar logo apos um `](` para ser um link markdown.
        if m.start() < 2 or md[m.start() - 2 : m.start()] != "](":
            continue
        close_idx = m.start() - 2
        open_idx = _find_opening_bracket(md, close_idx)
        if open_idx < 0:
            continue
        url = m.group(0)
        if url in seen:
            continue
        seen.add(url)
        yield clean_text(md[open_idx + 1 : close_idx]), url
