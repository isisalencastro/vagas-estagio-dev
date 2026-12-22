"""Parser for the Markdown returned by Jina Reader.

Jina flattens a job card into one line, a link whose text contains an image:

    [![Image 3](logo.png) v(dev) ### Job title Sao Paulo - SP On site
     Internship * * * Published on: 25/05/2026](https://x.gupy.io/job/abc)

A naive regex breaks on the `[` of the nested image, so brackets are matched
properly instead.
"""

from __future__ import annotations

import re

_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_RE = re.compile(r"\[([^\[\]]*)\]\([^)]*\)")


def _find_opening_bracket(md: str, close_idx: int) -> int:
    """Walk back from a `]` to its matching `[`."""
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
    """Strip nested images and links, keeping the readable text."""
    text = _IMAGE_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(r"\1", text)  # [label](url) -> label
    text = text.replace("*", " ")
    return " ".join(text.split())


def iter_links(md: str, url_pattern: str):
    """Yield (clean_text, url) for each Markdown link whose URL matches."""
    seen: set[str] = set()
    for m in re.finditer(url_pattern, md):
        # Only a URL right after `](` is a Markdown link.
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
