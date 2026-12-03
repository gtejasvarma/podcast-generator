"""Tests for S3StateSync against a private R2/S3 bucket."""

from pathlib import Path

import pytest

from podcast_generator.config import AppConfig, PublisherConfig
from podcast_generator.models import BookmarkItem
from podcast_generator.storage.remote_state import RemoteStateError, S3StateSync
from podcast_generator.storage.state import StateStore


class _FakeNotFoundError(Exception):
    def __init__(self) -> None:
        super().__init__("An error occurred (404) when calling the HeadObject operation: Not Found")
        self.response = {"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}


class _InMemoryS3:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def upload_file(self, filename: str, bucket: str, key: str, ExtraArgs=None) -> None:
        self.objects[(bucket, key)] = Path(filename).read_bytes()

    def download_file(self, bucket: str, key: str, filename: str) -> None:
        data = self.objects.get((bucket, key))
        if data is None:
            raise _FakeNotFoundError()
        Path(filename).write_bytes(data)


def test_state_sync_push_and_pull_roundtrip(tmp_path):
    s3 = _InMemoryS3()

    cfg1 = AppConfig(
        data_dir=tmp_path / "machine1",
        output_dir=tmp_path / "out1",
        publisher=PublisherConfig(
            backend="s3",
            s3_bucket="public-podcasts",
            s3_state_bucket="private-podcast-state",
        ),
    )
    store1 = StateStore(cfg1.db_path)
    store1.upsert_bookmarks(
        [
            BookmarkItem(
                id="9001",
                author_handle="demo_user",
                text="Remember to listen on the commute",
                url="https://x.com/demo_user/status/9001",
            )
        ]
    )

    sync1 = S3StateSync(cfg1, s3_client=s3)
    dest = sync1.push()
    assert dest == "s3://private-podcast-state/state/state.db"

    # Pull onto a brand-new stateless runner directory
    cfg2 = AppConfig(
        data_dir=tmp_path / "runner2",
        output_dir=tmp_path / "out2",
        publisher=PublisherConfig(
            backend="s3",
            s3_bucket="public-podcasts",
            s3_state_bucket="private-podcast-state",
        ),
    )
    sync2 = S3StateSync(cfg2, s3_client=s3)
    assert sync2.pull() is True

    store2 = StateStore(cfg2.db_path)
    pending = store2.get_pending_bookmarks()
    assert [b.id for b in pending] == ["9001"]


def test_state_sync_pull_returns_false_on_404(tmp_path):
    cfg = AppConfig(
        data_dir=tmp_path / "fresh",
        output_dir=tmp_path / "out",
        publisher=PublisherConfig(
            backend="s3",
            s3_bucket="public-podcasts",
            s3_state_bucket="private-podcast-state",
        ),
    )
    sync = S3StateSync(cfg, s3_client=_InMemoryS3())
    assert sync.pull() is False


def test_state_sync_refuses_same_bucket_as_public_feed(tmp_path):
    cfg = AppConfig(
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "out",
        publisher=PublisherConfig(
            backend="s3",
            s3_bucket="same-bucket",
            s3_state_bucket="same-bucket",
        ),
    )
    sync = S3StateSync(cfg, s3_client=_InMemoryS3())
    with pytest.raises(RemoteStateError, match="separate private bucket"):
        sync.pull()
