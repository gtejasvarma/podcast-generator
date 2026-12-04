"""Tests for NotebookLMGenerator using a fake NotebookLMClient."""

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest
from notebooklm import AudioFormat, AudioLength

from podcast_generator.config import NotebookLMConfig
from podcast_generator.generators.notebooklm import (
    NotebookLMGenerationError,
    NotebookLMGenerator,
)
from podcast_generator.models import DigestDocument


@dataclass
class _FakeStatus:
    task_id: str
    is_complete: bool = True
    error: str | None = None
    status: str = "completed"


class _FakeNotebookLMClient:
    def __init__(self, should_succeed: bool = True) -> None:
        self.should_succeed = should_succeed
        self.calls: list[tuple] = []

        self.notebooks = SimpleNamespace(
            create=self._create_notebook,
            delete=self._delete_notebook,
        )
        self.sources = SimpleNamespace(
            add_text=self._add_text,
            add_url=self._add_url,
        )
        self.artifacts = SimpleNamespace(
            generate_audio=self._generate_audio,
            wait_for_completion=self._wait_for_completion,
            download_audio=self._download_audio,
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def _create_notebook(self, title: str):
        self.calls.append(("create_notebook", title))
        return SimpleNamespace(id="nb-123", title=title)

    async def _delete_notebook(self, notebook_id: str):
        self.calls.append(("delete_notebook", notebook_id))

    async def _add_text(self, notebook_id: str, title: str, content: str, wait: bool, wait_timeout: float):
        self.calls.append(("add_text", notebook_id, title, len(content), wait))
        return SimpleNamespace(id="src-text-1")

    async def _add_url(self, notebook_id: str, url: str, wait: bool, wait_timeout: float):
        self.calls.append(("add_url", notebook_id, url, wait))
        return SimpleNamespace(id="src-yt-1")

    async def _generate_audio(
        self,
        notebook_id: str,
        source_ids: list[str],
        language: str,
        instructions: str,
        audio_format: AudioFormat,
        audio_length: AudioLength,
    ):
        self.calls.append(("generate_audio", notebook_id, source_ids, audio_format, audio_length))
        return _FakeStatus(task_id="art-456")

    async def _wait_for_completion(self, notebook_id: str, task_id: str, timeout: float):
        self.calls.append(("wait_for_completion", notebook_id, task_id))
        return _FakeStatus(
            task_id=task_id,
            is_complete=self.should_succeed,
            error=None if self.should_succeed else "Quota exceeded",
            status="completed" if self.should_succeed else "failed",
        )

    async def _download_audio(self, notebook_id: str, output_path: str, artifact_id: str):
        self.calls.append(("download_audio", notebook_id, artifact_id, output_path))
        path = Path(output_path)
        # Write minimal MP4 ftyp header so MIME detection identifies audio/mp4
        path.write_bytes(b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00M4A mp42")
        return str(path)


@pytest.mark.asyncio
async def test_notebooklm_generator_happy_path(tmp_path):
    fake_client = _FakeNotebookLMClient(should_succeed=True)
    cfg = NotebookLMConfig(
        audio_format="debate",
        audio_length="short",
        keep_notebook=False,
    )
    gen = NotebookLMGenerator(cfg, client_factory=lambda **kw: fake_client)

    digest = DigestDocument(
        episode_id="ep-test",
        title="Morning Test",
        bookmark_ids=["1", "2"],
        markdown_content="# Digest\n\nSome content",
        show_notes_html="<p>Notes</p>",
        show_notes_text="Notes",
        youtube_urls=["https://youtu.be/abc123"],
    )

    out_path = tmp_path / "ep-test.m4a"
    audio = await gen.generate(digest, out_path)

    assert audio.file_path == out_path
    assert audio.mime_type == "audio/mp4"
    assert audio.file_size_bytes > 0
    assert audio.notebook_id == "nb-123"
    assert audio.artifact_id == "art-456"

    call_names = [c[0] for c in fake_client.calls]
    assert call_names == [
        "create_notebook",
        "add_text",
        "add_url",
        "generate_audio",
        "wait_for_completion",
        "download_audio",
        "delete_notebook",
    ]
    gen_call = fake_client.calls[3]
    assert gen_call[2] == ["src-text-1", "src-yt-1"]
    assert gen_call[3] == AudioFormat.DEBATE
    assert gen_call[4] == AudioLength.SHORT


@pytest.mark.asyncio
async def test_notebooklm_generator_raises_on_failed_artifact(tmp_path):
    fake_client = _FakeNotebookLMClient(should_succeed=False)
    gen = NotebookLMGenerator(NotebookLMConfig(), client_factory=lambda **kw: fake_client)
    digest = DigestDocument(
        episode_id="ep-fail",
        title="Fail Test",
        bookmark_ids=["1"],
        markdown_content="# Fail",
        show_notes_html="<p>Fail</p>",
        show_notes_text="Fail",
    )

    with pytest.raises(NotebookLMGenerationError, match="Quota exceeded"):
        await gen.generate(digest, tmp_path / "ep-fail.m4a")


@pytest.mark.asyncio
async def test_notebooklm_generator_uses_digest_overrides_in_auto_mode(tmp_path):
    fake_client = _FakeNotebookLMClient(should_succeed=True)
    cfg = NotebookLMConfig(audio_format="auto", audio_length="auto", keep_notebook=True)
    gen = NotebookLMGenerator(cfg, client_factory=lambda **kw: fake_client)
    digest = DigestDocument(
        episode_id="ep-auto",
        title="Critique of AI UX",
        bookmark_ids=["1"],
        markdown_content="# Critique",
        show_notes_html="<p>Notes</p>",
        show_notes_text="Notes",
        audio_format="critique",
        audio_length="long",
        instructions="Walk through how Shreyas Doshi and Ami Vora would critique this.",
    )

    await gen.generate(digest, tmp_path / "ep-auto.m4a")
    gen_call = [c for c in fake_client.calls if c[0] == "generate_audio"][0]
    assert gen_call[3] == AudioFormat.CRITIQUE
    assert gen_call[4] == AudioLength.LONG
