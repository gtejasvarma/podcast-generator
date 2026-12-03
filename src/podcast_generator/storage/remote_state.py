"""Remote SQLite state sync against a private Cloudflare R2 / AWS S3 bucket.

Keeping `state.db` in a separate *private* bucket (never the public podcast feed bucket)
protects stored X OAuth refresh tokens while letting stateless GitHub Actions runners
persist deduplication history, episodes, and rotated OAuth tokens across daily runs.
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from podcast_generator.config import AppConfig


class RemoteStateError(RuntimeError):
    """Raised when remote state pull/push fails or is misconfigured."""


class S3StateSync:
    """Pulls and pushes the local SQLite StateStore database to a private S3/R2 bucket."""

    def __init__(self, config: AppConfig, s3_client: object | None = None) -> None:
        self.config = config
        self._s3_client = s3_client

    def _require_bucket(self) -> str:
        bucket = self.config.publisher.s3_state_bucket
        if not bucket:
            raise RemoteStateError(
                "S3_STATE_BUCKET is not configured. Use a dedicated PRIVATE R2/S3 bucket "
                "(separate from your public podcast audio bucket) to store state.db safely."
            )
        if bucket == self.config.publisher.s3_bucket:
            raise RemoteStateError(
                "S3_STATE_BUCKET must be a separate private bucket from S3_BUCKET so "
                "OAuth tokens inside state.db are never exposed publicly."
            )
        return bucket

    def _get_s3_client(self):
        if self._s3_client is not None:
            return self._s3_client
        try:
            import boto3  # type: ignore[import-untyped]
        except ImportError as exc:
            raise RemoteStateError(
                "Remote state sync requires boto3. Install with: uv pip install 'podcast-generator[s3]'"
            ) from exc

        pub = self.config.publisher
        self._s3_client = boto3.client(
            "s3",
            endpoint_url=pub.s3_endpoint_url,
            aws_access_key_id=pub.s3_access_key_id,
            aws_secret_access_key=pub.s3_secret_access_key,
            region_name=pub.s3_region,
        )
        return self._s3_client

    @property
    def state_key(self) -> str:
        return self.config.publisher.s3_state_key.lstrip("/")

    def pull(self) -> bool:
        """Download state.db from the private bucket.

        Returns True if a remote state file existed and was downloaded, or False
        if the remote key does not exist yet (first-time bootstrap).
        """
        bucket = self._require_bucket()
        s3 = self._get_s3_client()
        db_path = self.config.db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = db_path.with_suffix(".db.downloading")

        try:
            s3.download_file(bucket, self.state_key, str(tmp_path))
        except Exception as exc:  # noqa: BLE001
            if tmp_path.exists():
                tmp_path.unlink()
            if _is_not_found_error(exc):
                return False
            raise RemoteStateError(
                f"Failed to pull s3://{bucket}/{self.state_key}: {exc}"
            ) from exc

        shutil.move(str(tmp_path), str(db_path))
        return True

    def push(self) -> str:
        """Create a consistent SQLite snapshot and upload it to the private bucket."""
        bucket = self._require_bucket()
        db_path = self.config.db_path
        if not db_path.exists():
            raise RemoteStateError(f"Local database does not exist yet: {db_path}")

        s3 = self._get_s3_client()
        snapshot_path = db_path.with_suffix(".db.snapshot")

        # Use SQLite's online backup API so we always upload a clean, consistent DB file
        src_conn = sqlite3.connect(db_path)
        dst_conn = sqlite3.connect(snapshot_path)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        try:
            s3.upload_file(
                str(snapshot_path),
                bucket,
                self.state_key,
                ExtraArgs={"ContentType": "application/x-sqlite3"},
            )
        finally:
            if snapshot_path.exists():
                snapshot_path.unlink()

        return f"s3://{bucket}/{self.state_key}"


def _is_not_found_error(exc: Exception) -> bool:
    """Detect S3/R2 404 / NoSuchKey errors without requiring boto3/botocore import."""
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = str((response.get("Error") or {}).get("Code", ""))
        status = (response.get("ResponseMetadata") or {}).get("HTTPStatusCode")
        if code in {"404", "NoSuchKey", "NotFound"} or status == 404:
            return True
    msg = str(exc)
    return "404" in msg or "NoSuchKey" in msg or "Not Found" in msg
