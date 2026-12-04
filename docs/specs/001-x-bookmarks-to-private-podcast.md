# Spec 001: X Bookmarks to Private NotebookLM Podcast Pipeline

- **Status:** Shipped
- **Date:** 2026-12-03
- **Related Decisions:** [ADR-001](../decisions/001-two-bucket-r2-and-private-rss.md)

## 1. Problem & Context
Saved Twitter/X bookmarks accumulate faster than anyone reads them. Turning saved bookmarks (including linked articles and YouTube talks) into a daily private audio podcast lets the user digest their curated reading list hands-free during a commute, without running paid servers or exposing personal bookmarks publicly.

## 2. Goals & Non-Goals
- **Goals:**
  - Pull new bookmarks incrementally from the official X API v2 via OAuth 2.0 PKCE with automatic refresh-token rotation.
  - Deduplicate bookmarks and track lifecycle status (`pending`, `included`, `skipped`, `archived`) in SQLite (`data/state.db`).
  - Extract full text from linked web articles (`trafilatura`) and attach individual YouTube video URLs natively to NotebookLM.
  - Generate Audio Overviews via `notebooklm-py` and publish an unlisted RSS 2.0 feed + companion web player compatible with Apple Podcasts, Pocket Casts, Overcast, YouTube Music, AntennaPod, and Castro.
  - Run unattended daily at 5:47 AM Pacific Time (DST-safe) on GitHub Actions + Cloudflare R2 free tier, safe even on a public GitHub repository.
  - Provide seamless AI-agent-assisted setup (`AGENTS.md`, `CLAUDE.md`, `docs/AGENT_SETUP.md`, `scripts/push-github-secrets.sh`) for Claude Code / Codex / browser-capable agents.
- **Non-Goals (v1):**
  - Instagram or other social bookmark connectors (protocol-ready via `BookmarkSource`, deferred).
  - Personal knowledge CRM UI for non-podcast bookmarks (status column reserved in SQLite, deferred).

## 3. User Experience & Requirements
- Single CLI (`podcast-gen`) with `init`, `auth twitter`, `auth notebooklm`, `state pull|push`, `sync`, `generate`, `publish`, `run`, `serve`, and `status`.
- Daily cloud run via `.github/workflows/daily-podcast.yml` with dual UTC cron schedules (`47 12 * * *` and `47 13 * * *`) + a Python `America/Los_Angeles` DST guard.
- In CI (`GITHUB_ACTIONS=true` or `CI=true`), private feed URLs, private state bucket names, and NotebookLM account email/cookie output are redacted so public workflow logs never leak private credentials or feed links.
- Clear post-setup instructions for subscribing in major podcast apps (with explicit note that Spotify does not support private RSS URLs).

## 4. Architecture & Implementation Notes
- `src/podcast_generator/sources/` — X API v2 OAuth 2.0 PKCE + incremental bookmarks fetcher + local JSON source for offline dry runs.
- `src/podcast_generator/enrichment/` — Concurrent `trafilatura` extractor + Markdown/HTML digest compiler.
- `src/podcast_generator/generators/` — `NotebookLMGenerator` wrapping `notebooklm-py`.
- `src/podcast_generator/delivery/` — RSS 2.0 XML builder (`<itunes:block>yes</itunes:block>`, `<podcast:locked>yes</podcast:locked>`), local static + S3/R2 publishers, HTTP byte-range server.
- `src/podcast_generator/storage/` — SQLite `StateStore` + `S3StateSync` (enforcing `S3_STATE_BUCKET != S3_BUCKET`).

## 5. Decisions Made & Alternatives Considered

| Decision | Choice Made | Alternatives Considered | Why We Chose It | Decision Record |
| --- | --- | --- | --- | --- |
| Cloud hosting & state persistence | GitHub Actions + two separate Cloudflare R2 buckets (`podcast-feed` public, `podcast-state` private) | Always-on VPS; single R2 bucket; committing `state.db` to git | Zero server cost/ops, strict isolation of X OAuth refresh tokens inside `state.db`, and safe on public repos | [ADR-001](../decisions/001-two-bucket-r2-and-private-rss.md) |
| Private feed access control | Unguessable `PODCAST_FEED_TOKEN` path + `<itunes:block>` / `<podcast:locked>` | HTTP Basic Auth; public directory feed | Works cleanly across Apple Podcasts, Pocket Casts, Overcast, YouTube Music, and AntennaPod without client auth quirks | [ADR-001](../decisions/001-two-bucket-r2-and-private-rss.md) |
| Public-repo CI log safety | Redact full feed URL & state bucket in CI (`cli.py`) and silence NotebookLM auth output (`daily-podcast.yml`) | Rely solely on GitHub's secret masker | Rich 80-column wrapping can split secrets past GitHub's masker, and `notebooklm auth check` prints personal Gmail | [ADR-001](../decisions/001-two-bucket-r2-and-private-rss.md) |

## 6. Verification & Iteration Plan
- Unit + end-to-end `pytest` suite covering OAuth, incremental pagination, article extraction, NotebookLM generation, RSS/HTTP Range serving, R2 state sync, and CI redaction.
- Live test run verified end-to-end on GitHub Actions + Cloudflare R2 + Apple Podcasts subscription.
