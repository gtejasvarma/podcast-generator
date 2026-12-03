"""Configuration loading from config.yaml + .env + environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field


class TwitterConfig(BaseModel):
    client_id: str | None = None
    client_secret: str | None = None
    redirect_uri: str = "http://127.0.0.1:8765/callback"
    max_bookmarks_per_sync: int = Field(default=50, ge=1, le=800)
    folder_id: str | None = None


class EnrichmentConfig(BaseModel):
    fetch_linked_articles: bool = True
    max_article_chars: int = Field(default=12000, ge=500)
    http_timeout_seconds: float = Field(default=15.0, ge=1.0)
    max_concurrency: int = Field(default=5, ge=1, le=20)
    attach_youtube_urls: bool = True


class NotebookLMConfig(BaseModel):
    profile: str | None = None
    storage_path: str | None = None
    audio_format: Literal["deep_dive", "brief", "critique", "debate"] = "deep_dive"
    audio_length: Literal["short", "default", "long"] = "default"
    language: str = "en"
    instructions: str = (
        "Create an engaging, insightful morning commute podcast covering these saved bookmarks. "
        "Group related ideas into cohesive themes instead of reading tweets one by one. "
        "Highlight concrete takeaways, counterintuitive insights, and why each topic matters. "
        "Keep the pacing crisp, conversational, and informative."
    )
    generation_timeout_seconds: float = Field(default=1200.0, ge=30.0)
    source_wait_timeout_seconds: float = Field(default=180.0, ge=10.0)
    keep_notebook: bool = True
    min_bookmarks_per_episode: int = Field(default=1, ge=1)
    max_bookmarks_per_episode: int = Field(default=15, ge=1)


class PodcastFeedConfig(BaseModel):
    title: str = "Morning Commute — X Bookmarks Digest"
    description: str = (
        "Private AI-generated podcast synthesized from my saved Twitter/X bookmarks via NotebookLM."
    )
    author: str = "Personal Commute Feed"
    email: str = "podcast@example.com"
    language: str = "en-us"
    category: str = "Technology"
    image_url: str | None = None
    explicit: bool = False
    base_url: str = "http://127.0.0.1:8080"
    feed_token: str = "change-me-to-a-random-secret-token"


class PublisherConfig(BaseModel):
    backend: Literal["local", "s3"] = "local"
    s3_bucket: str | None = None
    s3_state_bucket: str | None = None
    s3_state_key: str = "state/state.db"
    s3_endpoint_url: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_region: str = "auto"
    s3_prefix: str = ""


class AppConfig(BaseModel):
    data_dir: Path = Path("./data")
    output_dir: Path = Path("./output")
    twitter: TwitterConfig = Field(default_factory=TwitterConfig)
    enrichment: EnrichmentConfig = Field(default_factory=EnrichmentConfig)
    notebooklm: NotebookLMConfig = Field(default_factory=NotebookLMConfig)
    podcast: PodcastFeedConfig = Field(default_factory=PodcastFeedConfig)
    publisher: PublisherConfig = Field(default_factory=PublisherConfig)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "state.db"

    @property
    def digests_dir(self) -> Path:
        return self.data_dir / "digests"

    @property
    def feed_relative_dir(self) -> str:
        return f"feeds/{self.podcast.feed_token}"

    @property
    def feed_url(self) -> str:
        base = self.podcast.base_url.rstrip("/")
        return f"{base}/{self.feed_relative_dir}/feed.xml"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.digests_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)


def load_config(
    config_path: str | Path | None = None,
    env_file: str | Path | None = None,
) -> AppConfig:
    """Load YAML config and overlay secrets/settings from environment variables."""
    if env_file is not None:
        load_dotenv(env_file, override=False)
    else:
        load_dotenv(override=False)

    raw: dict = {}
    candidate = Path(config_path) if config_path else Path("config.yaml")
    if candidate.exists():
        with candidate.open("r", encoding="utf-8") as fh:
            loaded = yaml.safe_load(fh)
            if isinstance(loaded, dict):
                raw = loaded

    cfg = AppConfig.model_validate(raw)

    # Environment variable overlays (secrets + runtime overrides)
    if val := os.getenv("PODCAST_DATA_DIR"):
        cfg.data_dir = Path(val)
    if val := os.getenv("PODCAST_OUTPUT_DIR"):
        cfg.output_dir = Path(val)

    if val := os.getenv("X_CLIENT_ID"):
        cfg.twitter.client_id = val
    if val := os.getenv("X_CLIENT_SECRET"):
        cfg.twitter.client_secret = val
    if val := os.getenv("X_REDIRECT_URI"):
        cfg.twitter.redirect_uri = val

    if val := os.getenv("NOTEBOOKLM_PROFILE"):
        cfg.notebooklm.profile = val
    if val := os.getenv("NOTEBOOKLM_STORAGE_PATH"):
        cfg.notebooklm.storage_path = val

    if val := os.getenv("PODCAST_BASE_URL"):
        cfg.podcast.base_url = val
    if val := os.getenv("PODCAST_FEED_TOKEN"):
        cfg.podcast.feed_token = val

    if val := os.getenv("PUBLISHER_BACKEND"):
        cfg.publisher.backend = val  # type: ignore[assignment]
    if val := os.getenv("S3_BUCKET"):
        cfg.publisher.s3_bucket = val
    if val := os.getenv("S3_STATE_BUCKET"):
        cfg.publisher.s3_state_bucket = val
    if val := os.getenv("S3_STATE_KEY"):
        cfg.publisher.s3_state_key = val
    if val := os.getenv("S3_ENDPOINT_URL"):
        cfg.publisher.s3_endpoint_url = val
    if val := os.getenv("S3_ACCESS_KEY_ID"):
        cfg.publisher.s3_access_key_id = val
    if val := os.getenv("S3_SECRET_ACCESS_KEY"):
        cfg.publisher.s3_secret_access_key = val
    if val := os.getenv("S3_REGION"):
        cfg.publisher.s3_region = val

    return cfg
