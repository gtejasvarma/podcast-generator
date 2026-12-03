"""Private RSS 2.0 + Apple Podcasts XML feed generator and web index renderer."""

from __future__ import annotations

import html
from datetime import timezone
from email.utils import format_datetime
from xml.etree import ElementTree as ET

from podcast_generator.config import PodcastFeedConfig
from podcast_generator.delivery.audio import format_itunes_duration
from podcast_generator.models import Episode, utc_now

ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"
ATOM_NS = "http://www.w3.org/2005/Atom"
CONTENT_NS = "http://purl.org/rss/1.0/modules/content/"
PODCAST_NS = "https://podcastindex.org/namespace/1.0"
GOOGLEPLAY_NS = "http://www.google.com/schemas/play-podcasts/1.0"


def _rfc2822(dt) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return format_datetime(dt.astimezone(timezone.utc), usegmt=True)


def generate_rss_xml(
    feed_config: PodcastFeedConfig,
    episodes: list[Episode],
    feed_url: str,
) -> str:
    """Build a private, Apple Podcasts / Pocket Casts / Overcast compatible RSS 2.0 XML string."""
    ET.register_namespace("itunes", ITUNES_NS)
    ET.register_namespace("atom", ATOM_NS)
    ET.register_namespace("content", CONTENT_NS)
    ET.register_namespace("podcast", PODCAST_NS)
    ET.register_namespace("googleplay", GOOGLEPLAY_NS)

    rss = ET.Element("rss", attrib={"version": "2.0"})
    channel = ET.SubElement(rss, "channel")

    ET.SubElement(channel, "title").text = feed_config.title
    ET.SubElement(channel, "link").text = feed_url.rsplit("/", 1)[0] + "/index.html"
    ET.SubElement(channel, "description").text = feed_config.description
    ET.SubElement(channel, "language").text = feed_config.language
    ET.SubElement(channel, "lastBuildDate").text = _rfc2822(utc_now())
    ET.SubElement(channel, "generator").text = "podcast-generator"

    # Self link (required by RSS validators and podcast apps)
    ET.SubElement(
        channel,
        f"{{{ATOM_NS}}}link",
        attrib={"href": feed_url, "rel": "self", "type": "application/rss+xml"},
    )

    # Privacy directives so directories do not index or scrape this private commute feed
    ET.SubElement(channel, f"{{{ITUNES_NS}}}block").text = "yes"
    ET.SubElement(channel, f"{{{GOOGLEPLAY_NS}}}block").text = "yes"
    ET.SubElement(channel, f"{{{PODCAST_NS}}}locked").text = "yes"

    # Apple Podcasts channel metadata
    ET.SubElement(channel, f"{{{ITUNES_NS}}}author").text = feed_config.author
    ET.SubElement(channel, f"{{{ITUNES_NS}}}summary").text = feed_config.description
    ET.SubElement(channel, f"{{{ITUNES_NS}}}explicit").text = (
        "true" if feed_config.explicit else "false"
    )
    ET.SubElement(channel, f"{{{ITUNES_NS}}}type").text = "episodic"

    owner = ET.SubElement(channel, f"{{{ITUNES_NS}}}owner")
    ET.SubElement(owner, f"{{{ITUNES_NS}}}name").text = feed_config.author
    ET.SubElement(owner, f"{{{ITUNES_NS}}}email").text = feed_config.email

    ET.SubElement(
        channel,
        f"{{{ITUNES_NS}}}category",
        attrib={"text": feed_config.category},
    )

    if feed_config.image_url:
        ET.SubElement(
            channel,
            f"{{{ITUNES_NS}}}image",
            attrib={"href": feed_config.image_url},
        )
        image_el = ET.SubElement(channel, "image")
        ET.SubElement(image_el, "url").text = feed_config.image_url
        ET.SubElement(image_el, "title").text = feed_config.title
        ET.SubElement(image_el, "link").text = feed_url

    # Episodes (newest first)
    sorted_eps = sorted(episodes, key=lambda ep: ep.published_at, reverse=True)
    for idx, ep in enumerate(sorted_eps):
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = ep.title
        ET.SubElement(item, "description").text = ep.description
        ET.SubElement(item, f"{{{CONTENT_NS}}}encoded").text = ep.show_notes_html

        guid = ET.SubElement(item, "guid", attrib={"isPermaLink": "false"})
        guid.text = ep.id

        ET.SubElement(item, "pubDate").text = _rfc2822(ep.published_at)

        enclosure_url = ep.audio_url or f"{feed_url.rsplit('/', 1)[0]}/episodes/{ep.audio_filename}"
        ET.SubElement(
            item,
            "enclosure",
            attrib={
                "url": enclosure_url,
                "length": str(max(0, ep.file_size_bytes)),
                "type": ep.mime_type,
            },
        )

        ET.SubElement(item, f"{{{ITUNES_NS}}}title").text = ep.title
        ET.SubElement(item, f"{{{ITUNES_NS}}}summary").text = ep.description
        ET.SubElement(item, f"{{{ITUNES_NS}}}explicit").text = (
            "true" if feed_config.explicit else "false"
        )
        ET.SubElement(item, f"{{{ITUNES_NS}}}episodeType").text = "full"
        ET.SubElement(item, f"{{{ITUNES_NS}}}episode").text = str(len(sorted_eps) - idx)
        if ep.duration_seconds > 0:
            ET.SubElement(item, f"{{{ITUNES_NS}}}duration").text = format_itunes_duration(
                ep.duration_seconds
            )

    ET.indent(rss, space="  ")
    xml_bytes = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    return xml_bytes.decode("utf-8") + "\n"


def render_web_index_html(
    feed_config: PodcastFeedConfig,
    episodes: list[Episode],
    feed_url: str,
) -> str:
    """Render a clean private companion HTML page with subscribe URL and audio players."""
    sorted_eps = sorted(episodes, key=lambda ep: ep.published_at, reverse=True)
    cards: list[str] = []
    for ep in sorted_eps:
        audio_src = ep.audio_url or f"episodes/{ep.audio_filename}"
        date_label = ep.published_at.strftime("%b %d, %Y")
        dur_label = format_itunes_duration(ep.duration_seconds) if ep.duration_seconds else "—"
        cards.append(
            f"""
            <article class="card">
              <div class="meta">{html.escape(date_label)} · {html.escape(dur_label)} · {len(ep.bookmark_ids)} bookmarks</div>
              <h2>{html.escape(ep.title)}</h2>
              <audio controls preload="metadata" src="{html.escape(audio_src)}"></audio>
              <div class="notes">{ep.show_notes_html}</div>
            </article>
            """
        )

    episodes_html = "\n".join(cards) if cards else '<p class="empty">No episodes published yet.</p>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <title>{html.escape(feed_config.title)}</title>
  <style>
    :root {{ color-scheme: light dark; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
    body {{ max-width: 760px; margin: 2rem auto; padding: 0 1.25rem; line-height: 1.55; }}
    header {{ margin-bottom: 2rem; border-bottom: 1px solid rgba(128,128,128,0.25); padding-bottom: 1.25rem; }}
    .feed-box {{ background: rgba(128,128,128,0.12); padding: 0.75rem 1rem; border-radius: 8px; word-break: break-all; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.9rem; }}
    .card {{ border: 1px solid rgba(128,128,128,0.25); border-radius: 12px; padding: 1.25rem; margin-bottom: 1.25rem; }}
    .meta {{ font-size: 0.85rem; opacity: 0.75; margin-bottom: 0.25rem; }}
    h1 {{ margin: 0 0 0.5rem; font-size: 1.65rem; }}
    h2 {{ margin: 0.25rem 0 0.75rem; font-size: 1.2rem; }}
    audio {{ width: 100%; margin: 0.5rem 0 0.75rem; }}
    .notes ul {{ padding-left: 1.25rem; }}
    .notes li {{ margin-bottom: 0.45rem; }}
  </style>
</head>
<body>
  <header>
    <h1>{html.escape(feed_config.title)}</h1>
    <p>{html.escape(feed_config.description)}</p>
    <p><strong>Private RSS Feed URL</strong> (paste into Apple Podcasts, Pocket Casts, or Overcast):</p>
    <div class="feed-box">{html.escape(feed_url)}</div>
  </header>
  <main>
    {episodes_html}
  </main>
</body>
</html>
"""
