"""Compiles enriched bookmarks into NotebookLM Markdown digests, tailored prompts, and show notes."""

from __future__ import annotations

import html
import re
from datetime import datetime

from podcast_generator.config import EditorialConfig, ThinkerProfile
from podcast_generator.models import (
    AudioFormatName,
    BookmarkItem,
    DigestDocument,
    PlannedEpisode,
    ThemeGroup,
    utc_now,
)

FORMAT_COACHING: dict[AudioFormatName, str] = {
    "deep_dive": (
        "FORMAT STYLE (Deep Dive): Take your time unpacking the core ideas, hidden mechanisms, "
        "and real customer psychology behind each theme. Connect dots across sources and let "
        "surprising insights breathe instead of rushing."
    ),
    "critique": (
        "FORMAT STYLE (Critique): Act like sharp, constructive product reviewers tearing down the "
        "product, UX, metric, or leadership decisions in these sources. Call out what is genuinely "
        "clever, where the blind spots or second-order risks hide, and what a world-class PM would push back on."
    ),
    "debate": (
        "FORMAT STYLE (Debate): Lean into the genuine tensions and trade-offs across these ideas. "
        "Steelman both sides before synthesizing when each perspective wins in the real world."
    ),
    "brief": (
        "FORMAT STYLE (Brief): Keep the energy punchy, crisp, and high-signal — surface the core "
        "insight, the surprise, and one memorable takeaway for each item without fluff."
    ),
}


def _slug_episode_id(dt: datetime, suffix: str | None = None) -> str:
    base = f"ep-{dt.strftime('%Y%m%d-%H%M%S')}"
    return f"{base}-{suffix}" if suffix else base


def _clean_text_preview(text: str, max_len: int = 160) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 1].rstrip() + "…"


def _author_label(bm: BookmarkItem) -> str:
    if bm.author_name and bm.author_handle:
        return f"{bm.author_name} (@{bm.author_handle})"
    if bm.author_handle:
        return f"@{bm.author_handle}"
    return "Unknown Author"


def _append_bookmark_markdown(
    md_lines: list[str],
    bm: BookmarkItem,
    heading_prefix: str,
    attach_youtube_urls: bool,
    youtube_urls: list[str],
    seen_yt: set[str],
) -> None:
    author_label = _author_label(bm)
    date_str = bm.created_at.strftime("%Y-%m-%d") if bm.created_at else "Date unknown"

    md_lines.append(f"{heading_prefix} {author_label}")
    md_lines.append(f"- **Source URL**: {bm.url}")
    md_lines.append(f"- **Posted**: {date_str}")
    if bm.metrics:
        metric_bits = [
            f"{k.replace('_count', '')}: {v}"
            for k, v in bm.metrics.items()
            if v > 0
        ]
        if metric_bits:
            md_lines.append(f"- **Engagement**: {', '.join(metric_bits)}")
    md_lines.append("")
    md_lines.append(bm.text.strip())
    md_lines.append("")

    if bm.quoted_text:
        q_author = f"@{bm.quoted_author}" if bm.quoted_author else "Quoted post"
        md_lines.append(f"> **Quoted ({q_author})**: {bm.quoted_text.strip()}")
        if bm.quoted_url:
            md_lines.append(f"> Source: {bm.quoted_url}")
        md_lines.append("")

    for link in bm.links:
        canonical = link.canonical_url
        if attach_youtube_urls and link.content_type == "youtube":
            if canonical not in seen_yt:
                seen_yt.add(canonical)
                youtube_urls.append(canonical)
            md_lines.append(f"#### Linked YouTube Video: {link.title or canonical}")
            md_lines.append(f"URL: {canonical}")
            md_lines.append("")
        elif link.extracted_text:
            heading = link.title or canonical
            md_lines.append(f"#### Linked Article: {heading}")
            md_lines.append(f"URL: {canonical}")
            md_lines.append("")
            md_lines.append(link.extracted_text)
            md_lines.append("")
        else:
            label = link.title or canonical
            md_lines.append(f"- **Referenced Link**: [{label}]({canonical})")
            if link.description:
                md_lines.append(f"  - {link.description}")
            md_lines.append("")


def _append_bookmark_show_notes(
    notes_html_parts: list[str],
    notes_text_parts: list[str],
    bm: BookmarkItem,
) -> None:
    author_label = _author_label(bm)
    preview = _clean_text_preview(bm.text)
    li_html = (
        f'<li><strong>{html.escape(author_label)}</strong>: '
        f'{html.escape(preview)} '
        f'(<a href="{html.escape(bm.url)}">Original post</a>'
    )
    for link in bm.links:
        link_label = link.title or "Linked source"
        li_html += f' · <a href="{html.escape(link.canonical_url)}">{html.escape(link_label)}</a>'
    li_html += ")</li>"
    notes_html_parts.append(li_html)

    notes_text_parts.append(f"- {author_label}: {preview} ({bm.url})")
    for link in bm.links:
        notes_text_parts.append(f"  Link: {link.canonical_url}")


def build_episode_instructions(
    planned_episode: PlannedEpisode,
    editorial: EditorialConfig,
) -> str:
    """Build tailored NotebookLM host instructions for a themed episode."""
    thinkers_by_name: dict[str, ThinkerProfile] = {
        t.name.lower(): t for t in editorial.thinkers
    }

    has_pm_theme = any(t.is_pm_relevant for t in planned_episode.themes)
    has_non_pm_theme = any(not t.is_pm_relevant for t in planned_episode.themes)

    parts: list[str] = [
        f"You are hosting a smart, energizing, genuinely fun podcast for a {editorial.persona}.",
        (
            "OPTIMIZE FOR INTERESTINGNESS, LEARNING, SURPRISE, AND FUN — NOT BREVITY. "
            "Do NOT rush or summarize superficially; give every strong idea the full depth and time it deserves. "
            "Never read tweets one by one — synthesize ideas theme by theme."
        ),
        FORMAT_COACHING.get(planned_episode.audio_format, FORMAT_COACHING["deep_dive"]),
    ]

    if has_pm_theme:
        parts.append(
            "FOR EACH PM-RELEVANT THEME, walk through these beats naturally in conversation:\n"
            "1. Core Insight: What is the real underlying signal across what these authors are saying?\n"
            "2. What's Surprising: What challenges conventional product wisdom or flips an assumption?\n"
            "3. Customer Behavior & Product/UX Decisions: What real human behavior is revealed here? "
            "Call out specific product or UX decisions companies made, why they worked or backfired, "
            "and what they reveal about user psychology, incentives, friction, or trust.\n"
            "4. How Products Are Changing: Concrete shifts in product patterns, metrics, distribution, or moats.\n"
            "5. Think Like World-Class Product Minds: For the featured thinkers listed under each theme, "
            "walk step-by-step through how their brain would internalize this — what catches their eye first, "
            "what naive conclusion they would push back on, what second-order question they would ask in a "
            "product review, and how they would translate it into action. Do NOT just name-drop buzzwords; "
            "actually demonstrate their reasoning process so the listener learns to think like them over time.\n"
            "6. Crisp Takeaway: Leave the listener with one sharp mental model or question to apply next week."
        )

    if has_non_pm_theme:
        parts.append(
            "FOR NON-PM THEMES (marked non-PM in the source): Explore them authentically on their own terms — "
            "focus on the core insight, what is surprising or counterintuitive, first-principles mental models, "
            "and why it is fascinating. Do NOT force an artificial PM angle."
        )

    # List the specific themes and featured thinkers for this episode
    theme_briefs: list[str] = []
    for idx, theme in enumerate(planned_episode.themes, start=1):
        label = f"Theme {idx}: {theme.name}"
        if theme.is_pm_relevant:
            pillars = ", ".join(theme.focus_pillars) if theme.focus_pillars else "product_sense"
            thinker_details: list[str] = []
            for name in theme.featured_thinkers:
                profile = thinkers_by_name.get(name.lower())
                if profile and profile.mental_models:
                    thinker_details.append(f"{profile.name} ({profile.mental_models})")
                else:
                    thinker_details.append(name)
            thinker_note = (
                f" | Thinkers to channel: {'; '.join(thinker_details)}"
                if thinker_details
                else ""
            )
            theme_briefs.append(f"- {label} [PM pillars: {pillars}]{thinker_note}")
        else:
            theme_briefs.append(f"- {label} [Non-PM topic — explore authentically]")

    if theme_briefs:
        parts.append("EPISODE ROADMAP:\n" + "\n".join(theme_briefs))

    if planned_episode.wildcard_bookmark_ids:
        parts.append(
            "CLOSING SEGMENT ('Quick Signals & Wildcards'): Wrap up the episode with a brisk, fun "
            "lightning round covering the standalone wildcard bookmarks at the end of the source — "
            "highlighting the single sharpest surprise or takeaway from each."
        )

    return "\n\n".join(parts)


def build_themed_digest(
    planned_episode: PlannedEpisode,
    bookmarks_by_id: dict[str, BookmarkItem],
    editorial: EditorialConfig,
    episode_id: str | None = None,
    now: datetime | None = None,
    attach_youtube_urls: bool = True,
    id_suffix: str | None = None,
) -> DigestDocument:
    """Compile a theme-structured DigestDocument and bespoke NotebookLM host prompt for one planned episode."""
    included_ids = [bid for bid in planned_episode.all_bookmark_ids if bid in bookmarks_by_id]
    if not included_ids:
        raise ValueError("Cannot build a themed digest with no matching bookmarks.")

    created_at = now or utc_now()
    ep_id = episode_id or _slug_episode_id(created_at, suffix=id_suffix)
    date_label = created_at.strftime("%B %d, %Y")
    title = planned_episode.title.strip() or f"Product & Ideas Digest — {date_label}"

    thinkers_by_name: dict[str, ThinkerProfile] = {
        t.name.lower(): t for t in editorial.thinkers
    }

    md_lines: list[str] = [
        f"# {title}",
        "",
        f"Curated on {created_at.strftime('%Y-%m-%d %H:%M UTC')} · {len(included_ids)} bookmarks · "
        f"Format: {planned_episode.audio_format} ({planned_episode.audio_length})",
    ]
    if planned_episode.format_rationale:
        md_lines.append(f"Editorial direction: {planned_episode.format_rationale}")
    md_lines.extend(["", "---", ""])

    notes_html_parts: list[str] = [
        f"<p>Curated on {html.escape(date_label)} from <strong>{len(included_ids)}</strong> saved bookmarks "
        f"({html.escape(planned_episode.audio_format.replace('_', ' '))}).</p>",
    ]
    notes_text_parts: list[str] = [
        f"Curated on {date_label} from {len(included_ids)} saved bookmarks ({planned_episode.audio_format}).",
        "",
    ]

    youtube_urls: list[str] = []
    seen_yt: set[str] = set()
    active_themes: list[ThemeGroup] = []

    for idx, theme in enumerate(planned_episode.themes, start=1):
        theme_bookmarks = [bookmarks_by_id[bid] for bid in theme.bookmark_ids if bid in bookmarks_by_id]
        if not theme_bookmarks:
            continue
        active_themes.append(theme)

        md_lines.append(f"## Theme {idx}: {theme.name}")
        if theme.core_thesis:
            md_lines.append(f"**Core Thesis**: {theme.core_thesis}")
        if theme.is_pm_relevant:
            if theme.focus_pillars:
                md_lines.append(f"**PM Focus Pillars**: {', '.join(theme.focus_pillars)}")
            if theme.featured_thinkers:
                md_lines.append("**Thinkers to Walk Through (step-by-step mental models)**:")
                for name in theme.featured_thinkers:
                    profile = thinkers_by_name.get(name.lower())
                    if profile and profile.mental_models:
                        md_lines.append(f"- **{profile.name}**: {profile.mental_models}")
                    else:
                        md_lines.append(f"- **{name}**")
        else:
            md_lines.append("**Topic Type**: Non-PM topic (explore authentically on its own terms)")
        md_lines.append("")

        # Show notes section for this theme
        notes_html_parts.append(f"<h3>Theme {idx}: {html.escape(theme.name)}</h3>")
        if theme.core_thesis:
            notes_html_parts.append(f"<p>{html.escape(theme.core_thesis)}</p>")
        if theme.is_pm_relevant and theme.featured_thinkers:
            notes_html_parts.append(
                f"<p><em>Thinker lenses: {html.escape(', '.join(theme.featured_thinkers))}</em></p>"
            )
        notes_html_parts.append("<ul>")

        notes_text_parts.append(f"Theme {idx}: {theme.name}")
        if theme.core_thesis:
            notes_text_parts.append(f"  {theme.core_thesis}")
        if theme.is_pm_relevant and theme.featured_thinkers:
            notes_text_parts.append(f"  Thinker lenses: {', '.join(theme.featured_thinkers)}")

        for bm_idx, bm in enumerate(theme_bookmarks, start=1):
            _append_bookmark_markdown(
                md_lines,
                bm,
                heading_prefix=f"### Source {idx}.{bm_idx}:",
                attach_youtube_urls=attach_youtube_urls,
                youtube_urls=youtube_urls,
                seen_yt=seen_yt,
            )
            _append_bookmark_show_notes(notes_html_parts, notes_text_parts, bm)

        notes_html_parts.append("</ul>")
        notes_text_parts.append("")
        md_lines.extend(["---", ""])

    wildcard_bookmarks = [
        bookmarks_by_id[bid] for bid in planned_episode.wildcard_bookmark_ids if bid in bookmarks_by_id
    ]
    if wildcard_bookmarks:
        md_lines.append("## Closing Segment: Quick Signals & Wildcards")
        md_lines.append(
            "Wrap up the episode with a fun, brisk lightning round covering these standalone bookmarks:"
        )
        md_lines.append("")

        notes_html_parts.append("<h3>Quick Signals &amp; Wildcards</h3>")
        notes_html_parts.append("<ul>")
        notes_text_parts.append("Quick Signals & Wildcards:")

        for w_idx, bm in enumerate(wildcard_bookmarks, start=1):
            _append_bookmark_markdown(
                md_lines,
                bm,
                heading_prefix=f"### Wildcard {w_idx}:",
                attach_youtube_urls=attach_youtube_urls,
                youtube_urls=youtube_urls,
                seen_yt=seen_yt,
            )
            _append_bookmark_show_notes(notes_html_parts, notes_text_parts, bm)

        notes_html_parts.append("</ul>")
        md_lines.extend(["---", ""])

    instructions = build_episode_instructions(planned_episode, editorial)

    return DigestDocument(
        episode_id=ep_id,
        title=title,
        created_at=created_at,
        bookmark_ids=included_ids,
        markdown_content="\n".join(md_lines).strip() + "\n",
        show_notes_html="\n".join(notes_html_parts),
        show_notes_text="\n".join(notes_text_parts).strip(),
        youtube_urls=youtube_urls,
        audio_format=planned_episode.audio_format,
        audio_length=planned_episode.audio_length,
        instructions=instructions,
        themes=active_themes,
    )


def build_digest(
    bookmarks: list[BookmarkItem],
    episode_title: str | None = None,
    episode_id: str | None = None,
    now: datetime | None = None,
    attach_youtube_urls: bool = True,
) -> DigestDocument:
    """Compile a flat batch of bookmarks into a single DigestDocument (legacy / --no-plan mode)."""
    if not bookmarks:
        raise ValueError("Cannot build a digest from an empty bookmark list.")

    created_at = now or utc_now()
    ep_id = episode_id or _slug_episode_id(created_at)
    date_label = created_at.strftime("%B %d, %Y")
    title = episode_title or f"Commute Digest — {date_label} ({len(bookmarks)} Bookmarks)"

    md_lines: list[str] = [
        f"# {title}",
        "",
        f"Curated on {created_at.strftime('%Y-%m-%d %H:%M UTC')} from {len(bookmarks)} saved bookmarks.",
        "",
        "---",
        "",
    ]

    notes_html_parts: list[str] = [
        f"<p>Synthesized from <strong>{len(bookmarks)}</strong> saved bookmarks on {html.escape(date_label)}.</p>",
        "<h3>Sources Covered</h3>",
        "<ul>",
    ]
    notes_text_parts: list[str] = [
        f"Synthesized from {len(bookmarks)} saved bookmarks on {date_label}.",
        "",
        "Sources covered:",
    ]

    youtube_urls: list[str] = []
    seen_yt: set[str] = set()

    for idx, bm in enumerate(bookmarks, start=1):
        author_label = _author_label(bm)
        date_str = bm.created_at.strftime("%Y-%m-%d") if bm.created_at else "Date unknown"

        # Markdown source section for NotebookLM
        md_lines.append(f"## Bookmark {idx}: {author_label}")
        md_lines.append(f"- **Source URL**: {bm.url}")
        md_lines.append(f"- **Posted**: {date_str}")
        if bm.metrics:
            metric_bits = [
                f"{k.replace('_count', '')}: {v}"
                for k, v in bm.metrics.items()
                if v > 0
            ]
            if metric_bits:
                md_lines.append(f"- **Engagement**: {', '.join(metric_bits)}")
        md_lines.append("")
        md_lines.append(bm.text.strip())
        md_lines.append("")

        if bm.quoted_text:
            q_author = f"@{bm.quoted_author}" if bm.quoted_author else "Quoted post"
            md_lines.append(f"> **Quoted ({q_author})**: {bm.quoted_text.strip()}")
            if bm.quoted_url:
                md_lines.append(f"> Source: {bm.quoted_url}")
            md_lines.append("")

        for link in bm.links:
            canonical = link.canonical_url
            if attach_youtube_urls and link.content_type == "youtube":
                if canonical not in seen_yt:
                    seen_yt.add(canonical)
                    youtube_urls.append(canonical)
                md_lines.append(f"### Linked YouTube Video: {link.title or canonical}")
                md_lines.append(f"URL: {canonical}")
                md_lines.append("")
            elif link.extracted_text:
                heading = link.title or canonical
                md_lines.append(f"### Linked Article: {heading}")
                md_lines.append(f"URL: {canonical}")
                md_lines.append("")
                md_lines.append(link.extracted_text)
                md_lines.append("")
            else:
                label = link.title or canonical
                md_lines.append(f"- **Referenced Link**: [{label}]({canonical})")
                if link.description:
                    md_lines.append(f"  - {link.description}")
                md_lines.append("")

        md_lines.append("---")
        md_lines.append("")

        _append_bookmark_show_notes(notes_html_parts, notes_text_parts, bm)

    notes_html_parts.append("</ul>")

    return DigestDocument(
        episode_id=ep_id,
        title=title,
        created_at=created_at,
        bookmark_ids=[bm.id for bm in bookmarks],
        markdown_content="\n".join(md_lines).strip() + "\n",
        show_notes_html="\n".join(notes_html_parts),
        show_notes_text="\n".join(notes_text_parts),
        youtube_urls=youtube_urls,
    )
