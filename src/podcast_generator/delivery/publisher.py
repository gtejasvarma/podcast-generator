"""Podcast publishers: LocalStaticPublisher and optional Cloudflare R2 / AWS S3 uploader."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Protocol

from podcast_generator.config import AppConfig
from podcast_generator.delivery.rss import generate_rss_xml, render_web_index_html
from podcast_generator.models import Episode


class Publisher(Protocol):
    """Publishes episode audio files and updates the private RSS feed."""

    def episode_public_url(self, audio_filename: str) -> str:
        ...

    def publish(self, episodes: list[Episode]) -> str:
        """Publish all episodes and feed.xml, returning the public RSS feed URL."""
        ...


class LocalStaticPublisher:
    """Writes audio files, feed.xml, and index.html into output_dir/feeds/<token>/."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config

    @property
    def feed_dir(self) -> Path:
        return self.config.output_dir / self.config.feed_relative_dir

    @property
    def episodes_dir(self) -> Path:
        return self.feed_dir / "episodes"

    @property
    def feed_xml_path(self) -> Path:
        return self.feed_dir / "feed.xml"

    @property
    def index_html_path(self) -> Path:
        return self.feed_dir / "index.html"

    def episode_public_url(self, audio_filename: str) -> str:
        base = self.config.podcast.base_url.rstrip("/")
        return f"{base}/{self.config.feed_relative_dir}/episodes/{audio_filename}"

    def publish(self, episodes: list[Episode]) -> str:
        self.episodes_dir.mkdir(parents=True, exist_ok=True)

        # Copy any episode audio that is not already in the published episodes directory
        for ep in episodes:
            ep.audio_url = self.episode_public_url(ep.audio_filename)
            src = Path(ep.audio_local_path)
            dst = self.episodes_dir / ep.audio_filename
            if src.exists() and src.resolve() != dst.resolve():
                shutil.copy2(src, dst)

        feed_url = self.config.feed_url
        rss_xml = generate_rss_xml(self.config.podcast, episodes, feed_url)
        self.feed_xml_path.write_text(rss_xml, encoding="utf-8")

        index_html = render_web_index_html(self.config.podcast, episodes, feed_url)
        self.index_html_path.write_text(index_html, encoding="utf-8")

        return feed_url


class S3Publisher:
    """Builds the local static feed bundle and syncs it to S3 / Cloudflare R2."""

    def __init__(self, config: AppConfig, s3_client: object | None = None) -> None:
        self.config = config
        self.local = LocalStaticPublisher(config)
        self._s3_client = s3_client

    def episode_public_url(self, audio_filename: str) -> str:
        return self.local.episode_public_url(audio_filename)

    def _get_s3_client(self):
        if self._s3_client is not None:
            return self._s3_client
        try:
            import boto3  # type: ignore[import-untyped]
        except ImportError as exc:
            raise RuntimeError(
                "S3/R2 publishing requires boto3. Install with: uv pip install 'podcast-generator[s3]'"
            ) from exc

        pub = self.config.publisher
        if not pub.s3_bucket:
            raise RuntimeError("S3_BUCKET must be configured when publisher.backend is 's3'.")

        self._s3_client = boto3.client(
            "s3",
            endpoint_url=pub.s3_endpoint_url,
            aws_access_key_id=pub.s3_access_key_id,
            aws_secret_access_key=pub.s3_secret_access_key,
            region_name=pub.s3_region,
        )
        return self._s3_client

    def _object_key(self, relative_path: str) -> str:
        prefix = self.config.publisher.s3_prefix.strip("/")
        rel = relative_path.lstrip("/")
        return f"{prefix}/{rel}" if prefix else rel

    def publish(self, episodes: list[Episode]) -> str:
        feed_url = self.local.publish(episodes)
        s3 = self._get_s3_client()
        bucket = self.config.publisher.s3_bucket
        assert bucket is not None

        # Upload episode audio files (skip if already uploaded with matching size)
        for ep in episodes:
            audio_file = self.local.episodes_dir / ep.audio_filename
            if not audio_file.exists():
                continue
            key = self._object_key(f"{self.config.feed_relative_dir}/episodes/{ep.audio_filename}")
            s3.upload_file(
                str(audio_file),
                bucket,
                key,
                ExtraArgs={
                    "ContentType": ep.mime_type,
                    "CacheControl": "public, max-age=31536000, immutable",
                },
            )

        # Upload feed.xml with short cache TTL so podcast apps see new episodes promptly
        s3.upload_file(
            str(self.local.feed_xml_path),
            bucket,
            self._object_key(f"{self.config.feed_relative_dir}/feed.xml"),
            ExtraArgs={
                "ContentType": "application/rss+xml; charset=utf-8",
                "CacheControl": "public, max-age=300",
            },
        )
        s3.upload_file(
            str(self.local.index_html_path),
            bucket,
            self._object_key(f"{self.config.feed_relative_dir}/index.html"),
            ExtraArgs={
                "ContentType": "text/html; charset=utf-8",
                "CacheControl": "public, max-age=300",
            },
        )
        return feed_url


def create_publisher(config: AppConfig) -> Publisher:
    if config.publisher.backend == "s3":
        return S3Publisher(config)
    return LocalStaticPublisher(config)
