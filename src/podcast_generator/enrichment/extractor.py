"""Fetches and extracts readable content from URLs linked inside bookmarked tweets."""

from __future__ import annotations

import asyncio
import urllib.parse

import httpx
import trafilatura

from podcast_generator.config import EnrichmentConfig
from podcast_generator.models import BookmarkItem, ExtractedLink

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
}
X_HOSTS = {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"}

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def _is_youtube_video_url(parsed: urllib.parse.ParseResult) -> bool:
    """Return True only when a YouTube URL points to an individual video."""
    host = (parsed.hostname or "").lower()
    path_parts = [part for part in parsed.path.split("/") if part]

    if host == "youtu.be":
        return len(path_parts) >= 1 and bool(path_parts[0])

    if host in YOUTUBE_HOSTS:
        if path_parts and path_parts[0] == "watch":
            qs = urllib.parse.parse_qs(parsed.query)
            return bool((qs.get("v") or [""])[0].strip())
        if len(path_parts) >= 2 and path_parts[0] in {"shorts", "live", "embed"}:
            return bool(path_parts[1])

    return False


def classify_url(url: str) -> str:
    """Classify a URL into youtube | pdf | x_post | article."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path.lower()

    if host in YOUTUBE_HOSTS:
        return "youtube" if _is_youtube_video_url(parsed) else "other"
    if host in X_HOSTS:
        return "x_post"
    if path.endswith(".pdf"):
        return "pdf"
    return "article"


class ContentEnricher:
    """Concurrently enriches bookmark links with extracted web article text."""

    def __init__(
        self,
        config: EnrichmentConfig,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.config = config
        self._http_client = http_client

    async def enrich_bookmarks(self, bookmarks: list[BookmarkItem]) -> list[BookmarkItem]:
        """Enrich all bookmarks in place and return the updated list."""
        if not self.config.fetch_linked_articles:
            for bm in bookmarks:
                for link in bm.links:
                    link.content_type = classify_url(link.canonical_url)
            return bookmarks

        semaphore = asyncio.Semaphore(self.config.max_concurrency)
        owns_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(
            timeout=self.config.http_timeout_seconds,
            follow_redirects=True,
            headers=DEFAULT_HEADERS,
        )

        try:
            tasks = [
                self._enrich_link(client, semaphore, link)
                for bm in bookmarks
                for link in bm.links
            ]
            if tasks:
                await asyncio.gather(*tasks)
            return bookmarks
        finally:
            if owns_client:
                await client.aclose()

    async def _enrich_link(
        self,
        client: httpx.AsyncClient,
        semaphore: asyncio.Semaphore,
        link: ExtractedLink,
    ) -> None:
        target_url = link.canonical_url
        link.content_type = classify_url(target_url)

        # Skip fetching YouTube (NotebookLM parses transcripts natively), X posts, PDFs, or non-article links
        if link.content_type in {"youtube", "x_post", "pdf", "other"} or link.extracted_text:
            return

        async with semaphore:
            try:
                resp = await client.get(target_url)
                final_url = str(resp.url)
                if final_url:
                    link.expanded_url = final_url
                    link.content_type = classify_url(final_url)
                if link.content_type in {"youtube", "x_post", "pdf", "other"}:
                    return
                if resp.status_code >= 400:
                    link.fetch_error = f"HTTP {resp.status_code}"
                    return

                content_type_header = resp.headers.get("content-type", "").lower()
                if "pdf" in content_type_header:
                    link.content_type = "pdf"
                    return
                if "text/html" not in content_type_header and "text/plain" not in content_type_header:
                    return

                html = resp.text
                if "text/plain" in content_type_header:
                    extracted = html.strip()
                else:
                    extracted = await asyncio.to_thread(
                        trafilatura.extract,
                        html,
                        include_comments=False,
                        include_tables=True,
                        no_fallback=False,
                    )
                    if not link.title:
                        meta = await asyncio.to_thread(trafilatura.extract_metadata, html)
                        if meta and meta.title:
                            link.title = meta.title

                if extracted:
                    cleaned = extracted.strip()
                    if len(cleaned) > self.config.max_article_chars:
                        cleaned = cleaned[: self.config.max_article_chars].rstrip() + "\n\n[Truncated]"
                    link.extracted_text = cleaned
            except Exception as exc:  # noqa: BLE001
                link.fetch_error = str(exc)
