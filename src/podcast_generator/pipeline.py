"""End-to-end pipeline orchestrator: Sync -> Enrich -> Generate (NotebookLM) -> Publish (RSS)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from podcast_generator.config import AppConfig
from podcast_generator.delivery.publisher import Publisher, create_publisher
from podcast_generator.enrichment.digest import build_digest
from podcast_generator.enrichment.extractor import ContentEnricher
from podcast_generator.generators.base import AudioGenerator
from podcast_generator.generators.notebooklm import NotebookLMGenerator
from podcast_generator.models import BookmarkItem, DigestDocument, Episode
from podcast_generator.sources.base import BookmarkSource
from podcast_generator.sources.twitter import TwitterBookmarkSource
from podcast_generator.sources.twitter_oauth import TwitterOAuthClient
from podcast_generator.storage.state import StateStore


@dataclass
class SyncResult:
    fetched: int
    inserted: int
    skipped_existing: int


@dataclass
class PipelineRunResult:
    sync: SyncResult | None
    digest: DigestDocument | None
    episode: Episode | None
    feed_url: str | None
    skipped_reason: str | None = None


class PodcastPipeline:
    """Coordinates bookmark syncing, article enrichment, NotebookLM generation, and RSS publishing."""

    def __init__(
        self,
        config: AppConfig,
        store: StateStore | None = None,
        source: BookmarkSource | None = None,
        enricher: ContentEnricher | None = None,
        generator: AudioGenerator | None = None,
        publisher: Publisher | None = None,
    ) -> None:
        self.config = config
        self.config.ensure_dirs()
        self.store = store or StateStore(config.db_path)
        self._source = source
        self.enricher = enricher or ContentEnricher(config.enrichment)
        self.generator: AudioGenerator = generator or NotebookLMGenerator(config.notebooklm)
        self.publisher: Publisher = publisher or create_publisher(config)

    @property
    def source(self) -> BookmarkSource:
        if self._source is None:
            oauth = TwitterOAuthClient(self.config.twitter, self.store)
            self._source = TwitterBookmarkSource(self.config.twitter, oauth)
        return self._source

    async def sync_bookmarks(
        self,
        source: BookmarkSource | None = None,
        max_items: int | None = None,
    ) -> SyncResult:
        """Fetch unseen bookmarks from the configured source and persist them."""
        active_source = source or self.source
        known_ids = self.store.get_known_bookmark_ids()
        limit = max_items or self.config.twitter.max_bookmarks_per_sync
        fetched = await active_source.fetch_bookmarks(known_ids=known_ids, max_items=limit)
        inserted, skipped = self.store.upsert_bookmarks(fetched)
        return SyncResult(fetched=len(fetched), inserted=inserted, skipped_existing=skipped)

    async def prepare_digest(
        self,
        title: str | None = None,
        max_bookmarks: int | None = None,
        min_bookmarks: int | None = None,
        skip_enrichment: bool = False,
    ) -> tuple[DigestDocument | None, list[BookmarkItem], str | None]:
        """Select pending bookmarks, enrich linked articles, and compile a DigestDocument."""
        limit = max_bookmarks or self.config.notebooklm.max_bookmarks_per_episode
        minimum = min_bookmarks if min_bookmarks is not None else self.config.notebooklm.min_bookmarks_per_episode

        pending = self.store.get_pending_bookmarks(limit=limit)
        if len(pending) < minimum:
            return (
                None,
                pending,
                f"Only {len(pending)} pending bookmark(s) (minimum required: {minimum}).",
            )

        if not skip_enrichment:
            await self.enricher.enrich_bookmarks(pending)
            for bm in pending:
                self.store.update_bookmark_links(bm.id, bm.links)

        digest = build_digest(
            pending,
            episode_title=title,
            attach_youtube_urls=self.config.enrichment.attach_youtube_urls,
        )

        # Save digest markdown locally for archival / debugging / future CRM use
        digest_file = self.config.digests_dir / f"{digest.episode_id}.md"
        digest_file.write_text(digest.markdown_content, encoding="utf-8")

        return digest, pending, None

    async def generate_episode(
        self,
        title: str | None = None,
        max_bookmarks: int | None = None,
        min_bookmarks: int | None = None,
        skip_enrichment: bool = False,
        dry_run: bool = False,
    ) -> tuple[DigestDocument | None, Episode | None, str | None]:
        """Compile pending bookmarks into a digest and generate an episode via NotebookLM."""
        digest, pending, reason = await self.prepare_digest(
            title=title,
            max_bookmarks=max_bookmarks,
            min_bookmarks=min_bookmarks,
            skip_enrichment=skip_enrichment,
        )
        if digest is None:
            return None, None, reason

        if dry_run:
            return digest, None, "Dry run complete — digest compiled without calling NotebookLM."

        audio_filename = f"{digest.episode_id}.m4a"
        audio_dir = self.config.data_dir / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        audio_output_path = audio_dir / audio_filename

        generated = await self.generator.generate(digest, audio_output_path)

        # Normalize filename in case the backend wrote a different extension
        actual_path = Path(generated.file_path)
        actual_filename = actual_path.name

        episode = Episode(
            id=digest.episode_id,
            title=digest.title,
            description=digest.show_notes_text,
            show_notes_html=digest.show_notes_html,
            published_at=digest.created_at,
            audio_filename=actual_filename,
            audio_local_path=str(actual_path),
            audio_url=self.publisher.episode_public_url(actual_filename),
            mime_type=generated.mime_type,
            file_size_bytes=generated.file_size_bytes,
            duration_seconds=generated.duration_seconds,
            bookmark_ids=[bm.id for bm in pending],
            notebook_id=generated.notebook_id,
            artifact_id=generated.artifact_id,
        )

        self.store.save_episode(episode)
        self.store.mark_bookmarks_included(episode.bookmark_ids, episode.id)
        return digest, episode, None

    def publish_feed(self) -> str:
        """Regenerate and publish the private RSS feed for all saved episodes."""
        episodes = self.store.list_episodes()
        feed_url = self.publisher.publish(episodes)
        for ep in episodes:
            self.store.save_episode(ep)
        return feed_url

    async def run(
        self,
        source: BookmarkSource | None = None,
        title: str | None = None,
        max_sync: int | None = None,
        max_bookmarks: int | None = None,
        min_bookmarks: int | None = None,
        skip_sync: bool = False,
        skip_enrichment: bool = False,
        dry_run: bool = False,
    ) -> PipelineRunResult:
        """Run the full Sync -> Enrich -> Generate -> Publish workflow."""
        sync_result: SyncResult | None = None
        if not skip_sync:
            sync_result = await self.sync_bookmarks(source=source, max_items=max_sync)

        digest, episode, reason = await self.generate_episode(
            title=title,
            max_bookmarks=max_bookmarks,
            min_bookmarks=min_bookmarks,
            skip_enrichment=skip_enrichment,
            dry_run=dry_run,
        )
        if episode is None:
            return PipelineRunResult(
                sync=sync_result,
                digest=digest,
                episode=None,
                feed_url=None,
                skipped_reason=reason,
            )

        feed_url = self.publish_feed()
        return PipelineRunResult(
            sync=sync_result,
            digest=digest,
            episode=episode,
            feed_url=feed_url,
        )
