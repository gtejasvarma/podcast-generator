"""Abstract protocol for bookmark sources (Twitter/X, Instagram, manual imports, etc.)."""

from __future__ import annotations

from typing import Protocol

from podcast_generator.models import BookmarkItem


class BookmarkSource(Protocol):
    """Contract implemented by any bookmark ingestion source."""

    source_type: str

    async def fetch_bookmarks(
        self,
        known_ids: set[str] | None = None,
        max_items: int = 50,
    ) -> list[BookmarkItem]:
        """Fetch newly saved bookmarks from this source."""
        ...
