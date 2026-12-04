"""Theme clustering, episode splitting, and format selection via NotebookLM chat."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any, Callable, Protocol

from notebooklm import NotebookLMClient

from podcast_generator.config import EditorialConfig, NotebookLMConfig
from podcast_generator.models import (
    AudioFormatName,
    AudioLengthName,
    BookmarkItem,
    EditorialPlan,
    PlannedEpisode,
    ThemeGroup,
    utc_now,
)

logger = logging.getLogger(__name__)

VALID_FORMATS: set[str] = {"deep_dive", "brief", "critique", "debate"}
VALID_LENGTHS: set[str] = {"short", "default", "long"}
VALID_PILLARS: set[str] = {"product_sense", "metrics", "behavioral", "leadership"}


class EditorialPlanner(Protocol):
    """Clusters enriched bookmarks into 1..N theme-driven podcast episode plans."""

    async def plan_episodes(self, bookmarks: list[BookmarkItem]) -> EditorialPlan:
        """Analyze pending bookmarks and return a validated EditorialPlan."""
        ...


def build_planning_catalog(bookmarks: list[BookmarkItem], max_article_excerpt: int = 1200) -> str:
    """Compile a concise catalog of pending bookmarks for the NotebookLM editorial planner."""
    lines: list[str] = [
        f"# Pending Bookmarks Catalog ({len(bookmarks)} items)",
        "",
        "Use the exact `BOOKMARK_ID` values below when assigning bookmarks to themes and episodes.",
        "",
    ]

    for idx, bm in enumerate(bookmarks, start=1):
        author = (
            f"{bm.author_name} (@{bm.author_handle})"
            if bm.author_name and bm.author_handle
            else (f"@{bm.author_handle}" if bm.author_handle else "Unknown Author")
        )
        lines.append(f"## Item {idx} | BOOKMARK_ID: {bm.id}")
        lines.append(f"- Author: {author}")
        lines.append(f"- Post: {bm.text.strip()}")
        if bm.quoted_text:
            q_author = f"@{bm.quoted_author}" if bm.quoted_author else "Quoted"
            lines.append(f"- Quoted ({q_author}): {bm.quoted_text.strip()}")
        for link in bm.links:
            label = link.title or link.canonical_url
            if link.content_type == "youtube":
                lines.append(f"- Linked YouTube Video: {label} ({link.canonical_url})")
            elif link.extracted_text:
                excerpt = re.sub(r"\s+", " ", link.extracted_text).strip()[:max_article_excerpt]
                lines.append(f"- Linked Article: {label}")
                lines.append(f"  Excerpt: {excerpt}")
            elif link.description:
                lines.append(f"- Linked Reference: {label} — {link.description}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def build_planning_prompt(
    editorial: EditorialConfig,
    bookmark_count: int,
) -> str:
    """Construct the JSON editorial planning prompt for NotebookLM chat."""
    thinker_lines = []
    for t in editorial.thinkers:
        pillars_str = ", ".join(t.pillars) if t.pillars else "general"
        thinker_lines.append(f"- {t.name} [{pillars_str}]: {t.mental_models}")
    thinkers_block = "\n".join(thinker_lines) if thinker_lines else "- (none configured)"
    pillars_list = ", ".join(editorial.focus_pillars)

    wildcard_rule = (
        "If 1-3 bookmarks are genuine 1-off items that don't fit any main theme, put their IDs "
        "in `wildcard_bookmark_ids` on the FINAL episode so they become a fun closing 'Quick Signals & Wildcards' segment."
        if editorial.include_wildcards_segment
        else "Assign every bookmark to a theme; leave `wildcard_bookmark_ids` empty."
    )

    return f"""You are the executive producer and editorial planner for a private podcast listened to by a {editorial.persona}.
Your listener wants to maximize interestingness, learning, surprise, and fun — NEVER rush rich topics just to keep episodes short.

Analyze ALL {bookmark_count} bookmarks in the attached catalog and organize them into natural, content-driven themes and 1 to {editorial.max_episodes_per_run} focused podcast episodes.

EDITORIAL RULES:
1. Discover themes organically from what the authors are actually saying today. Some themes will relate to product, customer behavior, UX decisions, metrics, or leadership; other themes may be non-PM (e.g., science, hardware, robotics, history, macro) and that is completely fine — mark `is_pm_relevant: false` for non-PM themes and do NOT force an artificial PM angle onto them.
2. Splitting into multiple episodes (up to {editorial.max_episodes_per_run} episodes):
   - Split into separate episodes whenever themes belong to genuinely distinct domains OR when a rich theme (e.g. 3+ substantial bookmarks, or bookmarks with deep articles/YouTube talks) deserves its own dedicated episode.
   - Keep closely related themes together in one cohesive episode when they reinforce a shared narrative.
   - Every episode title must be punchy, intriguing, and editorial (e.g., "Why Users Rebel Against Frictionless UX"), NOT a generic date/count label.
3. Choose the best NotebookLM `audio_format` per episode:
   - "deep_dive": Best for rich systems thinking, behavioral psychology, customer observations, product craft, or multi-angle synthesis.
   - "critique": Best for product/UX decision teardowns, launches, strategy critiques, metric pitfalls, or leadership anti-patterns.
   - "debate": Best when bookmarks present sharp tension, contrarian viewpoints, or genuine trade-offs.
   - "brief": Best only for light standalone signals or a short wildcards-only roundup.
4. Choose `audio_length` per episode based on how much time the topic genuinely deserves (do NOT rush):
   - "long": Default choice for meaty themes, rich articles/videos, or deep mental-model exploration (give the topic full room to breathe).
   - "default": Moderate depth (2-3 lighter bookmarks).
   - "short": Only for genuinely brief/light topics.
5. For each PM-relevant theme (`is_pm_relevant: true`):
   - Pick the relevant `focus_pillars` from: [{pillars_list}].
   - Pick 1-2 `featured_thinkers` from the roster below whose specific mental models genuinely illuminate THIS theme (never pick randomly; leave empty for non-PM themes).
6. {wildcard_rule}
7. Use ONLY exact `BOOKMARK_ID` strings from the catalog. Every bookmark ID should appear at most once.

THINKER ROSTER:
{thinkers_block}

Respond with ONLY valid JSON (no markdown commentary outside the JSON object) matching this exact schema:
{{
  "planner_notes": "Brief editorial rationale for how today's bookmarks were grouped and split",
  "episodes": [
    {{
      "title": "Punchy Editorial Episode Title",
      "audio_format": "deep_dive",
      "audio_length": "long",
      "format_rationale": "Why this format and length best serve these themes",
      "themes": [
        {{
          "name": "Theme Title",
          "core_thesis": "1-2 sentence synthesis of what the authors are actually saying and why it matters",
          "is_pm_relevant": true,
          "focus_pillars": ["product_sense", "behavioral"],
          "featured_thinkers": ["Shreyas Doshi", "Rory Sutherland"],
          "bookmark_ids": ["id_1", "id_2"]
        }}
      ],
      "wildcard_bookmark_ids": []
    }}
  ]
}}"""


def extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Extract a JSON object from an LLM answer (handles markdown code fences and prose)."""
    text = raw_text.strip()
    if not text:
        raise ValueError("Planner returned an empty response.")

    # Try fenced ```json ... ``` blocks first
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        return json.loads(fence_match.group(1))

    # Try direct JSON parse
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    # Fallback: find the outermost balanced {...} slice
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed

    raise ValueError("Could not extract a valid JSON object from planner response.")


def build_fallback_plan(
    bookmarks: list[BookmarkItem],
    editorial: EditorialConfig,
    notebooklm_cfg: NotebookLMConfig,
    now: datetime | None = None,
    reason: str = "Fallback single-episode plan",
) -> EditorialPlan:
    """Create a safe single-episode thematic plan if LLM planning is unavailable or fails."""
    ts = now or utc_now()
    date_label = ts.strftime("%B %d, %Y")
    fmt: AudioFormatName = (
        "deep_dive" if notebooklm_cfg.audio_format == "auto" else notebooklm_cfg.audio_format
    )
    length: AudioLengthName = (
        "long" if notebooklm_cfg.audio_length == "auto" else notebooklm_cfg.audio_length
    )
    default_thinkers = [t.name for t in editorial.thinkers[:2]]
    return EditorialPlan(
        planner_notes=reason,
        episodes=[
            PlannedEpisode(
                title=f"Product & Ideas Digest — {date_label}",
                audio_format=fmt,
                audio_length=length,
                format_rationale="Fallback cohesive deep dive across all pending bookmarks.",
                themes=[
                    ThemeGroup(
                        name="Today's Curated Signals & Product Learnings",
                        core_thesis=(
                            "Synthesize the strongest insights, customer behavior patterns, "
                            "and surprising ideas across today's saved bookmarks."
                        ),
                        is_pm_relevant=True,
                        focus_pillars=list(editorial.focus_pillars),
                        featured_thinkers=default_thinkers,
                        bookmark_ids=[bm.id for bm in bookmarks],
                    )
                ],
                wildcard_bookmark_ids=[],
            )
        ],
    )


def reconcile_plan(
    raw_payload: dict[str, Any],
    bookmarks: list[BookmarkItem],
    editorial: EditorialConfig,
    notebooklm_cfg: NotebookLMConfig,
    now: datetime | None = None,
) -> EditorialPlan:
    """Validate, sanitize, and reconcile an LLM-generated editorial plan against actual bookmarks."""
    valid_ids = {bm.id for bm in bookmarks}
    ordered_input_ids = [bm.id for bm in bookmarks]
    known_thinkers = {t.name.lower(): t.name for t in editorial.thinkers}

    raw_episodes = raw_payload.get("episodes")
    if not isinstance(raw_episodes, list) or not raw_episodes:
        return build_fallback_plan(
            bookmarks,
            editorial,
            notebooklm_cfg,
            now=now,
            reason="Planner returned no episodes; using fallback plan.",
        )

    truncated_overflow = len(raw_episodes) > editorial.max_episodes_per_run
    candidate_episodes = raw_episodes[: editorial.max_episodes_per_run]

    used_ids: set[str] = set()
    cleaned_episodes: list[PlannedEpisode] = []

    for idx, raw_ep in enumerate(candidate_episodes, start=1):
        if not isinstance(raw_ep, dict):
            continue

        raw_fmt = str(raw_ep.get("audio_format") or "deep_dive").strip().lower()
        chosen_fmt: AudioFormatName = (
            raw_fmt if raw_fmt in VALID_FORMATS else "deep_dive"  # type: ignore[assignment]
        )
        if notebooklm_cfg.audio_format != "auto":
            chosen_fmt = notebooklm_cfg.audio_format

        raw_len = str(raw_ep.get("audio_length") or "long").strip().lower()
        chosen_len: AudioLengthName = (
            raw_len if raw_len in VALID_LENGTHS else "long"  # type: ignore[assignment]
        )
        if notebooklm_cfg.audio_length != "auto":
            chosen_len = notebooklm_cfg.audio_length

        cleaned_themes: list[ThemeGroup] = []
        for raw_theme in raw_ep.get("themes") or []:
            if not isinstance(raw_theme, dict):
                continue
            theme_ids: list[str] = []
            for raw_bid in raw_theme.get("bookmark_ids") or []:
                bid = str(raw_bid).strip()
                if bid in valid_ids and bid not in used_ids:
                    used_ids.add(bid)
                    theme_ids.append(bid)
            if not theme_ids:
                continue

            is_pm = bool(raw_theme.get("is_pm_relevant", True))
            pillars = [
                str(p).strip().lower()
                for p in (raw_theme.get("focus_pillars") or [])
                if str(p).strip().lower() in VALID_PILLARS
            ]
            thinkers: list[str] = []
            if is_pm:
                for raw_t in raw_theme.get("featured_thinkers") or []:
                    key = str(raw_t).strip().lower()
                    if key in known_thinkers and known_thinkers[key] not in thinkers:
                        thinkers.append(known_thinkers[key])
                    elif str(raw_t).strip() and str(raw_t).strip() not in thinkers:
                        # Allow thoughtful thinker suggestions outside the base roster too
                        thinkers.append(str(raw_t).strip())

            cleaned_themes.append(
                ThemeGroup(
                    name=str(raw_theme.get("name") or f"Theme {len(cleaned_themes) + 1}").strip(),
                    core_thesis=str(raw_theme.get("core_thesis") or "").strip(),
                    is_pm_relevant=is_pm,
                    focus_pillars=pillars,
                    featured_thinkers=thinkers[:3],
                    bookmark_ids=theme_ids,
                )
            )

        wildcards: list[str] = []
        if editorial.include_wildcards_segment:
            for raw_bid in raw_ep.get("wildcard_bookmark_ids") or []:
                bid = str(raw_bid).strip()
                if bid in valid_ids and bid not in used_ids:
                    used_ids.add(bid)
                    wildcards.append(bid)

        if not cleaned_themes and not wildcards:
            continue

        title = str(raw_ep.get("title") or "").strip()
        if not title:
            title = cleaned_themes[0].name if cleaned_themes else f"Quick Signals & Wildcards #{idx}"

        cleaned_episodes.append(
            PlannedEpisode(
                title=title,
                audio_format=chosen_fmt,
                audio_length=chosen_len,
                format_rationale=str(raw_ep.get("format_rationale") or "").strip(),
                themes=cleaned_themes,
                wildcard_bookmark_ids=wildcards,
            )
        )

    if not cleaned_episodes:
        return build_fallback_plan(
            bookmarks,
            editorial,
            notebooklm_cfg,
            now=now,
            reason="No valid bookmark assignments in planner output; using fallback plan.",
        )

    # Sweep accidentally omitted bookmarks into the closing wildcards segment
    # (unless episodes were intentionally capped by max_episodes_per_run, in which case
    # overflow bookmarks remain pending for the next run).
    if not truncated_overflow:
        missing_ids = [bid for bid in ordered_input_ids if bid not in used_ids]
        if missing_ids:
            if editorial.include_wildcards_segment:
                cleaned_episodes[-1].wildcard_bookmark_ids.extend(missing_ids)
            elif cleaned_episodes[-1].themes:
                cleaned_episodes[-1].themes[-1].bookmark_ids.extend(missing_ids)
            else:
                cleaned_episodes[-1].wildcard_bookmark_ids.extend(missing_ids)

    return EditorialPlan(
        episodes=cleaned_episodes,
        planner_notes=str(raw_payload.get("planner_notes") or "").strip(),
    )


class NotebookLMEditorialPlanner:
    """Uses NotebookLM's built-in chat on a temporary triage notebook to cluster & plan episodes."""

    def __init__(
        self,
        editorial_config: EditorialConfig,
        notebooklm_config: NotebookLMConfig,
        client_factory: Callable[..., object] | None = None,
    ) -> None:
        self.editorial_config = editorial_config
        self.notebooklm_config = notebooklm_config
        self._client_factory = client_factory or NotebookLMClient.from_storage

    async def plan_episodes(self, bookmarks: list[BookmarkItem]) -> EditorialPlan:
        """Upload a compact bookmark catalog to a temporary NotebookLM notebook and ask for a JSON plan."""
        if not bookmarks:
            return EditorialPlan(episodes=[], planner_notes="No bookmarks to plan.")

        client_kwargs: dict[str, object] = {}
        if self.notebooklm_config.storage_path:
            client_kwargs["path"] = self.notebooklm_config.storage_path
        elif self.notebooklm_config.profile:
            client_kwargs["profile"] = self.notebooklm_config.profile

        catalog_md = build_planning_catalog(bookmarks)
        prompt = build_planning_prompt(self.editorial_config, len(bookmarks))

        try:
            async with self._client_factory(**client_kwargs) as client:
                notebook = await client.notebooks.create(title="Podcast Editorial Planner (Temp)")
                notebook_id = notebook.id
                try:
                    source = await client.sources.add_text(
                        notebook_id,
                        title="Pending Bookmarks Catalog",
                        content=catalog_md,
                        wait=True,
                        wait_timeout=self.notebooklm_config.source_wait_timeout_seconds,
                    )
                    ask_result = await client.chat.ask(
                        notebook_id,
                        question=prompt,
                        source_ids=[source.id],
                    )
                    raw_answer = getattr(ask_result, "answer", "") or ""
                    payload = extract_json_payload(raw_answer)
                    return reconcile_plan(
                        payload,
                        bookmarks,
                        self.editorial_config,
                        self.notebooklm_config,
                    )
                finally:
                    try:
                        await client.notebooks.delete(notebook_id)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "Failed to delete temporary planning notebook %s: %s",
                            notebook_id,
                            exc,
                        )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "NotebookLM editorial planning failed (%s); falling back to single cohesive episode.",
                exc,
            )
            return build_fallback_plan(
                bookmarks,
                self.editorial_config,
                self.notebooklm_config,
                reason=f"Planner fallback after error: {exc}",
            )
