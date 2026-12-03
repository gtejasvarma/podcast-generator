#!/usr/bin/env bash
set -euo pipefail

# 1. Install system tools for audio processing and document conversion
APT_PACKAGES=(ffmpeg sox libsox-fmt-mp3 pandoc)
MISSING_APT=()
for pkg in "${APT_PACKAGES[@]}"; do
  if ! dpkg -s "$pkg" >/dev/null 2>&1; then
    MISSING_APT+=("$pkg")
  fi
done

if (( ${#MISSING_APT[@]} > 0 )); then
  if command -v sudo >/dev/null 2>&1; then
    sudo env DEBIAN_FRONTEND=noninteractive apt-get update -qq
    sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends "${MISSING_APT[@]}"
  else
    env DEBIAN_FRONTEND=noninteractive apt-get update -qq
    env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends "${MISSING_APT[@]}"
  fi
fi

# 2. Install baseline Python packages for source ingestion, podcast audio/RSS, and LLM/TTS SDKs
PY_PACKAGES=(
  yt-dlp
  trafilatura
  beautifulsoup4
  httpx
  pypdf
  feedparser
  pydub
  mutagen
  edge-tts
  feedgen
  google-genai
  openai
  elevenlabs
)

if command -v pyenv >/dev/null 2>&1; then
  PYTHON_BIN="$(pyenv which python3)"
else
  PYTHON_BIN="$(command -v python3)"
fi

if command -v uv >/dev/null 2>&1; then
  uv pip install --quiet --python "$PYTHON_BIN" "${PY_PACKAGES[@]}"
else
  "$PYTHON_BIN" -m pip install --quiet --no-input "${PY_PACKAGES[@]}"
fi

if command -v pyenv >/dev/null 2>&1; then
  pyenv rehash
fi

# 3. Persist ~/.local/bin on PATH for non-interactive shells
touch "$HOME/.bashrc"
sed -i '/case \$- in/,/esac/d' "$HOME/.bashrc" 2>/dev/null || true
grep -qxF 'export PATH="$HOME/.local/bin:$PATH"' "$HOME/.bashrc" || echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
