# ADR-001: Two-Bucket Cloudflare R2 Architecture & Unlisted Private RSS

- **Status:** Accepted
- **Date:** 2026-12-03
- **Related Spec:** [Spec 001](../specs/001-x-bookmarks-to-private-podcast.md)

## Context
Running a daily automated bookmark-to-podcast pipeline on stateless GitHub Actions runners requires persisting `state.db` (which stores bookmark deduplication history, episode metadata, and auto-rotated X OAuth 2.0 refresh tokens) while also serving `.m4a` audio files and `feed.xml` over HTTPS with byte-range seeking for Apple Podcasts and other players — ideally for free and safely even on a public GitHub repository.

## Decision
1. Use **two separate Cloudflare R2 buckets**:
   - `S3_BUCKET` (public `r2.dev` or custom domain): serves ONLY `/feeds/<PODCAST_FEED_TOKEN>/feed.xml`, `index.html`, and `episodes/*.m4a`.
   - `S3_STATE_BUCKET` (private — public access OFF): stores `state/state.db`. Enforce `S3_STATE_BUCKET != S3_BUCKET` in code (`S3StateSync`).
2. Protect the RSS feed via an unguessable secret token path (`PODCAST_FEED_TOKEN`), `<itunes:block>yes</itunes:block>`, `<googleplay:block>yes</googleplay:block>`, and `<podcast:locked>yes</podcast:locked>`.
3. Redact private feed URLs, private state bucket names, and NotebookLM account email/cookie output whenever running in CI (`GITHUB_ACTIONS=true` or `CI=true`).

## Alternatives Considered
1. **Single public R2 bucket for both audio and `state.db`** — Rejected: if someone discovered or guessed the `state/state.db` key on a public bucket, they could steal X OAuth refresh tokens.
2. **Commit `state.db` back to the GitHub repository on each run** — Rejected: committing a binary SQLite file containing OAuth tokens to git is unsafe (especially on a public repo) and bloats git history.
3. **Always-on VPS / Fly.io / Render** — Rejected: costs money and adds server maintenance for a job that only runs ~10 minutes per day.
4. **HTTP Basic Auth on the RSS feed** — Rejected: poor or inconsistent support across podcast apps (Pocket Casts, YouTube Music, Overcast, etc.), whereas capability-URL private RSS feeds work universally.

## Why We Chose This
Two-bucket R2 + GitHub Actions costs \$0/month on free tiers, keeps OAuth refresh tokens strictly private, works across every major podcast app (except Spotify, which blocks all private RSS feeds), and stays safe even when the repository itself is public.

## Consequences & Revisit Triggers
- Requires creating two R2 buckets instead of one during setup (automated via `docs/AGENT_SETUP.md`).
- Anyone possessing the full `PODCAST_FEED_TOKEN` URL can listen to the feed; rotating `PODCAST_FEED_TOKEN` revokes prior links.
- Revisit if the user ever needs multi-user authentication or per-listener access revocation.
