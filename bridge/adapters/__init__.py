"""Job source adapters.

Each adapter exposes:

    NAME: str
    REQUIRES_AUTH: bool
    async def search(client, *, keywords, location, since_days, remote_only,
                     limit, fetch_details) -> tuple[list[Job], str]

The second item is a status note: "ok", or the reason the source did not
deliver, so that no source fails silently.
"""

from . import gupy, indeed, linkedin

REGISTRY = {
    linkedin.NAME: linkedin,
    gupy.NAME: gupy,
    indeed.NAME: indeed,
}

# Indeed is usually blocked, and says so in its note.
DEFAULT_SOURCES = ["linkedin", "gupy", "indeed"]

__all__ = ["REGISTRY", "DEFAULT_SOURCES"]
