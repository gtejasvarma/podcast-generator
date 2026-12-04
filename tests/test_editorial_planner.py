"""Tests for editorial theme planning, PM thinker prompts, and multi-episode splitting."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from podcast_generator.config import AppConfig, EditorialConfig, EnrichmentConfig, NotebookLMConfig, PodcastFeedConfig
from podcast_generator.enrichment.digest import build_themed_digest
from podcast_generator.enrichment.planner import (
    NotebookLMEditorialPlanner,
    extract_json_payload,
    reconcile_plan,
)
from podcast_generator.models import (
    BookmarkItem,
    DigestDocument,
    EditorialPlan,
    GeneratedAudio,
    PlannedEpisode,
    ThemeGroup,
)
from podcast_generator.pipeline import PodcastPipeline
from podcast_generator.sources.json_file import JsonFileBookmarkSource


def _sample_bookmarks() -> list[BookmarkItem]:
    return [
        BookmarkItem(
            id="b1",
            author_handle="pm_craft",
            author_name="PM Craft",
            text="Adding a tiny friction step before deleting an account cut accidental churn by 40%.",
            url="https://x.com/pm_craft/status/b1",
        ),
        BookmarkItem(
            id="b2",
            author_handle="ux_obs",
            author_name="UX Observer",
            text="Users abandoned our 'magic' 1-click AI setup until we showed a live preview of what it would change.",
            url="https://x.com/ux_obs/status/b2",
        ),
        BookmarkItem(
            id="b3",
            author_handle="growth_ops",
            author_name="Growth Ops",
            text="Optimizing activation rate without a 30-day retention guardrail caused low-intent signups to spike.",
            url="https://x.com/growth_ops/status/b3",
        ),
        BookmarkItem(
            id="b4",
            author_handle="robotics_lab",
            author_name="Robotics Lab",
            text="New tactile fingertips let dexterous robot hands manipulate deformable cables reliably.",
            url="https://x.com/robotics_lab/status/b4",
        ),
        BookmarkItem(
            id="b5",
            author_handle="random_signal",
            author_name="Random Signal",
            text="Interesting essay on how medieval guild apprenticeships shaped modern craft traditions.",
            url="https://x.com/random_signal/status/b5",
        ),
    ]


def test_extract_json_payload_handles_fences_and_prose():
    raw = 'Here is your plan:\n```json\n{"planner_notes": "ok", "episodes": []}\n```\nEnjoy!'
    parsed = extract_json_payload(raw)
    assert parsed == {"planner_notes": "ok", "episodes": []}


def test_reconcile_plan_splits_episodes_dedups_and_sweeps_missing_to_wildcards():
    bookmarks = _sample_bookmarks()
    editorial = EditorialConfig(max_episodes_per_run=5, include_wildcards_segment=True)
    nlm_cfg = NotebookLMConfig(audio_format="auto", audio_length="auto")

    raw_payload = {
        "planner_notes": "Split product psychology vs robotics; sweep unrelated essay to wildcards.",
        "episodes": [
            {
                "title": "Why Users Rebel Against Frictionless AI UX",
                "audio_format": "critique",
                "audio_length": "long",
                "format_rationale": "Sharp product/UX teardown of friction and trust.",
                "themes": [
                    {
                        "name": "Productive Friction & User Trust",
                        "core_thesis": "Frictionless isn't always better; users want visibility and control.",
                        "is_pm_relevant": True,
                        "focus_pillars": ["product_sense", "behavioral"],
                        "featured_thinkers": ["shreyas doshi", "Rory Sutherland", "Ami Vora"],
                        "bookmark_ids": ["b1", "b2", "hallucinated_id"],
                    },
                    {
                        "name": "Metric Gaming & Retention Guardrails",
                        "core_thesis": "Unchecked activation metrics destroy downstream retention.",
                        "is_pm_relevant": True,
                        "focus_pillars": ["metrics"],
                        "featured_thinkers": ["Gibson Biddle", "Ron Kohavi"],
                        "bookmark_ids": ["b3", "b1"],  # b1 duplicate should be stripped
                    },
                ],
                "wildcard_bookmark_ids": [],
            },
            {
                "title": "Tactile Intelligence in Modern Robotics",
                "audio_format": "deep_dive",
                "audio_length": "default",
                "format_rationale": "Explore hardware breakthrough on its own terms.",
                "themes": [
                    {
                        "name": "Dexterous Manipulation",
                        "core_thesis": "Tactile feedback unlocks real-world robotics.",
                        "is_pm_relevant": False,
                        "focus_pillars": [],
                        "featured_thinkers": ["Paul Graham"],  # ignored because is_pm_relevant=False
                        "bookmark_ids": ["b4"],
                    }
                ],
                "wildcard_bookmark_ids": [],
            },
        ],
    }

    plan = reconcile_plan(raw_payload, bookmarks, editorial, nlm_cfg)
    assert len(plan.episodes) == 2

    ep1, ep2 = plan.episodes
    assert ep1.audio_format == "critique"
    assert ep1.audio_length == "long"
    assert ep1.themes[0].bookmark_ids == ["b1", "b2"]
    assert ep1.themes[0].featured_thinkers == ["Shreyas Doshi", "Rory Sutherland", "Ami Vora"]
    assert ep1.themes[1].bookmark_ids == ["b3"]

    assert ep2.audio_format == "deep_dive"
    assert ep2.audio_length == "default"
    assert ep2.themes[0].is_pm_relevant is False
    assert ep2.themes[0].featured_thinkers == []
    # b5 was omitted by the LLM, so reconcile_plan sweeps it into the final episode's wildcards
    assert ep2.wildcard_bookmark_ids == ["b5"]


def test_reconcile_plan_respects_pinned_format_and_max_episodes():
    bookmarks = _sample_bookmarks()
    editorial = EditorialConfig(max_episodes_per_run=1)
    nlm_cfg = NotebookLMConfig(audio_format="debate", audio_length="short")

    raw_payload = {
        "episodes": [
            {
                "title": "Ep 1",
                "audio_format": "critique",
                "audio_length": "long",
                "themes": [{"name": "T1", "bookmark_ids": ["b1", "b2"]}],
            },
            {
                "title": "Ep 2 (Overflow)",
                "audio_format": "deep_dive",
                "audio_length": "long",
                "themes": [{"name": "T2", "bookmark_ids": ["b3", "b4", "b5"]}],
            },
        ]
    }
    plan = reconcile_plan(raw_payload, bookmarks, editorial, nlm_cfg)
    assert len(plan.episodes) == 1
    assert plan.episodes[0].audio_format == "debate"
    assert plan.episodes[0].audio_length == "short"
    # Overflow bookmarks from Ep 2 remain unscheduled (pending for next run), not crammed into Ep 1
    assert plan.episodes[0].all_bookmark_ids == ["b1", "b2"]


def test_build_themed_digest_includes_thinkers_pm_beats_and_wildcards():
    bookmarks = _sample_bookmarks()
    bookmarks_by_id = {b.id: b for b in bookmarks}
    editorial = EditorialConfig()

    planned = PlannedEpisode(
        title="Product Craft & Consumer Psychology",
        audio_format="critique",
        audio_length="long",
        format_rationale="Teardown of UX friction and consumer habits.",
        themes=[
            ThemeGroup(
                name="Productive Friction & Customer Truth",
                core_thesis="Users prefer clarity and control over opaque magic.",
                is_pm_relevant=True,
                focus_pillars=["product_sense", "behavioral"],
                featured_thinkers=["Shreyas Doshi", "Nikhil Vora", "Paul Graham"],
                bookmark_ids=["b1", "b2"],
            ),
            ThemeGroup(
                name="Tactile Robotics",
                core_thesis="Hardware breakthroughs in dexterity.",
                is_pm_relevant=False,
                bookmark_ids=["b4"],
            ),
        ],
        wildcard_bookmark_ids=["b5"],
    )

    digest = build_themed_digest(planned, bookmarks_by_id, editorial)
    assert digest.audio_format == "critique"
    assert digest.audio_length == "long"
    assert digest.bookmark_ids == ["b1", "b2", "b4", "b5"]

    # Markdown digest is organized by theme + closing wildcards segment
    assert "## Theme 1: Productive Friction & Customer Truth" in digest.markdown_content
    assert "**Shreyas Doshi**" in digest.markdown_content
    assert "**Nikhil Vora**" in digest.markdown_content
    assert "**Paul Graham**" in digest.markdown_content
    assert "## Theme 2: Tactile Robotics" in digest.markdown_content
    assert "## Closing Segment: Quick Signals & Wildcards" in digest.markdown_content

    # Show notes are grouped by theme + wildcards
    assert "<h3>Theme 1: Productive Friction &amp; Customer Truth</h3>" in digest.show_notes_html
    assert "<h3>Quick Signals &amp; Wildcards</h3>" in digest.show_notes_html

    # Host prompt includes PM synthesis beats, non-PM authenticity guidance, format coaching, and wildcards
    assert digest.instructions is not None
    assert "FORMAT STYLE (Critique)" in digest.instructions
    assert "Think Like World-Class Product Minds" in digest.instructions
    assert "FOR NON-PM THEMES" in digest.instructions
    assert "Quick Signals & Wildcards" in digest.instructions


@pytest.mark.asyncio
async def test_notebooklm_editorial_planner_creates_queries_and_deletes_temp_notebook():
    bookmarks = _sample_bookmarks()[:3]
    calls: list[tuple] = []

    class _FakeClient:
        def __init__(self) -> None:
            self.notebooks = SimpleNamespace(
                create=self._create,
                delete=self._delete,
            )
            self.sources = SimpleNamespace(add_text=self._add_text)
            self.chat = SimpleNamespace(ask=self._ask)

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def _create(self, title: str):
            calls.append(("create", title))
            return SimpleNamespace(id="nb-plan-temp")

        async def _delete(self, notebook_id: str):
            calls.append(("delete", notebook_id))

        async def _add_text(self, notebook_id: str, title: str, content: str, wait: bool, wait_timeout: float):
            calls.append(("add_text", notebook_id, "BOOKMARK_ID: b1" in content))
            return SimpleNamespace(id="src-catalog")

        async def _ask(self, notebook_id: str, question: str, source_ids=None):
            calls.append(("ask", notebook_id, "Gibson Biddle" in question and "Ami Vora" in question))
            answer = """```json
            {
              "planner_notes": "Grouped into 1 sharp PM episode",
              "episodes": [
                {
                  "title": "UX Friction & Metric Guardrails",
                  "audio_format": "critique",
                  "audio_length": "long",
                  "themes": [
                    {
                      "name": "Friction & Guardrails",
                      "core_thesis": "Great products balance friction and long-term retention.",
                      "is_pm_relevant": true,
                      "focus_pillars": ["product_sense", "metrics"],
                      "featured_thinkers": ["Ami Vora", "Gibson Biddle"],
                      "bookmark_ids": ["b1", "b2", "b3"]
                    }
                  ],
                  "wildcard_bookmark_ids": []
                }
              ]
            }
            ```"""
            return SimpleNamespace(answer=answer)

    planner = NotebookLMEditorialPlanner(
        EditorialConfig(),
        NotebookLMConfig(),
        client_factory=lambda **kw: _FakeClient(),
    )
    plan = await planner.plan_episodes(bookmarks)

    assert len(plan.episodes) == 1
    assert plan.episodes[0].title == "UX Friction & Metric Guardrails"
    assert plan.episodes[0].audio_format == "critique"
    assert plan.episodes[0].themes[0].featured_thinkers == ["Ami Vora", "Gibson Biddle"]
    assert [c[0] for c in calls] == ["create", "add_text", "ask", "delete"]
    assert calls[1][2] is True  # catalog included BOOKMARK_ID: b1
    assert calls[2][2] is True  # prompt included updated thinkers roster


@pytest.mark.asyncio
async def test_pipeline_multi_episode_split_and_partial_failure_resilience(tmp_path):
    sample_file = Path(__file__).resolve().parent.parent / "examples" / "sample_bookmarks.json"
    cfg = AppConfig(
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
        enrichment=EnrichmentConfig(fetch_linked_articles=False),
        editorial=EditorialConfig(enabled=True, max_episodes_per_run=5),
        podcast=PodcastFeedConfig(
            base_url="https://commute.example.com",
            feed_token="tok-multi",
        ),
    )

    class _TwoEpisodePlanner:
        async def plan_episodes(self, bookmarks: list[BookmarkItem]) -> EditorialPlan:
            return EditorialPlan(
                episodes=[
                    PlannedEpisode(
                        title="AI Verification Loops & Local-First Tools",
                        audio_format="deep_dive",
                        audio_length="long",
                        themes=[
                            ThemeGroup(
                                name="Tight Feedback Loops",
                                core_thesis="Fast verification loops compound engineering leverage.",
                                is_pm_relevant=True,
                                focus_pillars=["product_sense"],
                                featured_thinkers=["Paul Graham", "Shreyas Doshi"],
                                bookmark_ids=[bookmarks[0].id, bookmarks[1].id],
                            )
                        ],
                    ),
                    PlannedEpisode(
                        title="Scientific Discovery & Fast Feedback",
                        audio_format="debate",
                        audio_length="default",
                        themes=[
                            ThemeGroup(
                                name="Instruments & Science",
                                core_thesis="Better instruments speed up discovery.",
                                is_pm_relevant=False,
                                bookmark_ids=[bookmarks[2].id],
                            )
                        ],
                    ),
                ]
            )

    seen_digests: list[DigestDocument] = []

    class _PartialFailGenerator:
        async def generate(self, digest: DigestDocument, output_path: Path) -> GeneratedAudio:
            seen_digests.append(digest)
            if len(seen_digests) == 2:
                raise RuntimeError("Simulated NotebookLM quota limit on episode 2")
            output_path.parent.mkdir(parents=True, exist_ok=True)
            payload = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 512
            output_path.write_bytes(payload)
            return GeneratedAudio(
                file_path=output_path,
                mime_type="audio/mp4",
                file_size_bytes=len(payload),
                duration_seconds=900,
                notebook_id=f"nb-{len(seen_digests)}",
                artifact_id=f"art-{len(seen_digests)}",
            )

    pipeline = PodcastPipeline(
        config=cfg,
        source=JsonFileBookmarkSource(sample_file),
        planner=_TwoEpisodePlanner(),
        generator=_PartialFailGenerator(),
    )

    result = await pipeline.run()
    # Episode 1 succeeded and was published; Episode 2 failed gracefully
    assert len(result.episodes) == 1
    assert len(result.errors) == 1
    assert result.episodes[0].title == "AI Verification Loops & Local-First Tools"
    assert seen_digests[0].audio_format == "deep_dive"
    assert seen_digests[0].audio_length == "long"
    assert seen_digests[1].audio_format == "debate"
    assert seen_digests[1].audio_length == "default"

    # Episode 1's 2 bookmarks are marked included; Episode 2's 1 bookmark remains pending!
    counts = pipeline.store.get_bookmark_counts()
    assert counts["included"] == 2
    assert counts["pending"] == 1

    # RSS feed already contains Episode 1
    feed_xml = (cfg.output_dir / "feeds" / "tok-multi" / "feed.xml").read_text("utf-8")
    assert "AI Verification Loops &amp; Local-First Tools" in feed_xml
