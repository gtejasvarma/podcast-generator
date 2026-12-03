"""Audio file probing (duration, file size, MIME type) for RSS enclosures."""

from __future__ import annotations

from pathlib import Path

from mutagen import File as MutagenFile

EXTENSION_MIME_MAP = {
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".aac": "audio/aac",
}


def detect_mime_type(file_path: Path) -> str:
    """Detect audio MIME type from magic header bytes with extension fallback."""
    try:
        header = file_path.read_bytes()[:16]
    except OSError:
        header = b""

    if header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
        return "audio/mpeg"
    if len(header) >= 8 and header[4:8] == b"ftyp":
        return "audio/mp4"
    if header.startswith(b"RIFF") and b"WAVE" in header:
        return "audio/wav"
    if header.startswith(b"OggS"):
        return "audio/ogg"

    return EXTENSION_MIME_MAP.get(file_path.suffix.lower(), "audio/mp4")


def probe_audio_file(file_path: Path) -> tuple[int, int, str]:
    """Return (file_size_bytes, duration_seconds, mime_type) for an audio file."""
    size_bytes = file_path.stat().st_size
    mime_type = detect_mime_type(file_path)
    duration_seconds = 0

    try:
        audio = MutagenFile(file_path)
        if audio is not None and getattr(audio, "info", None) is not None:
            length = getattr(audio.info, "length", 0)
            if length:
                duration_seconds = max(1, int(round(float(length))))
    except Exception:  # noqa: BLE001
        duration_seconds = 0

    return size_bytes, duration_seconds, mime_type


def format_itunes_duration(seconds: int) -> str:
    """Format duration in seconds as HH:MM:SS or MM:SS for iTunes RSS tags."""
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"
