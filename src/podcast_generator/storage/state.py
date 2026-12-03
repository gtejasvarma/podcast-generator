"""SQLite state store tracking bookmarks, OAuth tokens, and published episodes."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable

from podcast_generator.models import (
    BookmarkItem,
    BookmarkStatus,
    Episode,
    ExtractedLink,
    OAuthToken,
    utc_now,
)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS bookmarks (
    id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL,
    author_handle TEXT,
    author_name TEXT,
    text TEXT NOT NULL,
    url TEXT NOT NULL,
    created_at TEXT,
    bookmarked_at TEXT NOT NULL,
    quoted_text TEXT,
    quoted_author TEXT,
    quoted_url TEXT,
    links_json TEXT NOT NULL DEFAULT '[]',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    raw_metadata_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    episode_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_bookmarks_status ON bookmarks(status);
CREATE INDEX IF NOT EXISTS idx_bookmarks_source_type ON bookmarks(source_type);

CREATE TABLE IF NOT EXISTS episodes (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    show_notes_html TEXT NOT NULL,
    published_at TEXT NOT NULL,
    audio_filename TEXT NOT NULL,
    audio_local_path TEXT NOT NULL,
    audio_url TEXT,
    mime_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    bookmark_ids_json TEXT NOT NULL DEFAULT '[]',
    notebook_id TEXT,
    artifact_id TEXT
);

CREATE TABLE IF NOT EXISTS oauth_tokens (
    provider TEXT PRIMARY KEY,
    access_token TEXT NOT NULL,
    refresh_token TEXT,
    token_type TEXT NOT NULL DEFAULT 'bearer',
    scope TEXT,
    expires_at TEXT,
    user_id TEXT,
    username TEXT
);
"""


def _dt_to_iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _iso_to_dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class StateStore:
    """Lightweight SQLite persistence for deduplication, tokens, and episodes."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    # ------------------------------------------------------------------
    # Bookmarks
    # ------------------------------------------------------------------

    def upsert_bookmarks(self, items: Iterable[BookmarkItem]) -> tuple[int, int]:
        """Insert unseen bookmarks without overwriting already-processed ones.

        Returns (inserted_count, skipped_existing_count).
        """
        inserted = 0
        existing = 0
        with self._connect() as conn:
            for item in items:
                row = conn.execute(
                    "SELECT id FROM bookmarks WHERE id = ?", (item.id,)
                ).fetchone()
                if row is not None:
                    existing += 1
                    continue
                conn.execute(
                    """
                    INSERT INTO bookmarks (
                        id, source_type, author_handle, author_name, text, url,
                        created_at, bookmarked_at, quoted_text, quoted_author,
                        quoted_url, links_json, metrics_json, raw_metadata_json,
                        status, episode_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.id,
                        item.source_type,
                        item.author_handle,
                        item.author_name,
                        item.text,
                        item.url,
                        _dt_to_iso(item.created_at),
                        item.bookmarked_at.isoformat(),
                        item.quoted_text,
                        item.quoted_author,
                        item.quoted_url,
                        json.dumps([link.model_dump() for link in item.links]),
                        json.dumps(item.metrics),
                        json.dumps(item.raw_metadata),
                        item.status.value,
                        item.episode_id,
                    ),
                )
                inserted += 1
        return inserted, existing

    def update_bookmark_links(self, bookmark_id: str, links: list[ExtractedLink]) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE bookmarks SET links_json = ? WHERE id = ?",
                (json.dumps([link.model_dump() for link in links]), bookmark_id),
            )

    def get_pending_bookmarks(
        self,
        limit: int | None = None,
        source_type: str | None = None,
    ) -> list[BookmarkItem]:
        query = "SELECT * FROM bookmarks WHERE status = ?"
        params: list[object] = [BookmarkStatus.PENDING.value]
        if source_type is not None:
            query += " AND source_type = ?"
            params.append(source_type)
        query += " ORDER BY bookmarked_at ASC, rowid ASC"
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_bookmark(r) for r in rows]

    def mark_bookmarks_included(self, bookmark_ids: list[str], episode_id: str) -> None:
        if not bookmark_ids:
            return
        with self._connect() as conn:
            conn.executemany(
                "UPDATE bookmarks SET status = ?, episode_id = ? WHERE id = ?",
                [(BookmarkStatus.INCLUDED.value, episode_id, bid) for bid in bookmark_ids],
            )

    def get_bookmark_counts(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM bookmarks GROUP BY status"
            ).fetchall()
        return {row["status"]: int(row["cnt"]) for row in rows}

    def get_known_bookmark_ids(self, source_type: str | None = None) -> set[str]:
        with self._connect() as conn:
            if source_type:
                rows = conn.execute(
                    "SELECT id FROM bookmarks WHERE source_type = ?", (source_type,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT id FROM bookmarks").fetchall()
        return {row["id"] for row in rows}

    @staticmethod
    def _row_to_bookmark(row: sqlite3.Row) -> BookmarkItem:
        links_data = json.loads(row["links_json"] or "[]")
        return BookmarkItem(
            id=row["id"],
            source_type=row["source_type"],
            author_handle=row["author_handle"],
            author_name=row["author_name"],
            text=row["text"],
            url=row["url"],
            created_at=_iso_to_dt(row["created_at"]),
            bookmarked_at=_iso_to_dt(row["bookmarked_at"]) or utc_now(),
            quoted_text=row["quoted_text"],
            quoted_author=row["quoted_author"],
            quoted_url=row["quoted_url"],
            links=[ExtractedLink.model_validate(item) for item in links_data],
            metrics=json.loads(row["metrics_json"] or "{}"),
            raw_metadata=json.loads(row["raw_metadata_json"] or "{}"),
            status=BookmarkStatus(row["status"]),
            episode_id=row["episode_id"],
        )

    # ------------------------------------------------------------------
    # Episodes
    # ------------------------------------------------------------------

    def save_episode(self, episode: Episode) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO episodes (
                    id, title, description, show_notes_html, published_at,
                    audio_filename, audio_local_path, audio_url, mime_type,
                    file_size_bytes, duration_seconds, bookmark_ids_json,
                    notebook_id, artifact_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = excluded.title,
                    description = excluded.description,
                    show_notes_html = excluded.show_notes_html,
                    published_at = excluded.published_at,
                    audio_filename = excluded.audio_filename,
                    audio_local_path = excluded.audio_local_path,
                    audio_url = excluded.audio_url,
                    mime_type = excluded.mime_type,
                    file_size_bytes = excluded.file_size_bytes,
                    duration_seconds = excluded.duration_seconds,
                    bookmark_ids_json = excluded.bookmark_ids_json,
                    notebook_id = excluded.notebook_id,
                    artifact_id = excluded.artifact_id
                """,
                (
                    episode.id,
                    episode.title,
                    episode.description,
                    episode.show_notes_html,
                    episode.published_at.isoformat(),
                    episode.audio_filename,
                    episode.audio_local_path,
                    episode.audio_url,
                    episode.mime_type,
                    episode.file_size_bytes,
                    episode.duration_seconds,
                    json.dumps(episode.bookmark_ids),
                    episode.notebook_id,
                    episode.artifact_id,
                ),
            )

    def list_episodes(self) -> list[Episode]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM episodes ORDER BY published_at DESC"
            ).fetchall()
        return [self._row_to_episode(r) for r in rows]

    @staticmethod
    def _row_to_episode(row: sqlite3.Row) -> Episode:
        return Episode(
            id=row["id"],
            title=row["title"],
            description=row["description"],
            show_notes_html=row["show_notes_html"],
            published_at=datetime.fromisoformat(row["published_at"]),
            audio_filename=row["audio_filename"],
            audio_local_path=row["audio_local_path"],
            audio_url=row["audio_url"],
            mime_type=row["mime_type"],
            file_size_bytes=int(row["file_size_bytes"]),
            duration_seconds=int(row["duration_seconds"]),
            bookmark_ids=json.loads(row["bookmark_ids_json"] or "[]"),
            notebook_id=row["notebook_id"],
            artifact_id=row["artifact_id"],
        )

    # ------------------------------------------------------------------
    # OAuth Tokens
    # ------------------------------------------------------------------

    def save_token(self, token: OAuthToken) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO oauth_tokens (
                    provider, access_token, refresh_token, token_type,
                    scope, expires_at, user_id, username
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider) DO UPDATE SET
                    access_token = excluded.access_token,
                    refresh_token = COALESCE(excluded.refresh_token, oauth_tokens.refresh_token),
                    token_type = excluded.token_type,
                    scope = excluded.scope,
                    expires_at = excluded.expires_at,
                    user_id = COALESCE(excluded.user_id, oauth_tokens.user_id),
                    username = COALESCE(excluded.username, oauth_tokens.username)
                """,
                (
                    token.provider,
                    token.access_token,
                    token.refresh_token,
                    token.token_type,
                    token.scope,
                    _dt_to_iso(token.expires_at),
                    token.user_id,
                    token.username,
                ),
            )

    def get_token(self, provider: str) -> OAuthToken | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM oauth_tokens WHERE provider = ?", (provider,)
            ).fetchone()
        if row is None:
            return None
        return OAuthToken(
            provider=row["provider"],
            access_token=row["access_token"],
            refresh_token=row["refresh_token"],
            token_type=row["token_type"],
            scope=row["scope"],
            expires_at=_iso_to_dt(row["expires_at"]),
            user_id=row["user_id"],
            username=row["username"],
        )
