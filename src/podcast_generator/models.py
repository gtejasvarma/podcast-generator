"""Core domain models for bookmarks, enriched content, digests, and podcast episodes."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class BookmarkStatus(str, Enum):
    """Lifecycle status of an ingested bookmark.

    Keeping status explicit makes it straightforward to add triage/CRM
    routing (e.g. routing non-podcast items to a knowledge base) later.
    """

    PENDING = "pending"
    INCLUDED = "included"
    SKIPPED = "skipped"
    ARCHIVED = "archived"


class ExtractedLink(BaseModel):
    """A URL referenced by a bookmark, optionally enriched with extracted text."""

    url: str
    expanded_url: str | None = None
    title: str | None = None
    description: str | None = None
    content_type: str = "article"  # article | youtube | pdf | x_post | other
    extracted_text: str | None = None
    fetch_error: str | None = None

    @property
    def canonical_url(self) -> str:
        return self.expanded_url or self.url


class BookmarkItem(BaseModel):
    """Source-agnostic bookmark item (Twitter/X today; Instagram/etc. tomorrow)."""

    id: str = Field(..., description="Unique external ID (e.g. tweet ID)")
    source_type: str = Field(default="twitter", description="Origin source name")
    author_handle: str | None = None
    author_name: str | None = None
    text: str
    url: str
    created_at: datetime | None = None
    bookmarked_at: datetime = Field(default_factory=utc_now)
    quoted_text: str | None = None
    quoted_author: str | None = None
    quoted_url: str | None = None
    links: list[ExtractedLink] = Field(default_factory=list)
    metrics: dict[str, int] = Field(default_factory=dict)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)
    status: BookmarkStatus = BookmarkStatus.PENDING
    episode_id: str | None = None


AudioFormatName = Literal["deep_dive", "brief", "critique", "debate"]
AudioLengthName = Literal["short", "default", "long"]


class ThemeGroup(BaseModel):
    """A cohesive theme discovered across one or more bookmarks."""

    name: str
    core_thesis: str = ""
    is_pm_relevant: bool = True
    focus_pillars: list[str] = Field(default_factory=list)
    featured_thinkers: list[str] = Field(default_factory=list)
    bookmark_ids: list[str] = Field(default_factory=list)


class PlannedEpisode(BaseModel):
    """Editorial plan for a single focused podcast episode."""

    title: str
    audio_format: AudioFormatName = "deep_dive"
    audio_length: AudioLengthName = "long"
    format_rationale: str = ""
    themes: list[ThemeGroup] = Field(default_factory=list)
    wildcard_bookmark_ids: list[str] = Field(default_factory=list)

    @property
    def all_bookmark_ids(self) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for theme in self.themes:
            for bid in theme.bookmark_ids:
                if bid not in seen:
                    seen.add(bid)
                    ordered.append(bid)
        for bid in self.wildcard_bookmark_ids:
            if bid not in seen:
                seen.add(bid)
                ordered.append(bid)
        return ordered


class EditorialPlan(BaseModel):
    """Multi-episode theme plan produced by the editorial planner."""

    episodes: list[PlannedEpisode] = Field(default_factory=list)
    planner_notes: str = ""


class DigestDocument(BaseModel):
    """Compiled source bundle fed into NotebookLM to produce one episode."""

    episode_id: str
    title: str
    created_at: datetime = Field(default_factory=utc_now)
    bookmark_ids: list[str]
    markdown_content: str
    show_notes_html: str
    show_notes_text: str
    youtube_urls: list[str] = Field(default_factory=list)
    audio_format: AudioFormatName | None = None
    audio_length: AudioLengthName | None = None
    instructions: str | None = None
    themes: list[ThemeGroup] = Field(default_factory=list)


class GeneratedAudio(BaseModel):
    """Output returned by an AudioGenerator backend."""

    file_path: Path
    mime_type: str
    file_size_bytes: int
    duration_seconds: int
    notebook_id: str | None = None
    artifact_id: str | None = None


class Episode(BaseModel):
    """A generated and publishable podcast episode."""

    id: str
    title: str
    description: str
    show_notes_html: str
    published_at: datetime = Field(default_factory=utc_now)
    audio_filename: str
    audio_local_path: str
    audio_url: str | None = None
    mime_type: str = "audio/mp4"
    file_size_bytes: int = 0
    duration_seconds: int = 0
    bookmark_ids: list[str] = Field(default_factory=list)
    notebook_id: str | None = None
    artifact_id: str | None = None


class OAuthToken(BaseModel):
    """Stored OAuth 2.0 token pair for a source provider."""

    provider: str
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    scope: str | None = None
    expires_at: datetime | None = None
    user_id: str | None = None
    username: str | None = None

    def is_expired(self, skew_seconds: int = 120) -> bool:
        if self.expires_at is None:
            return False
        now = utc_now()
        exp = self.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return (exp - now).total_seconds() <= skew_seconds
