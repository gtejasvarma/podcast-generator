"""Tests for SQLite StateStore persistence."""

from datetime import timedelta

from podcast_generator.models import (
    BookmarkItem,
    BookmarkStatus,
    Episode,
    ExtractedLink,
    OAuthToken,
    utc_now,
)
from podcast_generator.storage.state import StateStore


def test_upsert_and_deduplicate_bookmarks(tmp_path):
    store = StateStore(tmp_path / "state.db")

    bm1 = BookmarkItem(
        id="101",
        author_handle="alice",
        text="First bookmark",
        url="https://x.com/alice/status/101",
        links=[ExtractedLink(url="https://example.com/a", expanded_url="https://example.com/a")],
    )
    bm2 = BookmarkItem(
        id="102",
        author_handle="bob",
        text="Second bookmark",
        url="https://x.com/bob/status/102",
    )

    inserted, skipped = store.upsert_bookmarks([bm1, bm2])
    assert (inserted, skipped) == (2, 0)

    # Second upsert should skip duplicates without resetting status
    store.mark_bookmarks_included(["101"], "ep-1")
    inserted2, skipped2 = store.upsert_bookmarks([bm1, bm2])
    assert (inserted2, skipped2) == (0, 2)

    pending = store.get_pending_bookmarks()
    assert [b.id for b in pending] == ["102"]

    counts = store.get_bookmark_counts()
    assert counts[BookmarkStatus.INCLUDED.value] == 1
    assert counts[BookmarkStatus.PENDING.value] == 1


def test_oauth_token_persistence_and_expiry(tmp_path):
    store = StateStore(tmp_path / "state.db")
    token = OAuthToken(
        provider="twitter",
        access_token="access-1",
        refresh_token="refresh-1",
        expires_at=utc_now() + timedelta(hours=2),
        user_id="42",
        username="demo_user",
    )
    store.save_token(token)

    loaded = store.get_token("twitter")
    assert loaded is not None
    assert loaded.access_token == "access-1"
    assert loaded.refresh_token == "refresh-1"
    assert loaded.user_id == "42"
    assert not loaded.is_expired()

    # Updating without refresh_token preserves the prior refresh_token
    store.save_token(
        OAuthToken(
            provider="twitter",
            access_token="access-2",
            refresh_token=None,
            expires_at=utc_now() - timedelta(minutes=5),
        )
    )
    updated = store.get_token("twitter")
    assert updated is not None
    assert updated.access_token == "access-2"
    assert updated.refresh_token == "refresh-1"
    assert updated.user_id == "42"
    assert updated.is_expired()


def test_episode_save_and_list_order(tmp_path):
    store = StateStore(tmp_path / "state.db")
    t1 = utc_now() - timedelta(days=1)
    t2 = utc_now()

    ep1 = Episode(
        id="ep-old",
        title="Old Episode",
        description="Old",
        show_notes_html="<p>Old</p>",
        published_at=t1,
        audio_filename="ep-old.m4a",
        audio_local_path="/tmp/ep-old.m4a",
        file_size_bytes=1000,
        duration_seconds=300,
        bookmark_ids=["1"],
    )
    ep2 = Episode(
        id="ep-new",
        title="New Episode",
        description="New",
        show_notes_html="<p>New</p>",
        published_at=t2,
        audio_filename="ep-new.m4a",
        audio_local_path="/tmp/ep-new.m4a",
        file_size_bytes=2000,
        duration_seconds=600,
        bookmark_ids=["2", "3"],
    )
    store.save_episode(ep1)
    store.save_episode(ep2)

    episodes = store.list_episodes()
    assert [e.id for e in episodes] == ["ep-new", "ep-old"]
    assert episodes[0].bookmark_ids == ["2", "3"]
