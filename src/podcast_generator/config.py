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


class ThinkerProfile(BaseModel):
    """A domain thinker whose mental models can be unpacked during synthesis."""

    name: str
    pillars: list[str] = Field(default_factory=list)
    mental_models: str = ""


def default_pm_thinkers() -> list[ThinkerProfile]:
    """Curated roster of product, behavioral, metrics, and leadership thinkers."""
    return [
        ThinkerProfile(
            name="Shreyas Doshi",
            pillars=["product_sense", "leadership"],
            mental_models=(
                "High-agency framing, separating real customer truth from surface requests, "
                "LNO leverage (Leverage/Neutral/Overhead), pre-mortems, and execution vs. impact vs. optics."
            ),
        ),
        ThinkerProfile(
            name="Paul Graham",
            pillars=["product_sense", "leadership"],
            mental_models=(
                "First-principles product intuition, doing things that don't scale, spotting schlep blindness, "
                "making something people genuinely want, and founder vs. big-company dynamics."
            ),
        ),
        ThinkerProfile(
            name="Ami Vora",
            pillars=["product_sense", "leadership"],
            mental_models=(
                "Customer-grounded strategic conviction, local vs. global hill climbing, execution eating strategy, "
                "authenticity paired with curiosity, and turning product reviews into durable principles."
            ),
        ),
        ThinkerProfile(
            name="Gibson Biddle",
            pillars=["product_sense", "metrics"],
            mental_models=(
                "Netflix-style DHM (Delight customers in Hard-to-copy, Margin-enhancing ways), "
                "GEM prioritization (Growth, Engagement, Monetization), proxy metrics, and consumer science."
            ),
        ),
        ThinkerProfile(
            name="Nikhil Vora",
            pillars=["behavioral", "product_sense"],
            mental_models=(
                "Investing in the Consumer of Tomorrow: spotting shifts in everyday consumer habits, "
                "why incumbents miss emergent buyer behavior, sticky consumer categories, and brand/distribution moats."
            ),
        ),
        ThinkerProfile(
            name="Marty Cagan",
            pillars=["product_sense", "leadership"],
            mental_models=(
                "Empowered product teams vs. feature factories, continuous discovery, and dissecting "
                "value, usability, feasibility, and business viability risks."
            ),
        ),
        ThinkerProfile(
            name="Julie Zhuo",
            pillars=["product_sense", "behavioral"],
            mental_models=(
                "Design intuition and craft, stripping away unnecessary complexity, and obsessing over "
                "how real users feel and react across the end-to-end journey."
            ),
        ),
        ThinkerProfile(
            name="Brian Chesky",
            pillars=["product_sense", "leadership"],
            mental_models=(
                "Founder-level craft, end-to-end customer storyboarding, designing the 11-star experience, "
                "and treating marketing and product as one unified narrative."
            ),
        ),
        ThinkerProfile(
            name="Elena Verna",
            pillars=["metrics", "product_sense"],
            mental_models=(
                "Self-serve growth loops, product-led growth mechanics, activation vs. monetization friction, "
                "and retention-first monetization."
            ),
        ),
        ThinkerProfile(
            name="Ron Kohavi",
            pillars=["metrics", "behavioral"],
            mental_models=(
                "Experimentation rigor, Overall Evaluation Criterion (OEC), guardrail/counter-metrics, "
                "Goodhart's Law, and spotting misleading metric wins."
            ),
        ),
        ThinkerProfile(
            name="Casey Winters",
            pillars=["metrics", "product_sense"],
            mental_models=(
                "Compounding growth loops over linear funnels, retention curves, and product-channel fit."
            ),
        ),
        ThinkerProfile(
            name="Lenny Rachitsky",
            pillars=["metrics", "product_sense"],
            mental_models=(
                "Product-market fit signals, retention benchmarks, activation levers, and practical PM craft."
            ),
        ),
        ThinkerProfile(
            name="Rory Sutherland",
            pillars=["behavioral", "product_sense"],
            mental_models=(
                "Irrational human psychology, psychological value vs. rational utility, reframing perception "
                "and friction, and counterintuitive behavioral interventions."
            ),
        ),
        ThinkerProfile(
            name="Daniel Kahneman",
            pillars=["behavioral", "metrics"],
            mental_models=(
                "System 1 vs. System 2 judgment, loss aversion, framing effects, anchoring, "
                "and cognitive biases that silently govern user choices."
            ),
        ),
        ThinkerProfile(
            name="Nir Eyal",
            pillars=["behavioral", "product_sense"],
            mental_models=(
                "Habit formation loops, internal emotional triggers, variable rewards, and investment hooks."
            ),
        ),
        ThinkerProfile(
            name="BJ Fogg",
            pillars=["behavioral", "product_sense"],
            mental_models=(
                "Behavior = Motivation x Ability x Prompt; shrinking friction before trying to boost motivation."
            ),
        ),
        ThinkerProfile(
            name="Claire Hughes Johnson",
            pillars=["leadership"],
            mental_models=(
                "Operating cadence, radical clarity, self-awareness in leadership, and scaling high-output product orgs."
            ),
        ),
        ThinkerProfile(
            name="Gokul Rajaram",
            pillars=["leadership", "product_sense"],
            mental_models=(
                "S.P.A.D.E. decision-making, crisp trade-off ownership, and high-velocity execution under ambiguity."
            ),
        ),
        ThinkerProfile(
            name="Ben Horowitz",
            pillars=["leadership"],
            mental_models=(
                "Wartime vs. peacetime leadership, making hard calls with incomplete information, "
                "and diagnosing organizational psychology."
            ),
        ),
    ]


class EditorialConfig(BaseModel):
    """Editorial planning, theme clustering, and persona synthesis settings."""

    enabled: bool = True
    persona: str = "Product Manager"
    focus_pillars: list[str] = Field(
        default_factory=lambda: ["product_sense", "metrics", "behavioral", "leadership"]
    )
    max_episodes_per_run: int = Field(default=5, ge=1, le=10)
    max_bookmarks_per_run: int = Field(default=30, ge=1, le=100)
    include_wildcards_segment: bool = True
    thinkers: list[ThinkerProfile] = Field(default_factory=default_pm_thinkers)


class NotebookLMConfig(BaseModel):
    profile: str | None = None
    storage_path: str | None = None
    audio_format: Literal["auto", "deep_dive", "brief", "critique", "debate"] = "auto"
    audio_length: Literal["auto", "short", "default", "long"] = "auto"
    language: str = "en"
    instructions: str = (
        "Create an extraordinarily insightful, surprising, and fun podcast for a Product Manager. "
        "Synthesize themes deeply instead of reading tweets one by one. Highlight core insights, "
        "surprising takeaways, customer behavior observations, product/UX decisions, and how products "
        "are evolving. Give rich ideas the full depth and time they deserve."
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
    editorial: EditorialConfig = Field(default_factory=EditorialConfig)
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
