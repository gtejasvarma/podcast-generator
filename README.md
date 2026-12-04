# podcast-generator

Turn your saved **Twitter/X bookmarks** into a daily, private AI-generated podcast you can listen to in Apple Podcasts, Pocket Casts, or Overcast.

Every day (or on demand), `podcast-generator` pulls your newly saved bookmarks via the official X API v2, extracts the full text of linked web articles, attaches linked YouTube videos, sends the compiled digest to **Google NotebookLM** to generate a conversational Audio Overview, and publishes an unlisted RSS 2.0 feed + companion web player.

---

## What It Does

```text
X API v2 Bookmarks ─▶ SQLite State Store ─▶ Link Enricher ─▶ Editorial Theme Planner ─▶ Google NotebookLM ─▶ Private Podcast RSS
 (OAuth 2.0 PKCE)      (dedup + queue)      (trafilatura)    (themes + splits + lens)    (1..5 episodes)      (Local or R2 / S3)
```

Each run executes six stages:

1. **Sync (`sources/twitter.py`)** — Fetches new bookmarks newest-first from the official X API v2 using OAuth 2.0 PKCE (with automatic refresh-token rotation). Expands long-form `note_tweet` posts and quoted tweets, and stops paginating as soon as it reaches a previously seen bookmark ID to minimize API credits.
2. **Deduplicate & Queue (`storage/state.py`)** — Stores bookmarks, episodes, and OAuth tokens in a local SQLite database (`data/state.db`). Each bookmark tracks an explicit status (`pending`, `included`, `skipped`, `archived`) so nothing is processed twice and excess bookmarks roll over cleanly to future episodes.
3. **Enrich (`enrichment/extractor.py`)** — Concurrently fetches linked web articles and extracts clean article text via `trafilatura`. Individual YouTube video links are passed directly to NotebookLM so it can ingest transcripts natively.
4. **Editorial Theme Planning & Multi-Episode Splitting (`enrichment/planner.py`, `enrichment/digest.py`)** — Uses NotebookLM chat on a temporary triage notebook (zero extra API keys!) to discover organic themes from what authors are saying today, decide whether to produce 1 episode or split into up to 5 focused episodes, pick the ideal NotebookLM format (`deep_dive`, `critique`, `debate`, or `brief`) and length (`long` / `default` / `short`) per episode, and route leftover 1-offs into a closing *Quick Signals & Wildcards* segment. For PM-relevant themes, it pairs each theme with 1–2 elite product thinkers (e.g., Shreyas Doshi, Paul Graham, Ami Vora, Gibson Biddle, Nikhil Vora, Marty Cagan, Rory Sutherland, Elena Verna, Ron Kohavi, and more) and builds a bespoke host prompt walking through their reasoning, customer behavior observations, and product/UX decisions. Non-PM themes are explored authentically on their own terms.
5. **Generate Audio (`generators/notebooklm.py`)** — Uses [`notebooklm-py`](https://github.com/teng-lin/notebooklm-py) to create a NotebookLM notebook per planned episode, upload the theme-structured digest and linked YouTube videos, generate each Audio Overview with its tailored format/length/instructions, and download the `.m4a` audio file.
6. **Publish Private RSS Incrementally (`delivery/`)** — Saves and publishes each episode immediately upon completion to an Apple Podcasts / Pocket Casts / Overcast compatible RSS 2.0 feed (`feed.xml`) with theme-grouped show notes and a companion web player (`index.html`) behind an unguessable secret path (`/feeds/<PODCAST_FEED_TOKEN>/feed.xml`). Marks the feed with `<itunes:block>yes</itunes:block>`, `<googleplay:block>yes</googleplay:block>`, and `<podcast:locked>yes</podcast:locked>`.

---

## Prerequisites

### Required for Local Runs

1. **Python 3.12+** (and optionally [`uv`](https://docs.astral.sh/uv/) for fast virtual environment setup).
2. **X (Twitter) Developer Account & OAuth 2.0 App**:
   - Create or select an App in the [X Developer Console](https://developer.x.com) with pay-per-use API credits (syncing personal bookmarks costs fractions of a cent per run).
   - Enable **User authentication settings (OAuth 2.0)**:
     - **App type**: Native App (Public) or Web App (Confidential)
     - **Callback URI**: `http://127.0.0.1:8765/callback`
     - **Required scopes**: `bookmark.read`, `tweet.read`, `users.read`, `offline.access`
   - Note your **Client ID** (and **Client Secret** if using a Confidential/Web App).
3. **Google Account with NotebookLM access**:
   - Audio Overviews are generated via the unofficial [`notebooklm-py`](https://github.com/teng-lin/notebooklm-py) library using your Google session.
   - Playwright Chromium is required **once locally** for interactive Google login (`playwright install chromium`).
4. **A podcast app supporting private RSS URLs** — e.g. Apple Podcasts (*Library → ⋯ → Follow a Show by URL*), Pocket Casts, or Overcast.

### Additional Prerequisites for Automated Daily Cloud Runs (GitHub Actions)

5. **GitHub repository** with GitHub Actions enabled (works on both private and public repos — see [Security & Privacy](#security--privacy)).
6. **Cloudflare R2 account** (free on R2's 10 GB free tier) or any S3-compatible object storage, configured with **two separate buckets**:
   - **`podcast-feed` (Public access ON via `r2.dev` or a custom domain)** — serves only `/feeds/<PODCAST_FEED_TOKEN>/feed.xml`, `index.html`, and `episodes/*.m4a`.
   - **`podcast-state` (Private — Public access OFF)** — stores `state/state.db` containing your bookmark history, episode list, and auto-rotated X OAuth refresh tokens. The app refuses to sync state if both buckets are set to the same name.
   - **R2 API Token** with **Object Read & Write** permissions scoped to those two buckets, plus your S3 endpoint URL (`https://<account_id>.r2.cloudflarestorage.com`).
7. *(Optional)* [`gh` CLI](https://cli.github.com/) logged in locally if you want `./scripts/bootstrap.sh` to upload your NotebookLM secret to GitHub automatically.

---

## Fastest Setup: Let an AI Agent Do It (Claude Code / Codex / Browser Agents)

This repo ships with built-in agent instructions ([`AGENTS.md`](AGENTS.md), [`CLAUDE.md`](CLAUDE.md), [`docs/AGENT_SETUP.md`](docs/AGENT_SETUP.md), and [`.agents/skills/setup-podcast-generator/SKILL.md`](.agents/skills/setup-podcast-generator/SKILL.md)).

If you use **Claude Code**, **Codex**, **Cursor**, or another coding agent — especially one with **browser control** (Playwright MCP, Chrome MCP, Computer Use) — clone/fork this repo, open it in your agent, and paste:

> Set up `podcast-generator` for me by following `docs/AGENT_SETUP.md`. Use your browser control tools to configure X Developer Portal and Cloudflare R2 automatically, pausing only when I need to sign in, complete 2FA/CAPTCHA, or confirm billing.

What the agent handles automatically:
- Installs `.venv`, Playwright Chromium, and scaffolds `config.yaml` + `.env`
- Navigates **X Developer Portal** to set up OAuth 2.0 (`http://127.0.0.1:8765/callback` + required scopes) and writes your Client ID/Secret straight to `.env`
- Navigates **Cloudflare R2** to create your public feed bucket (`podcast-feed` with `r2.dev` enabled), your private state bucket (`podcast-state` with public access OFF), and a scoped Object Read & Write R2 API token
- Runs X OAuth + NotebookLM login (pausing cleanly for Google/X login & 2FA)
- Uploads all GitHub Actions Secrets safely via `./scripts/push-github-secrets.sh` without echoing any secret values into chat, then triggers and verifies a live workflow run

*(Agents without browser control automatically fall back to a guided CLI checklist.)*

---

## Quick Start (Manual Local Usage)

### 1. Install

```bash
uv venv
source .venv/bin/activate
uv pip install -e ".[browser,s3,dev]"
playwright install chromium   # Needed once for interactive NotebookLM login
```

### 2. Initialize config and `.env`

```bash
podcast-gen init
```

This copies `config.example.yaml` → `config.yaml` and `.env.example` → `.env` (automatically generating a random `PODCAST_FEED_TOKEN`). Both files are gitignored.

### 3. Try a Dry Run Immediately (No Accounts Required)

Test digest compilation end-to-end using the bundled sample bookmarks without calling X or NotebookLM:

```bash
podcast-gen run --source-file examples/sample_bookmarks.json --dry-run
```

### 4. Authenticate X and NotebookLM

Add your `X_CLIENT_ID` (and `X_CLIENT_SECRET` if using a Confidential app) to `.env`, then run:

```bash
# Authorize X API v2 via OAuth 2.0 PKCE (opens browser)
podcast-gen auth twitter

# Authorize NotebookLM via Google login (opens Playwright browser)
podcast-gen auth notebooklm

# Verify NotebookLM session anytime
podcast-gen auth notebooklm --check
```

### 5. Generate & Serve Locally

```bash
# Full pipeline: sync new X bookmarks -> enrich links -> generate NotebookLM audio -> build RSS
podcast-gen run

# Serve feed.xml, companion web player, and audio files locally (with HTTP Range seeking)
podcast-gen serve --host 127.0.0.1 --port 8080
```

---

## Automated Daily Podcast (GitHub Actions + Cloudflare R2)

The included workflow [`.github/workflows/daily-podcast.yml`](.github/workflows/daily-podcast.yml) runs automatically every day at **5:47 AM Pacific Time** (handling PST/PDT Daylight Saving Time automatically via dual UTC cron schedules and a timezone guard) so a fresh episode is ready before 6:30 AM PT — with zero always-on servers.

### Option A: One-Command Local Bootstrap (Recommended)

After creating your X OAuth App and two Cloudflare R2 buckets, run the interactive bootstrap script from your machine:

```bash
./scripts/bootstrap.sh
```

It sets up `.venv`, installs Playwright Chromium, prompts for your `.env` values, completes X OAuth login, uploads your initial `state.db` to your private R2 bucket, mints a durable NotebookLM `master_token.json`, and offers to upload all GitHub Secrets in one step via `./scripts/push-github-secrets.sh` (or copies the NotebookLM token to your clipboard on macOS).

### Option B: Manual Cloud Setup

1. Fill in `X_CLIENT_ID`, `X_CLIENT_SECRET` (if confidential), `PODCAST_BASE_URL`, `S3_BUCKET`, `S3_STATE_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, and `S3_SECRET_ACCESS_KEY` in `.env` (and set `PUBLISHER_BACKEND=s3`).
2. Authenticate locally and push initial state + mint a durable NotebookLM master token:
   ```bash
   podcast-gen auth twitter
   podcast-gen state push
   podcast-gen auth notebooklm --master-token --account you@gmail.com
   ```
3. Upload all required **GitHub Repository Secrets** via `./scripts/push-github-secrets.sh` (requires `gh auth login`), or add them manually under *Settings → Secrets and variables → Actions*:

   | Secret | Required | Value |
   | --- | --- | --- |
   | `X_CLIENT_ID` | Yes | X OAuth 2.0 Client ID |
   | `X_CLIENT_SECRET` | Confidential apps only | X OAuth 2.0 Client Secret (leave unset for Native/Public apps) |
   | `NOTEBOOKLM_MASTER_TOKEN_JSON` | Yes | Full contents of `~/.notebooklm/profiles/default/master_token.json` |
   | `PODCAST_BASE_URL` | Yes | Public URL of your R2 feed bucket (e.g. `https://pub-xxxx.r2.dev`) |
   | `PODCAST_FEED_TOKEN` | Yes | Unguessable random token from `.env` |
   | `S3_BUCKET` | Yes | Name of your **public** R2 feed bucket |
   | `S3_STATE_BUCKET` | Yes | Name of your **private** R2 state bucket (must differ from `S3_BUCKET`) |
   | `S3_ENDPOINT_URL` | Yes | `https://<account_id>.r2.cloudflarestorage.com` |
   | `S3_ACCESS_KEY_ID` | Yes | R2 Access Key ID |
   | `S3_SECRET_ACCESS_KEY` | Yes | R2 Secret Access Key |

4. Trigger a manual test run under **Actions → Daily Commute Podcast (6:00 AM PT) → Run workflow** and confirm it completes with a green check.
5. Follow [Subscribe in Your Favorite Podcast Player](#subscribe-in-your-favorite-podcast-player) below to add your private feed to your phone.

---

## Subscribe in Your Favorite Podcast Player

After setup and your first test run succeed, grab your private RSS feed URL locally at any time with:

```bash
.venv/bin/podcast-gen status
```

Your private URLs follow this format:
- **Private RSS Feed**: `https://<PODCAST_BASE_URL>/feeds/<PODCAST_FEED_TOKEN>/feed.xml`
- **Companion Web Player**: `https://<PODCAST_BASE_URL>/feeds/<PODCAST_FEED_TOKEN>/index.html`

> **Tip:** Treat your feed URL like a private link — anyone with the URL can listen, so keep `PODCAST_FEED_TOKEN` out of public posts or screenshots.

### Add to Your Player

| Podcast App | How to Subscribe |
| --- | --- |
| **Apple Podcasts** *(iPhone / iPad)* | Open Apple Podcasts → **Library** → tap **`⋯`** (top-right) → **Follow a Show by URL…** → paste your RSS URL → **Follow** |
| **Apple Podcasts** *(Mac)* | Open Apple Podcasts → menu bar **File → Follow a Show by URL…** (`⇧⌘U`) → paste your RSS URL → **Follow** |
| **Pocket Casts** *(iOS / Android / Web)* | Tap **Discover** (magnifying glass) → paste your RSS URL directly into the search bar → **Search** → open the show → **Subscribe** |
| **Overcast** *(iOS)* | Tap **`+`** (top-right) → **Add URL** → paste your RSS URL → **Add** |
| **YouTube Music** *(iOS / Android / Web)* | Go to **Library → Podcasts → Add podcast → Add a podcast by RSS feed** → paste your RSS URL → **Add** |
| **AntennaPod** *(Android)* | Tap **`+ Add Podcast`** → **Add Podcast by RSS Address** → paste your RSS URL → **Confirm** → **Subscribe** |
| **Castro** *(iOS)* | Tap **Discover** → paste your RSS URL into search → select the feed → **Subscribe** |
| **Any Browser** *(No app needed)* | Open `https://<PODCAST_BASE_URL>/feeds/<PODCAST_FEED_TOKEN>/index.html` to play episodes directly with full show notes and links |

> **Note on Spotify:** Spotify does not support subscribing to arbitrary private RSS URLs. Use one of the apps above (or the built-in web player) to listen.

---

## Configuration & Customization

Copy `config.example.yaml` to `config.yaml` (created automatically by `podcast-gen init`) to customize pipeline behavior:

- **`twitter`**: `max_bookmarks_per_sync` (default `50`), optional `folder_id` to sync a specific X Bookmark Folder.
- **`enrichment`**: toggle `fetch_linked_articles`, set `max_article_chars` (default `12000`), `max_concurrency`, and `attach_youtube_urls`.
- **`editorial`**: toggle `enabled` (default `true`), set `persona` (default `"Product Manager"`), `focus_pillars` (`product_sense`, `metrics`, `behavioral`, `leadership`), `max_episodes_per_run` (default `5`), `max_bookmarks_per_run` (default `30`), `include_wildcards_segment` (default `true`), and customize the `thinkers` roster.
- **`notebooklm`**: customize `audio_format` (`auto` | `deep_dive` | `brief` | `critique` | `debate`), `audio_length` (`auto` | `short` | `default` | `long`), `language`, fallback host `instructions`, `keep_notebook`, and `min_bookmarks_per_episode` / `max_bookmarks_per_episode`.
- **`podcast`**: feed `title`, `description`, `author`, `email`, `category`, optional `image_url` cover art, and `explicit` flag.
- **`publisher`**: `backend` (`local` or `s3`) and optional `s3_prefix`.
- **Schedule / Timezone**: edit the `cron` triggers and `ZoneInfo("America/Los_Angeles")` guard in [`.github/workflows/daily-podcast.yml`](.github/workflows/daily-podcast.yml).

---

## CLI Reference

| Command | Description |
| --- | --- |
| `podcast-gen init` | Create `config.yaml` and `.env` with a freshly generated `PODCAST_FEED_TOKEN` |
| `podcast-gen auth twitter` | Run X API v2 OAuth 2.0 PKCE browser login |
| `podcast-gen auth notebooklm` | Authenticate NotebookLM (`--master-token --account EMAIL` for CI, `--check` to verify) |
| `podcast-gen state pull \| push` | Sync `data/state.db` with your private R2/S3 state bucket |
| `podcast-gen sync` | Fetch new bookmarks from X (or `--source-file path.json`) |
| `podcast-gen generate` | Plan themes, compile digests, and generate episode(s) (`--dry-run`, `--with-planner`, `--no-plan`) |
| `podcast-gen publish` | Regenerate and publish `feed.xml` and `index.html` |
| `podcast-gen run` | Run `sync → enrich → plan themes → generate → publish` (pass `--sync-state` for stateless CI) |
| `podcast-gen serve` | Serve local `output/` over HTTP with byte-range seeking and directory listing disabled |
| `podcast-gen status` | Inspect pending bookmark queue, X auth state, and episode history |

---

## Project Structure

```text
├── AGENTS.md                      # Coding agent instructions (Codex / generic agents)
├── CLAUDE.md                      # Claude Code instructions
├── .agents/skills/
│   └── setup-podcast-generator/   # Discoverable AI agent setup skill
├── docs/
│   ├── AGENT_SETUP.md             # Browser-enabled + CLI-fallback agent setup playbook
│   ├── specs/                     # Product specs for every feature change
│   └── decisions/                 # Decision log (ADRs: choices, alternatives, rationale)
├── .github/workflows/
│   ├── ci.yml                     # Runs pytest on pushes and PRs
│   └── daily-podcast.yml          # Scheduled daily pipeline (5:47 AM PT)
├── scripts/
│   ├── bootstrap.sh               # Interactive one-time local + cloud setup script
│   └── push-github-secrets.sh     # Non-echoing GitHub Actions secret uploader
├── examples/
│   └── sample_bookmarks.json      # Sample bookmarks for offline dry runs
├── config.example.yaml            # Non-secret pipeline configuration template
├── .env.example                   # Environment variable / secrets template
├── src/podcast_generator/
│   ├── cli.py                     # Click CLI entrypoint (`podcast-gen`)
│   ├── config.py                  # YAML + .env configuration models
│   ├── models.py                  # Core Pydantic domain models
│   ├── pipeline.py                # End-to-end Sync -> Enrich -> Generate -> Publish orchestrator
│   ├── sources/                   # X API v2 OAuth/bookmarks client + JSON file source
│   ├── enrichment/                # Article text extraction (trafilatura) + digest compiler
│   ├── generators/                # NotebookLM Audio Overview generator
│   ├── delivery/                  # RSS 2.0 XML builder, local/S3 publishers, HTTP Range server
│   └── storage/                   # SQLite state store + private R2/S3 state sync
└── tests/                         # Unit and end-to-end pytest suite
```

---

## Security & Privacy

- **Secrets stay out of git**: `.env`, `config.yaml`, `data/`, `output/`, `*.db`, `storage_state.json`, and `master_token.json` are all in `.gitignore`.
- **Two-bucket isolation**: `state.db` (which contains X OAuth access/refresh tokens) is stored only in `S3_STATE_BUCKET` (private) and `S3StateSync` refuses to run if `S3_STATE_BUCKET == S3_BUCKET`.
- **Private RSS protection**: Feed files live under an unguessable `PODCAST_FEED_TOKEN` path, directory listing is disabled on the local server, and `<itunes:block>` / `<podcast:locked>` tags discourage directory indexing.
- **Public repository safety**: GitHub Actions Secrets are never exposed to visitors, forks, or pull requests from forks. Because workflow logs *are* public on public repositories, `daily-podcast.yml` suppresses NotebookLM account details on both refresh and check, and `podcast-gen` fully redacts private feed URLs and state bucket names in CI output (`<redacted in CI>`). If converting an existing private repo to public, delete prior workflow run logs first.

---

## Development & Testing

```bash
uv venv
uv pip install -e ".[dev]"
.venv/bin/pytest -v
```
