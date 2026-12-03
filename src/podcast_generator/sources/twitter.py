"""Official X (Twitter) API v2 Bookmarks source connector."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from podcast_generator.config import TwitterConfig
from podcast_generator.models import BookmarkItem, ExtractedLink
from podcast_generator.sources.twitter_oauth import TwitterOAuthClient, TwitterOAuthError

X_API_BASE = "https://api.x.com/2"


class TwitterBookmarkSource:
    """Fetches saved bookmarks from X API v2 with credit-saving incremental pagination."""

    source_type = "twitter"

    def __init__(
        self,
        config: TwitterConfig,
        oauth: TwitterOAuthClient,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.config = config
        self.oauth = oauth
        self._http_client = http_client

    async def fetch_bookmarks(
        self,
        known_ids: set[str] | None = None,
        max_items: int | None = None,
    ) -> list[BookmarkItem]:
        """Fetch newly bookmarked tweets from X API v2.

        X returns bookmarks newest-first. Stopping as soon as we encounter a
        previously ingested bookmark ID avoids burning pay-per-use read credits
        re-fetching historical bookmarks.
        """
        known = known_ids or set()
        limit = max_items or self.config.max_bookmarks_per_sync
        token = await self.oauth.get_valid_token()

        owns_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(timeout=20.0)
        try:
            user_id = token.user_id
            if not user_id:
                user_id = await self._resolve_user_id(client, token.access_token)
                token.user_id = user_id
                self.oauth.store.save_token(token)

            endpoint = (
                f"{X_API_BASE}/users/{user_id}/bookmarks/folders/{self.config.folder_id}"
                if self.config.folder_id
                else f"{X_API_BASE}/users/{user_id}/bookmarks"
            )

            collected: list[BookmarkItem] = []
            pagination_token: str | None = None

            while len(collected) < limit:
                page_size = min(100, limit - len(collected))
                params: dict[str, Any] = {
                    "max_results": max(5, page_size),
                    "tweet.fields": (
                        "created_at,entities,public_metrics,note_tweet,referenced_tweets,author_id"
                    ),
                    "expansions": "author_id,referenced_tweets.id,referenced_tweets.id.author_id",
                    "user.fields": "name,username",
                }
                if pagination_token:
                    params["pagination_token"] = pagination_token

                resp = await client.get(
                    endpoint,
                    params=params,
                    headers={"Authorization": f"Bearer {token.access_token}"},
                )
                if resp.status_code == 401 and token.refresh_token:
                    token = await self.oauth.refresh_token(token)
                    resp = await client.get(
                        endpoint,
                        params=params,
                        headers={"Authorization": f"Bearer {token.access_token}"},
                    )
                if resp.status_code >= 400:
                    raise TwitterOAuthError(
                        f"X Bookmarks API error ({resp.status_code}): {resp.text}"
                    )

                payload = resp.json()
                tweets = payload.get("data") or []
                if not tweets:
                    break

                includes = payload.get("includes") or {}
                users_by_id = {u["id"]: u for u in includes.get("users") or []}
                ref_tweets_by_id = {t["id"]: t for t in includes.get("tweets") or []}

                hit_known = False
                for tweet in tweets:
                    tweet_id = str(tweet["id"])
                    if tweet_id in known:
                        hit_known = True
                        break
                    collected.append(
                        self._parse_tweet(tweet, users_by_id, ref_tweets_by_id)
                    )
                    if len(collected) >= limit:
                        break

                if hit_known:
                    break

                pagination_token = (payload.get("meta") or {}).get("next_token")
                if not pagination_token:
                    break

            return collected
        finally:
            if owns_client:
                await client.aclose()

    async def _resolve_user_id(self, client: httpx.AsyncClient, access_token: str) -> str:
        resp = await client.get(
            f"{X_API_BASE}/users/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if resp.status_code >= 400:
            raise TwitterOAuthError(
                f"Failed to resolve X user ID ({resp.status_code}): {resp.text}"
            )
        user_id = (resp.json().get("data") or {}).get("id")
        if not user_id:
            raise TwitterOAuthError("X /users/me response did not include a user ID.")
        return str(user_id)

    @staticmethod
    def _parse_tweet(
        tweet: dict[str, Any],
        users_by_id: dict[str, dict[str, Any]],
        ref_tweets_by_id: dict[str, dict[str, Any]],
    ) -> BookmarkItem:
        tweet_id = str(tweet["id"])
        author = users_by_id.get(str(tweet.get("author_id", "")), {})
        author_handle = author.get("username")
        author_name = author.get("name")

        # Prefer full long-form note_tweet text when available
        note_tweet = tweet.get("note_tweet") or {}
        text = note_tweet.get("text") or tweet.get("text", "")

        created_at: datetime | None = None
        if raw_ts := tweet.get("created_at"):
            created_at = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))

        tweet_url = (
            f"https://x.com/{author_handle}/status/{tweet_id}"
            if author_handle
            else f"https://x.com/i/web/status/{tweet_id}"
        )

        # Extract URLs from tweet entities and note_tweet entities
        entities = tweet.get("entities") or {}
        note_entities = note_tweet.get("entities") or {}
        raw_urls = list(entities.get("urls") or []) + list(note_entities.get("urls") or [])

        links: list[ExtractedLink] = []
        seen_urls: set[str] = set()
        for url_obj in raw_urls:
            expanded = url_obj.get("unwound_url") or url_obj.get("expanded_url") or url_obj.get("url")
            if not expanded or expanded in seen_urls:
                continue
            # Skip self-links to photo/video attachments on x.com/twitter.com
            if f"/status/{tweet_id}/" in expanded:
                continue
            seen_urls.add(expanded)
            links.append(
                ExtractedLink(
                    url=url_obj.get("url") or expanded,
                    expanded_url=expanded,
                    title=url_obj.get("title"),
                    description=url_obj.get("description"),
                )
            )

        # Resolve quoted tweet context when present
        quoted_text: str | None = None
        quoted_author: str | None = None
        quoted_url: str | None = None
        for ref in tweet.get("referenced_tweets") or []:
            if ref.get("type") == "quoted":
                qt = ref_tweets_by_id.get(str(ref.get("id", "")))
                if qt:
                    qt_note = qt.get("note_tweet") or {}
                    quoted_text = qt_note.get("text") or qt.get("text")
                    qt_user = users_by_id.get(str(qt.get("author_id", "")), {})
                    quoted_author = qt_user.get("username")
                    if quoted_author:
                        quoted_url = f"https://x.com/{quoted_author}/status/{qt['id']}"
                break

        metrics = {
            k: int(v)
            for k, v in (tweet.get("public_metrics") or {}).items()
            if isinstance(v, (int, float))
        }

        return BookmarkItem(
            id=tweet_id,
            source_type="twitter",
            author_handle=author_handle,
            author_name=author_name,
            text=text,
            url=tweet_url,
            created_at=created_at,
            quoted_text=quoted_text,
            quoted_author=quoted_author,
            quoted_url=quoted_url,
            links=links,
            metrics=metrics,
        )
