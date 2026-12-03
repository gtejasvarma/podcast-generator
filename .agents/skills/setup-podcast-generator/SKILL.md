---
name: setup-podcast-generator
description: End-to-end interactive setup for podcast-generator (local or automated daily GitHub Actions + Cloudflare R2), using browser control when available to configure X Developer Portal, Cloudflare R2, OAuth, NotebookLM, and GitHub Secrets.
---

# Setup `podcast-generator`

Follow the full playbook in `docs/AGENT_SETUP.md` from Phase 0 through Phase 6.

## Summary of Phases
1. **Phase 0**: Check local tooling (`python3`, `uv`, `gh`, `git`), detect whether browser-control tools are available, and ask the user for deployment mode (local vs. daily cloud), schedule/timezone, and podcast preferences.
2. **Phase 1**: Install dependencies into `.venv` (`uv pip install -e ".[browser,s3,dev]"`), install Playwright Chromium, run `podcast-gen init`, and apply `config.yaml` preferences.
3. **Phase 2 (X Developer Portal)**: If browser-capable, open `https://developer.x.com/en/portal/dashboard`, configure OAuth 2.0 (`http://127.0.0.1:8765/callback`, scopes `bookmark.read tweet.read users.read offline.access`), and write `X_CLIENT_ID` (and optional `X_CLIENT_SECRET`) directly to `.env`. Pause for login/2FA/billing.
4. **Phase 3 (Cloudflare R2 — Cloud Mode)**: If browser-capable, open `https://dash.cloudflare.com/?to=/:account/r2/overview`, create two separate buckets (`podcast-feed` with public `r2.dev` enabled; `podcast-state` with public access OFF), create a scoped Object Read & Write API token, and write `PODCAST_BASE_URL`, `S3_BUCKET`, `S3_STATE_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, and `S3_SECRET_ACCESS_KEY` directly to `.env`.
5. **Phase 4 (Auth)**: Complete `podcast-gen auth twitter`, run `podcast-gen state push` (cloud mode), and complete `podcast-gen auth notebooklm --master-token --account <email>` (pausing for Google sign-in/2FA).
6. **Phase 5 (Secrets & Verify)**: Upload all GitHub Actions Secrets without echoing values using `./scripts/push-github-secrets.sh`, trigger a test `daily-podcast.yml` run, and confirm success.
7. **Phase 6 (Subscribe in Podcast Player)**: Once setup and the test run succeed, show the user how to run `.venv/bin/podcast-gen status` locally to copy their private RSS feed URL and provide clear app-by-app subscribe steps (Apple Podcasts, Pocket Casts, Overcast, YouTube Music, AntennaPod, Castro, web player, plus note that Spotify doesn't support private RSS URLs).

## Security Rules
- Never echo secrets into stdout or chat.
- Always pause for human login, 2FA, CAPTCHA, or billing screens.
- Always enforce `S3_BUCKET != S3_STATE_BUCKET` with `S3_STATE_BUCKET` private.
