#!/usr/bin/env bash
set -euo pipefail

echo "=== Podcast Generator — One-Time Local Bootstrap ==="
echo ""

# 1. Create / update virtual environment (uses uv if installed, else python3 venv)
if command -v uv >/dev/null 2>&1; then
  echo "-> Using uv to set up .venv..."
  uv venv --allow-existing
  uv pip install -e ".[browser,s3]"
else
  echo "-> uv not found; using python3 -m venv..."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -e ".[browser,s3]"
fi

echo "-> Installing Playwright Chromium (used once for NotebookLM Google login)..."
.venv/bin/playwright install chromium

# 2. Scaffold config.yaml and .env if missing
.venv/bin/podcast-gen init

# 3. Helper to update a key in .env without printing secrets
set_env_var() {
  local key="$1"
  local val="$2"
  .venv/bin/python - "$key" "$val" <<'PY'
import pathlib, sys
key, val = sys.argv[1], sys.argv[2]
env_path = pathlib.Path(".env")
lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
out = []
replaced = False
for line in lines:
    if line.startswith(f"{key}="):
        out.append(f"{key}={val}")
        replaced = True
    else:
        out.append(line)
if not replaced:
    out.append(f"{key}={val}")
env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
  chmod 600 .env
}

get_env_var() {
  local key="$1"
  .venv/bin/python - "$key" <<'PY'
import pathlib, sys
key = sys.argv[1]
env_path = pathlib.Path(".env")
if not env_path.exists():
    sys.exit(0)
for line in env_path.read_text(encoding="utf-8").splitlines():
    if line.startswith(f"{key}="):
        print(line.split("=", 1)[1].strip())
        break
PY
}

prompt_if_empty() {
  local key="$1"
  local label="$2"
  local default_val="${3:-}"
  local secret="${4:-false}"
  local current
  current="$(get_env_var "$key")"

  if [[ -n "$current" && "$current" != your_* && "$current" != change-me-* ]]; then
    return
  fi

  local value=""
  if [[ "$secret" == "true" ]]; then
    read -r -s -p "$label: " value
    echo ""
  elif [[ -n "$default_val" ]]; then
    read -r -p "$label [$default_val]: " value
    value="${value:-$default_val}"
  else
    read -r -p "$label: " value
  fi

  if [[ -n "$value" ]]; then
    set_env_var "$key" "$value"
  fi
}

echo ""
echo "-> Checking .env credentials (press Enter to accept defaults)..."
set_env_var "PUBLISHER_BACKEND" "s3"
prompt_if_empty "X_CLIENT_ID" "X OAuth 2.0 Client ID" "" "false"
prompt_if_empty "X_CLIENT_SECRET" "X OAuth 2.0 Client Secret (leave blank for Native App)" "" "true"
prompt_if_empty "S3_BUCKET" "Public R2 feed bucket name" "podcast-feed" "false"
prompt_if_empty "S3_STATE_BUCKET" "Private R2 state bucket name" "podcast-state" "false"
prompt_if_empty "S3_ENDPOINT_URL" "Cloudflare R2 S3 endpoint URL (https://<id>.r2.cloudflarestorage.com)" "" "false"
prompt_if_empty "S3_ACCESS_KEY_ID" "Cloudflare R2 Access Key ID" "" "false"
prompt_if_empty "S3_SECRET_ACCESS_KEY" "Cloudflare R2 Secret Access Key" "" "true"

if [[ "$(get_env_var "PODCAST_BASE_URL")" == "http://127.0.0.1:8080" ]]; then
  read -r -p "Public R2 feed base URL (e.g. https://pub-xxxx.r2.dev, leave blank to keep local): " BASE_URL
  if [[ -n "$BASE_URL" ]]; then
    set_env_var "PODCAST_BASE_URL" "$BASE_URL"
  fi
fi

# Resolve GitHub repo HTTPS URL from `origin` remote when available
REPO_URL=""
if REMOTE_URL="$(git remote get-url origin 2>/dev/null || true)"; then
  case "$REMOTE_URL" in
    https://github.com/*)
      REPO_URL="${REMOTE_URL%.git}"
      ;;
    git@github.com:*)
      REPO_URL="https://github.com/${REMOTE_URL#git@github.com:}"
      REPO_URL="${REPO_URL%.git}"
      ;;
  esac
fi

# 4. Authorize X (Twitter) OAuth 2.0 PKCE and push state.db to private R2 bucket
echo ""
echo "=== Step 1/2: X (Twitter) OAuth 2.0 Login ==="
.venv/bin/podcast-gen auth twitter
echo "-> Uploading authenticated state.db to private R2 state bucket..."
.venv/bin/podcast-gen state push

# 5. Mint durable NotebookLM master_token.json
echo ""
echo "=== Step 2/2: NotebookLM Master Token Login ==="
read -r -p "Google account email for NotebookLM (e.g. you@gmail.com): " NLM_EMAIL
.venv/bin/podcast-gen auth notebooklm --master-token --account "$NLM_EMAIL"

TOKEN_FILE="$HOME/.notebooklm/profiles/default/master_token.json"
if [[ ! -f "$TOKEN_FILE" ]]; then
  echo "Warning: Expected $TOKEN_FILE was not found. Check notebooklm output above."
  exit 1
fi

echo ""
if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
  read -r -p "Upload all required secrets (.env + master_token.json) to GitHub Actions Secrets now? [Y/n]: " UPLOAD_GH
  UPLOAD_GH="${UPLOAD_GH:-Y}"
  if [[ "$UPLOAD_GH" =~ ^[Yy]$ ]]; then
    "$(dirname "$0")/push-github-secrets.sh"
  fi
elif command -v pbcopy >/dev/null 2>&1; then
  pbcopy < "$TOKEN_FILE"
  echo "Copied $TOKEN_FILE to your macOS clipboard!"
  if [[ -n "$REPO_URL" ]]; then
    echo "Paste it as NOTEBOOKLM_MASTER_TOKEN_JSON (along with your .env secrets) at:"
    echo "  ${REPO_URL}/settings/secrets/actions"
  else
    echo "Paste it as NOTEBOOKLM_MASTER_TOKEN_JSON (along with your .env secrets) in your repository's GitHub Actions Secrets."
  fi
else
  echo "Upload your .env values and $TOKEN_FILE as GitHub Repository Secrets (or run ./scripts/push-github-secrets.sh after 'gh auth login')."
fi

echo ""
echo "=== Bootstrap complete! ==="
if [[ -n "$REPO_URL" ]]; then
  echo "1. Trigger your first live test run at:"
  echo "     ${REPO_URL}/actions/workflows/daily-podcast.yml"
else
  echo "1. Trigger your first live test run from GitHub Actions -> Daily Commute Podcast (6:00 AM PT)."
fi
echo ""
echo "2. Once the test run succeeds, get your private RSS URL locally with:"
echo "     .venv/bin/podcast-gen status"
echo ""
echo "3. Add your private RSS URL to your favorite podcast player:"
echo "   - Apple Podcasts (iPhone/iPad): Library -> ... -> Follow a Show by URL -> Paste -> Follow"
echo "   - Apple Podcasts (Mac):         File -> Follow a Show by URL (Shift+Cmd+U) -> Paste -> Follow"
echo "   - Pocket Casts:                 Discover -> Paste RSS URL into search bar -> Subscribe"
echo "   - Overcast:                     Tap '+' -> Add URL -> Paste -> Add"
echo "   - YouTube Music:                Library -> Podcasts -> Add podcast -> Add by RSS feed"
echo "   - AntennaPod (Android):         + Add Podcast -> Add Podcast by RSS Address"
echo "   - Browser (any device):         Replace /feed.xml with /index.html for the built-in web player"
echo "   (Note: Spotify does not support private RSS URLs.)"
