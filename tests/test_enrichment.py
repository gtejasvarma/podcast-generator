"""Tests for content enrichment (URL extraction) and Markdown/HTML digest building."""

import httpx
import pytest
import respx

from podcast_generator.config import EnrichmentConfig
from podcast_generator.enrichment.digest import build_digest
from podcast_generator.enrichment.extractor import ContentEnricher, classify_url
from podcast_generator.models import BookmarkItem, ExtractedLink


def test_classify_url():
    assert classify_url("https://www.youtube.com/watch?v=abc123") == "youtube"
    assert classify_url("https://youtu.be/abc123") == "youtube"
    assert classify_url("https://www.youtube.com/shorts/abc123") == "youtube"
    assert classify_url("https://www.youtube.com/live/abc123") == "youtube"
    assert classify_url("https://www.youtube.com/@intro-to-robotics") == "other"
    assert classify_url("https://www.youtube.com/playlist?list=PL12345") == "other"
    assert classify_url("https://arxiv.org/pdf/2501.00001.pdf") == "pdf"
    assert classify_url("https://x.com/user/status/123") == "x_post"
    assert classify_url("https://martinfowler.com/articles/patterns.html") == "article"


@pytest.mark.asyncio
@respx.mock
async def test_enricher_extracts_article_and_handles_failures():
    sample_html = """
    <html>
      <head><title>Why Fast Loops Win</title></head>
      <body>
        <article>
          <h1>Why Fast Loops Win</h1>
          <p>Tight verification loops let engineering teams discover flaws in minutes instead of weeks.</p>
          <p>Automated feedback compounds across every iteration of a software project.</p>
        </article>
      </body>
    </html>
    """
    respx.get("https://example.com/good").mock(
        return_value=httpx.Response(
            200,
            text=sample_html,
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )
    respx.get("https://example.com/paywall").mock(return_value=httpx.Response(403))

    bm = BookmarkItem(
        id="1",
        author_handle="dev",
        author_name="Dev",
        text="Two links and a YouTube talk worth digesting.",
        url="https://x.com/dev/status/1",
        links=[
            ExtractedLink(url="https://example.com/good"),
            ExtractedLink(url="https://example.com/paywall"),
            ExtractedLink(url="https://youtu.be/demo123"),
        ],
    )

    async with httpx.AsyncClient(follow_redirects=True) as http:
        enricher = ContentEnricher(EnrichmentConfig(), http_client=http)
        await enricher.enrich_bookmarks([bm])

    good, bad, yt = bm.links
    assert good.extracted_text is not None
    assert "Tight verification loops" in good.extracted_text
    assert good.title == "Why Fast Loops Win"
    assert bad.fetch_error == "HTTP 403"
    assert yt.content_type == "youtube"

    digest = build_digest([bm], episode_title="Morning Test Digest")
    assert "# Morning Test Digest" in digest.markdown_content
    assert "### Linked Article: Why Fast Loops Win" in digest.markdown_content
    assert digest.youtube_urls == ["https://youtu.be/demo123"]
    assert "Original post" in digest.show_notes_html
