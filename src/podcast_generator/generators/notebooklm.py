"""NotebookLM (Gemini Notebook) Audio Overview generator via notebooklm-py."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

from notebooklm import AudioFormat, AudioLength, NotebookLMClient

from podcast_generator.config import NotebookLMConfig
from podcast_generator.delivery.audio import probe_audio_file
from podcast_generator.models import DigestDocument, GeneratedAudio

logger = logging.getLogger(__name__)

FORMAT_MAP: dict[str, AudioFormat] = {
    "deep_dive": AudioFormat.DEEP_DIVE,
    "brief": AudioFormat.BRIEF,
    "critique": AudioFormat.CRITIQUE,
    "debate": AudioFormat.DEBATE,
}

LENGTH_MAP: dict[str, AudioLength] = {
    "short": AudioLength.SHORT,
    "default": AudioLength.DEFAULT,
    "long": AudioLength.LONG,
}


class NotebookLMGenerationError(RuntimeError):
    """Raised when NotebookLM source ingestion or Audio Overview generation fails."""


class NotebookLMGenerator:
    """Generates real NotebookLM Audio Overviews using notebooklm-py."""

    def __init__(
        self,
        config: NotebookLMConfig,
        client_factory: Callable[..., object] | None = None,
    ) -> None:
        self.config = config
        self._client_factory = client_factory or NotebookLMClient.from_storage

    async def generate(
        self,
        digest: DigestDocument,
        output_path: Path,
    ) -> GeneratedAudio:
        """Create a notebook, upload sources, generate Audio Overview, and download audio."""
        output_path.parent.mkdir(parents=True, exist_ok=True)

        client_kwargs: dict[str, object] = {}
        if self.config.storage_path:
            client_kwargs["path"] = self.config.storage_path
        elif self.config.profile:
            client_kwargs["profile"] = self.config.profile

        cfg_format = "deep_dive" if self.config.audio_format == "auto" else self.config.audio_format
        cfg_length = "long" if self.config.audio_length == "auto" else self.config.audio_length
        effective_format = digest.audio_format or cfg_format
        effective_length = digest.audio_length or cfg_length
        effective_instructions = digest.instructions or self.config.instructions

        audio_format = FORMAT_MAP[effective_format]
        audio_length = LENGTH_MAP[effective_length]

        async with self._client_factory(**client_kwargs) as client:
            notebook = await client.notebooks.create(title=digest.title)
            notebook_id = notebook.id
            logger.info("Created NotebookLM notebook %s (%s)", notebook_id, digest.title)

            try:
                source_ids: list[str] = []

                # 1. Upload compiled Markdown bookmark digest as primary text source
                primary_source = await client.sources.add_text(
                    notebook_id,
                    title=f"{digest.episode_id} — Bookmarks Digest",
                    content=digest.markdown_content,
                    wait=True,
                    wait_timeout=self.config.source_wait_timeout_seconds,
                )
                source_ids.append(primary_source.id)

                # 2. Optionally attach YouTube URLs directly so NotebookLM ingests transcripts
                for yt_url in digest.youtube_urls:
                    try:
                        yt_source = await client.sources.add_url(
                            notebook_id,
                            url=yt_url,
                            wait=True,
                            wait_timeout=self.config.source_wait_timeout_seconds,
                        )
                        source_ids.append(yt_source.id)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "Skipping YouTube URL %s due to NotebookLM ingestion error: %s",
                            yt_url,
                            exc,
                        )

                # 3. Trigger Audio Overview generation
                gen_status = await client.artifacts.generate_audio(
                    notebook_id,
                    source_ids=source_ids,
                    language=self.config.language,
                    instructions=effective_instructions,
                    audio_format=audio_format,
                    audio_length=audio_length,
                )
                task_id = gen_status.task_id
                logger.info(
                    "Started NotebookLM Audio Overview task %s in notebook %s (format=%s, length=%s)",
                    task_id,
                    notebook_id,
                    effective_format,
                    effective_length,
                )

                # 4. Poll until generation finishes
                final_status = await client.artifacts.wait_for_completion(
                    notebook_id,
                    task_id,
                    timeout=self.config.generation_timeout_seconds,
                )
                if not final_status.is_complete:
                    err = final_status.error or str(final_status.status)
                    raise NotebookLMGenerationError(
                        f"NotebookLM audio generation did not complete (task={task_id}): {err}"
                    )

                # 5. Download the exact generated artifact
                downloaded = await client.artifacts.download_audio(
                    notebook_id,
                    output_path=str(output_path),
                    artifact_id=task_id,
                )
                final_file = Path(downloaded)

                size_bytes, duration_seconds, mime_type = probe_audio_file(final_file)
                return GeneratedAudio(
                    file_path=final_file,
                    mime_type=mime_type,
                    file_size_bytes=size_bytes,
                    duration_seconds=duration_seconds,
                    notebook_id=notebook_id,
                    artifact_id=task_id,
                )
            finally:
                if not self.config.keep_notebook:
                    try:
                        await client.notebooks.delete(notebook_id)
                        logger.info("Deleted temporary NotebookLM notebook %s", notebook_id)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "Failed to delete temporary notebook %s: %s", notebook_id, exc
                        )
