#!/usr/bin/env bash
set -euo pipefail

# Safely uploads required GitHub Actions secrets from local `.env` and
# `~/.notebooklm/profiles/default/master_token.json` without printing any secret values.
#
# Usage:
#   ./scripts/push-github-secrets.sh [--env-file .env] [--token-file PATH] [--repo owner/repo]

ENV_FILE=".env"
TOKEN_FILE="${HOME}/.notebooklm/profiles/default/master_token.json"
REPO_FLAG=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env-file)
      ENV_FILE="$2"
      shift 2
      ;;
    --token-file)
      TOKEN_FILE="$2"
      shift 2
      ;;
    --repo)
      REPO_FLAG=(-R "$2")
      shift 2
      ;;
    -h|--help)
      echo "Usage: $0 [--env-file .env] [--token-file ~/.notebooklm/profiles/default/master_token.json] [--repo owner/repo]"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

if ! command -v gh >/dev/null 2>&1; then
  echo "Error: GitHub CLI (gh) is not installed. Install from https://cli.github.com/" >&2
  exit 1
fi

if ! gh auth status >/dev/null 2>&1; then
  echo "Error: gh is not authenticated. Run 'gh auth login' first." >&2
  exit 1
fi

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Error: $ENV_FILE not found. Run 'podcast-gen init' first." >&2
  exit 1
fi

PYTHON_BIN=".venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3)"
fi

get_env_val() {
  local key="$1"
  "$PYTHON_BIN" - "$ENV_FILE" "$key" <<'PY'
import pathlib, sys
env_path = pathlib.Path(sys.argv[1])
key = sys.argv[2]
for raw in env_path.read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    if k.strip() == key:
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        print(v, end="")
        break
PY
}

is_placeholder() {
  local val="$1"
  [[ -z "$val" || "$val" == your_* || "$val" == change-me-* || "$val" == http://127.0.0.1* || "$val" == http://localhost* ]]
}

S3_BUCKET_VAL="$(get_env_val "S3_BUCKET")"
S3_STATE_BUCKET_VAL="$(get_env_val "S3_STATE_BUCKET")"
if [[ -n "$S3_BUCKET_VAL" && "$S3_BUCKET_VAL" == "$S3_STATE_BUCKET_VAL" ]]; then
  echo "Error: S3_BUCKET and S3_STATE_BUCKET must be two separate buckets (public feed vs private state)." >&2
  exit 1
fi

REQUIRED_ENV_SECRETS=(
  "X_CLIENT_ID"
  "PODCAST_BASE_URL"
  "PODCAST_FEED_TOKEN"
  "S3_BUCKET"
  "S3_STATE_BUCKET"
  "S3_ENDPOINT_URL"
  "S3_ACCESS_KEY_ID"
  "S3_SECRET_ACCESS_KEY"
)

OPTIONAL_ENV_SECRETS=(
  "X_CLIENT_SECRET"
)

MISSING=()
for key in "${REQUIRED_ENV_SECRETS[@]}"; do
  val="$(get_env_val "$key")"
  if is_placeholder "$val"; then
    MISSING+=("$key")
  fi
done

if [[ ! -f "$TOKEN_FILE" ]]; then
  MISSING+=("NOTEBOOKLM_MASTER_TOKEN_JSON (missing $TOKEN_FILE)")
fi

if [[ ${#MISSING[@]} -gt 0 ]]; then
  echo "Error: Missing or placeholder values for required secrets:" >&2
  for item in "${MISSING[@]}"; do
    echo "  - $item" >&2
  done
  exit 1
fi

echo "Uploading GitHub Actions secrets (values are never printed)..."

for key in "${REQUIRED_ENV_SECRETS[@]}"; do
  val="$(get_env_val "$key")"
  printf '%s' "$val" | gh secret set "$key" "${REPO_FLAG[@]}"
  echo "  ✓ $key"
done

for key in "${OPTIONAL_ENV_SECRETS[@]}"; do
  val="$(get_env_val "$key")"
  if [[ -n "$val" && "$val" != your_* ]]; then
    printf '%s' "$val" | gh secret set "$key" "${REPO_FLAG[@]}"
    echo "  ✓ $key"
  else
    echo "  - $key (skipped; empty)"
  fi
done

gh secret set NOTEBOOKLM_MASTER_TOKEN_JSON "${REPO_FLAG[@]}" < "$TOKEN_FILE"
echo "  ✓ NOTEBOOKLM_MASTER_TOKEN_JSON"

echo ""
echo "All GitHub Actions secrets uploaded successfully."
