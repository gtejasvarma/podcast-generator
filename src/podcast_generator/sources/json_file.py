"""Local JSON file bookmark source for testing, dry runs, or manual imports."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from podcast_generator.models import BookmarkItem, ExtractedLink


class JsonFileBookmarkSource:
    """Loads bookmarks from a local JSON file (list of bookmark objects)."""

    source_type = "json_file"

    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path

    async def fetch_bookmarks(
        self,
        known_ids: set[str] | None = None,
        max_items: int = 50,
    ) -> list[BookmarkItem]:
        known = known_ids or set()
        raw = json.loads(self.file_path.read_text(encoding="utf-8"))
        entries = raw.get("bookmarks", raw) if isinstance(raw, dict) else raw
        if not isinstance(entries, list):
            raise ValueError(f"Expected a JSON array of bookmarks in {self.file_path}")

        results: list[BookmarkItem] = []
        for entry in entries:
            item = self._parse_entry(entry)
            if item.id in known:
                continue
            results.append(item)
            if len(results) >= max_items:
                break
        return results

    @staticmethod
    def _parse_entry(entry: dict[str, Any]) -> BookmarkItem:
        links: list[ExtractedLink] = []
        for raw_link in entry.get("links") or []:
            if isinstance(raw_link, str):
                links.append(ExtractedLink(url=raw_link, expanded_url=raw_link))
            elif isinstance(raw_link, dict):
                links.append(ExtractedLink.model_validate(raw_link))

        created_at: datetime | None = None
        if raw_ts := entry.get("created_at"):
            created_at = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))

        tweet_id = str(entry["id"])
        handle = entry.get("author_handle")
        url = entry.get("url") or (
            f"https://x.com/{handle}/status/{tweet_id}"
            if handle
            else f"https://x.com/i/web/status/{tweet_id}"
        )

        return BookmarkItem(
            id=tweet_id,
            source_type=entry.get("source_type", "twitter"),
            author_handle=handle,
            author_name=entry.get("author_name"),
            text=entry["text"],
            url=url,
            created_at=created_at,
            quoted_text=entry.get("quoted_text"),
            quoted_author=entry.get("quoted_author"),
            quoted_url=entry.get("quoted_url"),
            links=links,
            metrics=entry.get("metrics") or {},
        )
