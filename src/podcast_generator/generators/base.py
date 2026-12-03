"""Abstract protocol for podcast audio generator backends."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from podcast_generator.models import DigestDocument, GeneratedAudio


class AudioGenerator(Protocol):
    """Contract implemented by any audio generation backend (NotebookLM, Gemini TTS, etc.)."""

    async def generate(
        self,
        digest: DigestDocument,
        output_path: Path,
    ) -> GeneratedAudio:
        """Generate a podcast audio file from a DigestDocument."""
        ...
