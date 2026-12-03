"""Bookmark source connectors (Twitter/X API v2, local JSON, and future sources)."""

from podcast_generator.sources.base import BookmarkSource
from podcast_generator.sources.json_file import JsonFileBookmarkSource
from podcast_generator.sources.twitter import TwitterBookmarkSource
from podcast_generator.sources.twitter_oauth import TwitterOAuthClient

__all__ = [
    "BookmarkSource",
    "JsonFileBookmarkSource",
    "TwitterBookmarkSource",
    "TwitterOAuthClient",
]
