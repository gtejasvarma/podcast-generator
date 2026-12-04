"""End-to-end pipeline orchestrator: Sync -> Enrich -> Plan Themes -> Generate -> Publish."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from podcast_generator.config import AppConfig
from podcast_generator.delivery.publisher import Publisher, create_publisher
from podcast_generator.enrichment.digest import build_digest, build_themed_digest
from podcast_generator.enrichment.extractor import ContentEnricher
from podcast_generator.enrichment.planner import (
    EditorialPlanner,
    NotebookLMEditorialPlanner,
    build_fallback_plan,
)
from podcast_generator.generators.base import AudioGenerator
from podcast_generator.generators.notebooklm import NotebookLMGenerator
from podcast_generator.models import (
    BookmarkItem,
    DigestDocument,
    EditorialPlan,
    Episode,
    utc_now,
)
from podcast_generator.sources.base import BookmarkSource
from podcast_generator.sources.twitter import TwitterBookmarkSource
from podcast_generator.sources.twitter_oauth import TwitterOAuthClient
from podcast_generator.storage.state import StateStore

logger = logging.getLogger(__name__)


@dataclass
class SyncResult:
    fetched: int
    inserted: int
    skipped_existing: int


@dataclass
class PipelineRunResult:
    sync: SyncResult | None
    digests: list[DigestDocument] = field(default_factory=list)
    episodes: list[Episode] = field(default_factory=list)
    feed_url: str | None = None
    plan: EditorialPlan | None = None
    skipped_reason: str | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def digest(self) -> DigestDocument | None:
        return self.digests[0] if self.digests else None

    @property
    def episode(self) -> Episode | None:
        return self.episodes[0] if self.episodes else None


class PodcastPipeline:
    """Coordinates bookmark syncing, enrichment, theme planning, NotebookLM generation, and RSS publishing."""

    def __init__(
        self,
        config: AppConfig,
        store: StateStore | None = None,
        source: BookmarkSource | None = None,
        enricher: ContentEnricher | None = None,
        planner: EditorialPlanner | None = None,
        generator: AudioGenerator | None = None,
        publisher: Publisher | None = None,
    ) -> None:
        self.config = config
        self.config.ensure_dirs()
        self.store = store or StateStore(config.db_path)
        self._source = source
        self.enricher = enricher or ContentEnricher(config.enrichment)
        self._planner = planner
        self.generator: AudioGenerator = generator or NotebookLMGenerator(config.notebooklm)
        self.publisher: Publisher = publisher or create_publisher(config)

    @property
    def source(self) -> BookmarkSource:
        if self._source is None:
            oauth = TwitterOAuthClient(self.config.twitter, self.store)
            self._source = TwitterBookmarkSource(self.config.twitter, oauth)
        return self._source

    @property
    def planner(self) -> EditorialPlanner:
        if self._planner is None:
            self._planner = NotebookLMEditorialPlanner(
                self.config.editorial,
                self.config.notebooklm,
            )
        return self._planner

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

    async def prepare_digests(
        self,
        title: str | None = None,
        max_bookmarks: int | None = None,
        min_bookmarks: int | None = None,
        skip_enrichment: bool = False,
        use_planner: bool | None = None,
        dry_run: bool = False,
        plan_in_dry_run: bool = False,
    ) -> tuple[list[DigestDocument], EditorialPlan | None, str | None]:
        """Select pending bookmarks, enrich links, plan themes/splits, and compile 1..N DigestDocuments."""
        planning_enabled = self.config.editorial.enabled if use_planner is None else use_planner
        default_limit = (
            self.config.editorial.max_bookmarks_per_run
            if planning_enabled
            else self.config.notebooklm.max_bookmarks_per_episode
        )
        limit = max_bookmarks or default_limit
        minimum = (
            min_bookmarks
            if min_bookmarks is not None
            else self.config.notebooklm.min_bookmarks_per_episode
        )

        pending = self.store.get_pending_bookmarks(limit=limit)
        if len(pending) < minimum:
            return (
                [],
                None,
                f"Only {len(pending)} pending bookmark(s) (minimum required: {minimum}).",
            )

        if not skip_enrichment:
            await self.enricher.enrich_bookmarks(pending)
            for bm in pending:
                self.store.update_bookmark_links(bm.id, bm.links)

        if not planning_enabled:
            digest = build_digest(
                pending,
                episode_title=title,
                attach_youtube_urls=self.config.enrichment.attach_youtube_urls,
            )
            digest_file = self.config.digests_dir / f"{digest.episode_id}.md"
            digest_file.write_text(digest.markdown_content, encoding="utf-8")
            return [digest], None, None

        # Run editorial planner unless this is an offline dry run (and no custom planner was injected)
        if dry_run and not plan_in_dry_run and self._planner is None:
            plan = build_fallback_plan(
                pending,
                self.config.editorial,
                self.config.notebooklm,
                reason="Offline dry run (skipped NotebookLM chat planner; pass --with-planner to run live planning).",
            )
        else:
            plan = await self.planner.plan_episodes(pending)

        batch_ts = utc_now()
        plan_file = self.config.digests_dir / f"plan-{batch_ts.strftime('%Y%m%d-%H%M%S')}.json"
        plan_file.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

        bookmarks_by_id = {bm.id: bm for bm in pending}
        digests: list[DigestDocument] = []
        multi = len(plan.episodes) > 1

        for idx, planned_ep in enumerate(plan.episodes, start=1):
            if title and not multi:
                planned_ep = planned_ep.model_copy(update={"title": title})
            elif title and multi:
                planned_ep = planned_ep.model_copy(update={"title": f"{title} — Part {idx}"})

            digest = build_themed_digest(
                planned_ep,
                bookmarks_by_id,
                self.config.editorial,
                now=batch_ts,
                attach_youtube_urls=self.config.enrichment.attach_youtube_urls,
                id_suffix=f"p{idx}" if multi else None,
            )
            digest_file = self.config.digests_dir / f"{digest.episode_id}.md"
            digest_file.write_text(digest.markdown_content, encoding="utf-8")
            digests.append(digest)

        return digests, plan, None

    async def prepare_digest(
        self,
        title: str | None = None,
        max_bookmarks: int | None = None,
        min_bookmarks: int | None = None,
        skip_enrichment: bool = False,
    ) -> tuple[DigestDocument | None, list[BookmarkItem], str | None]:
        """Legacy single-digest helper (returns the first compiled DigestDocument)."""
        digests, _, reason = await self.prepare_digests(
            title=title,
            max_bookmarks=max_bookmarks,
            min_bookmarks=min_bookmarks,
            skip_enrichment=skip_enrichment,
            use_planner=False,
        )
        if not digests:
            return None, [], reason
        pending = self.store.get_pending_bookmarks(limit=len(digests[0].bookmark_ids))
        return digests[0], pending, None

    async def generate_episodes(
        self,
        title: str | None = None,
        max_bookmarks: int | None = None,
        min_bookmarks: int | None = None,
        skip_enrichment: bool = False,
        dry_run: bool = False,
        use_planner: bool | None = None,
        plan_in_dry_run: bool = False,
        publish_incrementally: bool = False,
    ) -> tuple[list[DigestDocument], list[Episode], EditorialPlan | None, str | None, str | None, list[str]]:
        """Plan themes and generate 1..N podcast episodes via NotebookLM.

        When `publish_incrementally=True`, each episode is saved and published to the RSS feed
        immediately upon completion so partial failures never lose earlier episodes.
        """
        digests, plan, reason = await self.prepare_digests(
            title=title,
            max_bookmarks=max_bookmarks,
            min_bookmarks=min_bookmarks,
            skip_enrichment=skip_enrichment,
            use_planner=use_planner,
            dry_run=dry_run,
            plan_in_dry_run=plan_in_dry_run,
        )
        if not digests:
            return [], [], plan, None, reason, []

        if dry_run:
            return (
                digests,
                [],
                plan,
                None,
                f"Dry run complete — compiled {len(digests)} digest(s) without generating audio.",
                [],
            )

        audio_dir = self.config.data_dir / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)

        episodes: list[Episode] = []
        errors: list[str] = []
        feed_url: str | None = None

        for digest in digests:
            audio_output_path = audio_dir / f"{digest.episode_id}.m4a"
            try:
                generated = await self.generator.generate(digest, audio_output_path)
            except Exception as exc:  # noqa: BLE001
                err_msg = f"Failed generating '{digest.title}' ({digest.episode_id}): {exc}"
                logger.error(err_msg)
                errors.append(err_msg)
                # Keep any earlier episodes published and leave this episode's bookmarks pending
                continue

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
                bookmark_ids=list(digest.bookmark_ids),
                notebook_id=generated.notebook_id,
                artifact_id=generated.artifact_id,
            )

            self.store.save_episode(episode)
            self.store.mark_bookmarks_included(episode.bookmark_ids, episode.id)
            episodes.append(episode)

            if publish_incrementally:
                feed_url = self.publish_feed()

        if not episodes and errors:
            raise RuntimeError(f"All episode generations failed: {'; '.join(errors)}")

        return digests, episodes, plan, feed_url, None, errors

    async def generate_episode(
        self,
        title: str | None = None,
        max_bookmarks: int | None = None,
        min_bookmarks: int | None = None,
        skip_enrichment: bool = False,
        dry_run: bool = False,
    ) -> tuple[DigestDocument | None, Episode | None, str | None]:
        """Backwards-compatible helper returning the first generated digest & episode."""
        digests, episodes, _, _, reason, _ = await self.generate_episodes(
            title=title,
            max_bookmarks=max_bookmarks,
            min_bookmarks=min_bookmarks,
            skip_enrichment=skip_enrichment,
            dry_run=dry_run,
        )
        return (
            digests[0] if digests else None,
            episodes[0] if episodes else None,
            reason,
        )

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
        use_planner: bool | None = None,
        plan_in_dry_run: bool = False,
    ) -> PipelineRunResult:
        """Run the full Sync -> Enrich -> Plan Themes -> Generate -> Publish workflow."""
        sync_result: SyncResult | None = None
        if not skip_sync:
            sync_result = await self.sync_bookmarks(source=source, max_items=max_sync)

        digests, episodes, plan, feed_url, reason, errors = await self.generate_episodes(
            title=title,
            max_bookmarks=max_bookmarks,
            min_bookmarks=min_bookmarks,
            skip_enrichment=skip_enrichment,
            dry_run=dry_run,
            use_planner=use_planner,
            plan_in_dry_run=plan_in_dry_run,
            publish_incrementally=True,
        )
        if not episodes:
            return PipelineRunResult(
                sync=sync_result,
                digests=digests,
                episodes=[],
                feed_url=None,
                plan=plan,
                skipped_reason=reason,
                errors=errors,
            )

        if feed_url is None:
            feed_url = self.publish_feed()

        return PipelineRunResult(
            sync=sync_result,
            digests=digests,
            episodes=episodes,
            feed_url=feed_url,
            plan=plan,
            errors=errors,
        )
