"""Tests for private RSS XML generation, Local/S3 publishers, and HTTP Range server."""

import threading
from xml.etree import ElementTree as ET

import httpx

from podcast_generator.config import AppConfig, PodcastFeedConfig, PublisherConfig
from podcast_generator.delivery.publisher import LocalStaticPublisher, S3Publisher
from podcast_generator.delivery.rss import (
    ATOM_NS,
    ITUNES_NS,
    PODCAST_NS,
    generate_rss_xml,
)
from podcast_generator.delivery.server import serve_podcast_directory
from podcast_generator.models import Episode


def _make_episode(tmp_path) -> Episode:
    audio_file = tmp_path / "ep-1.m4a"
    audio_file.write_bytes(b"\x00\x00\x00\x18ftypM4A " + b"A" * 200)
    return Episode(
        id="ep-1",
        title="Commute Digest #1",
        description="Plain text summary of 3 bookmarks.",
        show_notes_html="<p>HTML show notes with <a href='https://x.com'>link</a></p>",
        audio_filename="ep-1.m4a",
        audio_local_path=str(audio_file),
        mime_type="audio/mp4",
        file_size_bytes=audio_file.stat().st_size,
        duration_seconds=754,
        bookmark_ids=["101", "102", "103"],
    )


def test_generate_private_rss_xml(tmp_path):
    feed_cfg = PodcastFeedConfig(
        title="My Private Commute",
        description="Daily X bookmarks",
        author="Podcast Host",
        email="podcast@example.com",
        base_url="https://podcasts.example.com",
        feed_token="secret-xyz-123",
    )
    ep = _make_episode(tmp_path)
    ep.audio_url = "https://podcasts.example.com/feeds/secret-xyz-123/episodes/ep-1.m4a"
    feed_url = "https://podcasts.example.com/feeds/secret-xyz-123/feed.xml"

    xml_str = generate_rss_xml(feed_cfg, [ep], feed_url)
    root = ET.fromstring(xml_str)
    channel = root.find("channel")
    assert channel is not None
    assert channel.findtext("title") == "My Private Commute"
    assert channel.findtext(f"{{{ITUNES_NS}}}block") == "yes"
    assert channel.findtext(f"{{{PODCAST_NS}}}locked") == "yes"

    atom_link = channel.find(f"{{{ATOM_NS}}}link")
    assert atom_link is not None
    assert atom_link.attrib["href"] == feed_url

    items = channel.findall("item")
    assert len(items) == 1
    enclosure = items[0].find("enclosure")
    assert enclosure is not None
    assert enclosure.attrib["url"] == ep.audio_url
    assert enclosure.attrib["type"] == "audio/mp4"
    assert items[0].findtext(f"{{{ITUNES_NS}}}duration") == "12:34"


def test_local_publisher_and_http_range_server(tmp_path):
    cfg = AppConfig(
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
        podcast=PodcastFeedConfig(
            base_url="http://127.0.0.1:0",
            feed_token="tok-abc",
        ),
    )
    ep = _make_episode(tmp_path)
    publisher = LocalStaticPublisher(cfg)
    publisher.publish([ep])

    assert publisher.feed_xml_path.exists()
    assert publisher.index_html_path.exists()
    assert (publisher.episodes_dir / "ep-1.m4a").exists()

    server = serve_podcast_directory(cfg.output_dir, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # Directory listing must be forbidden to protect private feed tokens
        dir_resp = httpx.get(f"http://127.0.0.1:{port}/feeds/")
        assert dir_resp.status_code == 403

        # Feed XML should be served with RSS MIME type
        feed_resp = httpx.get(f"http://127.0.0.1:{port}/feeds/tok-abc/feed.xml")
        assert feed_resp.status_code == 200
        assert "application/rss+xml" in feed_resp.headers["content-type"]

        # Byte-range request on audio enclosure (required by Apple Podcasts seeking)
        range_resp = httpx.get(
            f"http://127.0.0.1:{port}/feeds/tok-abc/episodes/ep-1.m4a",
            headers={"Range": "bytes=0-15"},
        )
        assert range_resp.status_code == 206
        assert len(range_resp.content) == 16
        assert range_resp.headers["content-range"].startswith("bytes 0-15/")
    finally:
        server.shutdown()
        server.server_close()


def test_s3_publisher_uploads_audio_and_feed(tmp_path):
    uploaded: list[tuple[str, str, dict]] = []

    class _FakeS3:
        def upload_file(self, filename, bucket, key, ExtraArgs=None):
            uploaded.append((bucket, key, ExtraArgs or {}))

    cfg = AppConfig(
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
        podcast=PodcastFeedConfig(
            base_url="https://pub-demo.r2.dev",
            feed_token="tok-r2",
        ),
        publisher=PublisherConfig(backend="s3", s3_bucket="my-podcasts", s3_prefix="private"),
    )
    ep = _make_episode(tmp_path)
    pub = S3Publisher(cfg, s3_client=_FakeS3())
    feed_url = pub.publish([ep])

    assert feed_url == "https://pub-demo.r2.dev/feeds/tok-r2/feed.xml"
    keys = [item[1] for item in uploaded]
    assert keys == [
        "private/feeds/tok-r2/episodes/ep-1.m4a",
        "private/feeds/tok-r2/feed.xml",
        "private/feeds/tok-r2/index.html",
    ]
