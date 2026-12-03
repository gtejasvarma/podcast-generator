"""Tests for X API v2 OAuth PKCE and Bookmarks connector."""

from datetime import timedelta

import httpx
import pytest
import respx

from podcast_generator.config import TwitterConfig
from podcast_generator.models import OAuthToken, utc_now
from podcast_generator.sources.twitter import TwitterBookmarkSource
from podcast_generator.sources.twitter_oauth import TwitterOAuthClient, generate_pkce_pair
from podcast_generator.storage.state import StateStore


def test_pkce_and_auth_url(tmp_path):
    store = StateStore(tmp_path / "state.db")
    cfg = TwitterConfig(client_id="cid-123", redirect_uri="http://127.0.0.1:8765/callback")
    oauth = TwitterOAuthClient(cfg, store)

    verifier, challenge = generate_pkce_pair()
    assert len(verifier) >= 43
    assert "=" not in challenge

    url = oauth.build_authorization_url(state="state-xyz", code_challenge=challenge)
    assert "client_id=cid-123" in url
    assert "bookmark.read" in url
    assert "offline.access" in url
    assert f"code_challenge={challenge}" in url


@pytest.mark.asyncio
@respx.mock
async def test_twitter_bookmarks_fetch_stops_at_known_id(tmp_path):
    store = StateStore(tmp_path / "state.db")
    cfg = TwitterConfig(client_id="cid-123")
    oauth = TwitterOAuthClient(cfg, store)
    store.save_token(
        OAuthToken(
            provider="twitter",
            access_token="valid-token",
            refresh_token="ref-token",
            expires_at=utc_now() + timedelta(hours=1),
            user_id="999",
            username="reader",
        )
    )

    page1 = {
        "data": [
            {
                "id": "300",
                "author_id": "u1",
                "created_at": "2026-12-02T10:00:00Z",
                "text": "Short preview...",
                "note_tweet": {
                    "text": "Full long-form tweet text with deep analysis.",
                    "entities": {
                        "urls": [
                            {
                                "url": "https://t.co/abc",
                                "expanded_url": "https://example.com/deep-dive",
                                "title": "Deep Dive Article",
                            }
                        ]
                    },
                },
                "referenced_tweets": [{"type": "quoted", "id": "299"}],
                "public_metrics": {"like_count": 500, "bookmark_count": 120},
            },
            {
                "id": "200",
                "author_id": "u2",
                "created_at": "2026-12-01T10:00:00Z",
                "text": "Already seen bookmark",
            },
        ],
        "includes": {
            "users": [
                {"id": "u1", "username": "alice", "name": "Alice"},
                {"id": "u2", "username": "bob", "name": "Bob"},
                {"id": "u3", "username": "carol", "name": "Carol"},
            ],
            "tweets": [
                {
                    "id": "299",
                    "author_id": "u3",
                    "text": "Original quoted insight",
                }
            ],
        },
        "meta": {"next_token": "should-not-be-fetched"},
    }

    route = respx.get("https://api.x.com/2/users/999/bookmarks").mock(
        return_value=httpx.Response(200, json=page1)
    )

    async with httpx.AsyncClient() as http:
        source = TwitterBookmarkSource(cfg, oauth, http_client=http)
        items = await source.fetch_bookmarks(known_ids={"200"}, max_items=50)

    # Stopped at known ID 200 without requesting next_token page
    assert route.call_count == 1
    assert len(items) == 1
    bm = items[0]
    assert bm.id == "300"
    assert bm.author_handle == "alice"
    assert bm.text == "Full long-form tweet text with deep analysis."
    assert bm.quoted_author == "carol"
    assert bm.quoted_text == "Original quoted insight"
    assert len(bm.links) == 1
    assert bm.links[0].canonical_url == "https://example.com/deep-dive"
    assert bm.metrics["like_count"] == 500
