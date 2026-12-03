# Agent Instructions (`podcast-generator`)

## Guided Setup (Claude Code / Codex / Browser-Capable Agents)

When a user asks to **set up, configure, bootstrap, or deploy** this repository, follow **[`docs/AGENT_SETUP.md`](docs/AGENT_SETUP.md)** step by step.

- **If you have browser automation tools** (Playwright MCP, Chrome MCP, Computer Use, etc.), take action directly in the X Developer Console (`developer.x.com`) and Cloudflare R2 Dashboard (`dash.cloudflare.com`) to configure OAuth 2.0, create the public feed + private state buckets, create the scoped R2 API token, and populate `.env`.
- **Always pause for human handoff** on login screens, 2FA/passkeys, CAPTCHAs, and billing/credit confirmations.
- **Never echo secrets** into chat or terminal output. Write credentials directly to `.env` (`chmod 600 .env`) and upload GitHub Actions Secrets via `./scripts/push-github-secrets.sh`.
- **Never commit** `.env`, `config.yaml`, `data/`, `output/`, `*.db`, `storage_state.json`, or `master_token.json`.

## Repository Overview

- Package source: `src/podcast_generator/` (CLI entrypoint: `podcast-gen` → `podcast_generator.cli:cli`)
- Tests: `.venv/bin/pytest -v`
- Local bootstrap script: `./scripts/bootstrap.sh`
- Non-echoing GitHub secret uploader: `./scripts/push-github-secrets.sh`
- Daily workflow: `.github/workflows/daily-podcast.yml` (hardened to redact private feed URLs, bucket names, and NotebookLM account metadata in CI logs)

## Security Invariants

1. `S3_BUCKET` (public podcast feed) and `S3_STATE_BUCKET` (private `state.db` containing X OAuth refresh tokens) must remain separate buckets.
2. In CI (`GITHUB_ACTIONS=true` or `CI=true`), never log `PODCAST_BASE_URL`, `PODCAST_FEED_TOKEN`, `S3_STATE_BUCKET`, or Google account email addresses.
