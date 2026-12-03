"""End-to-end pipeline test: JSON bookmarks -> enrich -> mock NotebookLM -> publish private RSS."""

from pathlib import Path

import pytest

from podcast_generator.config import AppConfig, EnrichmentConfig, PodcastFeedConfig
from podcast_generator.models import DigestDocument, GeneratedAudio
from podcast_generator.pipeline import PodcastPipeline
from podcast_generator.sources.json_file import JsonFileBookmarkSource


class _StubAudioGenerator:
    async def generate(self, digest: DigestDocument, output_path: Path) -> GeneratedAudio:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 512
        output_path.write_bytes(payload)
        return GeneratedAudio(
            file_path=output_path,
            mime_type="audio/mp4",
            file_size_bytes=len(payload),
            duration_seconds=420,
            notebook_id="nb-e2e",
            artifact_id="art-e2e",
        )


@pytest.mark.asyncio
async def test_full_pipeline_sync_generate_publish_and_dedup(tmp_path):
    sample_file = Path(__file__).resolve().parent.parent / "examples" / "sample_bookmarks.json"
    cfg = AppConfig(
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
        enrichment=EnrichmentConfig(fetch_linked_articles=False),
        podcast=PodcastFeedConfig(
            base_url="https://commute.example.com",
            feed_token="secret-commute-token",
        ),
    )

    source = JsonFileBookmarkSource(sample_file)
    pipeline = PodcastPipeline(
        config=cfg,
        source=source,
        generator=_StubAudioGenerator(),
    )

    # First run ingests all 3 sample bookmarks, generates 1 episode, publishes RSS
    result = await pipeline.run(title="Morning Commute Test")
    assert result.sync is not None
    assert result.sync.inserted == 3
    assert result.episode is not None
    assert result.episode.title == "Morning Commute Test"
    assert len(result.episode.bookmark_ids) == 3
    assert result.feed_url == "https://commute.example.com/feeds/secret-commute-token/feed.xml"

    feed_xml = (cfg.output_dir / "feeds" / "secret-commute-token" / "feed.xml").read_text("utf-8")
    assert "Morning Commute Test" in feed_xml
    assert "07:00" in feed_xml
    assert "karpathy" in feed_xml

    # Second run with same bookmarks finds 0 new / 0 pending -> cleanly skips generation
    result2 = await pipeline.run()
    assert result2.sync is not None
    assert result2.sync.inserted == 0
    assert result2.episode is None
    assert result2.skipped_reason is not None


def test_display_url_redacts_in_ci(monkeypatch):
    from podcast_generator.cli import _display_s3_uri, _display_url

    url = "https://pub-demo.r2.dev/feeds/super-secret-token-123/feed.xml"
    s3_uri = "s3://private-state-bucket/state/state.db"

    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CI", raising=False)
    assert _display_url(url, "super-secret-token-123") == url
    assert _display_s3_uri(s3_uri) == s3_uri

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert _display_url(url, "super-secret-token-123") == "<redacted in CI>"
    assert _display_s3_uri(s3_uri) == "s3://<redacted>/state/state.db"
