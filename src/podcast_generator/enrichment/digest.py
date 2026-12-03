"""Compiles enriched bookmarks into a NotebookLM Markdown digest and podcast show notes."""

from __future__ import annotations

import html
import re
from datetime import datetime

from podcast_generator.models import BookmarkItem, DigestDocument, utc_now


def _slug_episode_id(dt: datetime) -> str:
    return f"ep-{dt.strftime('%Y%m%d-%H%M%S')}"


def _clean_text_preview(text: str, max_len: int = 160) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 1].rstrip() + "…"


def build_digest(
    bookmarks: list[BookmarkItem],
    episode_title: str | None = None,
    episode_id: str | None = None,
    now: datetime | None = None,
    attach_youtube_urls: bool = True,
) -> DigestDocument:
    """Compile a batch of bookmarks into a cohesive DigestDocument."""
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
        author_label = (
            f"{bm.author_name} (@{bm.author_handle})"
            if bm.author_name and bm.author_handle
            else (f"@{bm.author_handle}" if bm.author_handle else "Unknown Author")
        )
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

        # Show notes entry (HTML + plain text)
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
