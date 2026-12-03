# podcast-generator

Generate podcasts from curated sources (Twitter/X bookmarks, Instagram saves, etc.) and organize the rest into a personal knowledge CRM.

## v1 Architecture: Twitter/X Bookmarks → NotebookLM → Private Podcast RSS

```
X API v2 Bookmarks ─▶ SQLite State Store ─▶ Article & Link Enricher ─▶ NotebookLM (notebooklm-py) ─▶ Private RSS Feed
 (OAuth 2.0 PKCE)      (dedup + queue)      (trafilatura + YouTube)      (Audio Overview .m4a)         (Local / R2 / S3)
```

### What's Included
- **Official X API v2 Bookmarks Connector** (`sources/twitter.py`, `sources/twitter_oauth.py`): OAuth 2.0 PKCE login with automatic refresh-token rotation, long-form `note_tweet` + quoted tweet expansion, and credit-saving incremental pagination that stops at previously synced bookmarks.
- **Link & Article Enrichment** (`enrichment/extractor.py`, `enrichment/digest.py`): Fetches and cleans linked web articles via `trafilatura`, passes linked YouTube URLs directly to NotebookLM for native transcript extraction, and compiles a focused Markdown digest + HTML show notes.
- **NotebookLM Audio Overview Generator** (`generators/notebooklm.py`): Automates NotebookLM (Gemini Notebook) via [`notebooklm-py`](https://github.com/teng-lin/notebooklm-py) to create a notebook, upload the digest and linked videos, generate an Audio Overview (`deep_dive`, `brief`, `critique`, or `debate`), and download the audio.
- **Private Podcast RSS Feed** (`delivery/rss.py`, `delivery/publisher.py`, `delivery/server.py`): Produces an Apple Podcasts / Pocket Casts / Overcast compatible RSS 2.0 XML feed locked with `<itunes:block>yes</itunes:block>` and `<podcast:locked>yes</podcast:locked>` behind an unguessable secret URL token. Supports local static serving (with HTTP `Range` support) and Cloudflare R2 / AWS S3 publishing.
- **Modular Foundation**: Pluggable `BookmarkSource`, `AudioGenerator`, and `Publisher` protocols + SQLite `status` field (`pending`, `included`, `skipped`, `archived`) ready for future Instagram ingestion and personal knowledge CRM triage.

---

## Quick Start

### 1. Install
```bash
uv venv
source .venv/bin/activate
uv pip install -e ".[browser,s3,dev]"
playwright install chromium   # Only needed once for interactive `notebooklm login`
```

### 2. Initialize config & `.env`
```bash
podcast-gen init
```
This creates `config.yaml` and `.env` (with a freshly generated secret `PODCAST_FEED_TOKEN`).

### 3. Configure X (Twitter) API v2 OAuth 2.0
1. Open the [X Developer Console](https://developer.x.com) and create/select an App (pay-per-use credits — reading personal bookmarks costs fractions of a cent per run).
2. Under **User authentication settings**, enable **OAuth 2.0**:
   - **Type of App**: Native App (Public) or Web App (Confidential)
   - **Callback URI**: `http://127.0.0.1:8765/callback`
   - **Scopes**: `bookmark.read`, `tweet.read`, `users.read`, `offline.access`
3. Copy your **Client ID** (and **Client Secret** if Confidential) into `.env`:
   ```env
   X_CLIENT_ID=...
   X_CLIENT_SECRET=...
   ```
4. Authenticate once:
   ```bash
   podcast-gen auth twitter
   ```

### 4. Authenticate NotebookLM
Run the one-time interactive Google login (saves session cookies to `~/.notebooklm/profiles/default/storage_state.json`):
```bash
podcast-gen auth notebooklm
```
Verify your session anytime:
```bash
podcast-gen auth notebooklm --check
```

### 5. Run the Pipeline
```bash
# Full end-to-end: sync new X bookmarks -> enrich links -> generate NotebookLM podcast -> publish RSS
podcast-gen run

# Or test immediately using the bundled sample bookmarks (no X API or NotebookLM call):
podcast-gen run --source-file examples/sample_bookmarks.json --dry-run
```

### 6. Automated Daily Run at 6:00 AM PT (GitHub Actions + Cloudflare R2 — Free!)

You don't need a dedicated paid server. The included workflow [`.github/workflows/daily-podcast.yml`](.github/workflows/daily-podcast.yml) runs on GitHub's cloud every day at **5:47 AM Pacific Time** (automatically handling PST/PDT Daylight Saving Time and avoiding top-of-hour queue delays) so your episode is ready in your podcast app well before **6:30 AM PT**.

#### One-Time Setup Checklist

1. **Create two Cloudflare R2 buckets** (both free on Cloudflare R2's 10 GB free tier):
   - **`podcast-feed` (Public `r2.dev` or custom domain enabled)**: serves ONLY `/feeds/<PODCAST_FEED_TOKEN>/feed.xml`, `index.html`, and `episodes/*.m4a`.
   - **`podcast-state` (Private — public access OFF)**: stores `state/state.db` containing your bookmark history, episode list, and auto-rotated X OAuth refresh tokens.
   - Create an R2 API Token with **Object Read & Write** permissions on both buckets.

2. **Bootstrap X & NotebookLM credentials once on your laptop**:
   ```bash
   # 1. Fill in X_CLIENT_ID, S3_BUCKET, S3_STATE_BUCKET, S3_ENDPOINT_URL, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY in .env
   podcast-gen auth twitter
   podcast-gen state push     # Uploads initial authenticated state.db to your PRIVATE S3_STATE_BUCKET

   # 2. Mint a durable NotebookLM master token (doesn't rotate/expire like web cookie snapshots)
   podcast-gen auth notebooklm --master-token --account you@gmail.com
   ```

3. **Add GitHub Repository Secrets** (*GitHub Repo → Settings → Secrets and variables → Actions*):

   | Secret | Value |
   | --- | --- |
   | `X_CLIENT_ID` | Your X OAuth 2.0 Client ID |
   | `X_CLIENT_SECRET` | Your X OAuth 2.0 Client Secret (leave blank for Public/Native apps) |
   | `NOTEBOOKLM_MASTER_TOKEN_JSON` | Full contents of `~/.notebooklm/profiles/default/master_token.json` |
   | `PODCAST_BASE_URL` | Public URL of your R2 feed bucket (e.g. `https://pub-xxxx.r2.dev`) |
   | `PODCAST_FEED_TOKEN` | Your random secret token from `.env` |
   | `S3_BUCKET` | Name of your **public** R2 feed bucket |
   | `S3_STATE_BUCKET` | Name of your **private** R2 state bucket |
   | `S3_ENDPOINT_URL` | `https://<account_id>.r2.cloudflarestorage.com` |
   | `S3_ACCESS_KEY_ID` | R2 Access Key ID |
   | `S3_SECRET_ACCESS_KEY` | R2 Secret Access Key |

4. **Test with a manual trigger**:
   Go to **Actions → Daily Commute Podcast (6:00 AM PT) → Run workflow** to verify end-to-end.

5. **Subscribe on your phone**:
   Paste your private RSS URL into **Apple Podcasts** (*Library → ⋯ → Follow a Show by URL*), **Pocket Casts**, or **Overcast**:
   ```
   https://<PODCAST_BASE_URL>/feeds/<PODCAST_FEED_TOKEN>/feed.xml
   ```

#### Optional: Local HTTP Server for Testing
```bash
podcast-gen serve --host 127.0.0.1 --port 8080
```
Serves both `feed.xml` (with HTTP byte-range seeking for Apple Podcasts) and a companion web player at `/feeds/<PODCAST_FEED_TOKEN>/index.html`, with directory listings disabled.

---

## CLI Reference

| Command | Description |
| --- | --- |
| `podcast-gen init` | Create `config.yaml` and `.env` with a secret feed token |
| `podcast-gen auth twitter` | Run X API v2 OAuth 2.0 PKCE login |
| `podcast-gen auth notebooklm` | Authenticate (`--master-token --account EMAIL` for CI, or `--check`) |
| `podcast-gen state pull \| push` | Sync `state.db` with your private R2/S3 state bucket |
| `podcast-gen sync` | Fetch new bookmarks from X (or `--source-file path.json`) |
| `podcast-gen generate` | Compile digest and generate Audio Overview via NotebookLM (`--dry-run` supported) |
| `podcast-gen publish` | Regenerate and publish `feed.xml` + `index.html` |
| `podcast-gen run` | Execute `sync → generate → publish` (add `--sync-state` for stateless CI) |
| `podcast-gen serve` | Serve local output directory over HTTP with Range support |
| `podcast-gen status` | Inspect pending bookmark queue, auth state, and episode history |

## Running Tests
```bash
.venv/bin/pytest -v
```
