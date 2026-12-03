# AI Agent Setup Playbook (`podcast-generator`)

This guide is written for AI coding agents (**Claude Code**, **Codex**, **Cursor**, **Antigravity**, etc.) helping a user set up `podcast-generator` end-to-end.

If you have **browser automation / Computer Use / Playwright / Chrome MCP tools**, take action directly in the web dashboards (X Developer Console, Cloudflare R2, GitHub) to configure settings and extract the required IDs/URLs — pausing **only** for human-only checkpoints (login, 2FA, CAPTCHA, billing/credits). If you do **not** have browser control, follow the **CLI-Only Fallback** noted in each phase.

---

## Non-Negotiable Security & Human-Handoff Rules

1. **Never print secrets into chat or terminal stdout**:
   - Secrets include `X_CLIENT_SECRET`, `S3_SECRET_ACCESS_KEY`, `PODCAST_FEED_TOKEN`, `master_token.json`, `storage_state.json`, and `state.db` contents.
   - Write values directly to `.env` (and run `chmod 600 .env`) and upload GitHub Secrets via `./scripts/push-github-secrets.sh` so secret values never pass through chat logs.
2. **Never commit secrets or local state**:
   - Never stage or commit `.env`, `config.yaml`, `data/`, `output/`, `*.db`, `storage_state.json`, or `master_token.json`.
3. **Always pause for human-only screens**:
   - **Never** bypass CAPTCHAs, anti-bot challenges, 2FA/passkeys, password prompts, or payment/billing screens. Pause, explain clearly which tab/screen needs attention, and resume once the user confirms they have signed in or approved.
4. **Enforce two-bucket isolation on Cloudflare R2 / S3**:
   - `S3_BUCKET` (public podcast feed) and `S3_STATE_BUCKET` (private `state.db` with X OAuth tokens) **must be two different buckets**.
   - Confirm `S3_STATE_BUCKET` has **Public Access = OFF** before pushing `state.db`.

---

## Phase 0 — Pre-Flight Check & User Preferences

Before touching any dashboard, run a quick local check and ask the user **3 concise questions** in a single message:

1. **Check local tooling**:
   ```bash
   python3 --version
   command -v uv gh git || true
   git remote -v || true
   ```
   Also check whether `.env`, `config.yaml`, or `data/state.db` already exist so you don't overwrite working credentials.
2. **Detect your own capabilities**:
   - Do you have browser-control tools (e.g., Chrome MCP, Playwright MCP, Computer Use, browser subagent)? If yes, tell the user you will automate the X Developer Console and Cloudflare R2 UI steps directly and only pause when login/2FA/billing is needed.
3. **Ask the user**:
   - **Deployment mode**: Local-only runs, or automated daily cloud runs (GitHub Actions + Cloudflare R2 — free tier)?
   - **Schedule & timezone** *(if daily cloud)*: Keep the default **5:47 AM Pacific Time** or customize the time/timezone?
   - **Podcast preferences**: Podcast title, Audio Overview style (`deep_dive`, `brief`, `critique`, or `debate`), and Google account email for NotebookLM.

---

## Phase 1 — Local Environment & Project Scaffold

Run locally in the repository root:

```bash
if command -v uv >/dev/null 2>&1; then
  uv venv --allow-existing
  uv pip install -e ".[browser,s3,dev]"
else
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -e ".[browser,s3,dev]"
fi
.venv/bin/playwright install chromium
.venv/bin/podcast-gen init
chmod 600 .env
```

Apply any user preferences from Phase 0 to `config.yaml` (e.g., `podcast.title`, `notebooklm.audio_format`, `notebooklm.audio_length`, `notebooklm.instructions`) and verify offline setup with:

```bash
.venv/bin/pytest -q
```

---

## Phase 2 — X (Twitter) Developer Portal (OAuth 2.0 App)

Goal: Obtain `X_CLIENT_ID` (and `X_CLIENT_SECRET` if using a Confidential/Web App) and configure the OAuth 2.0 callback URI.

### With Browser Control
1. Navigate to `https://developer.x.com/en/portal/dashboard`.
2. If not signed in (or if a CAPTCHA/2FA/billing prompt appears), **pause and ask the user** to sign in and confirm their account has pay-per-use API credits enabled (reading personal bookmarks costs fractions of a cent per run).
3. Select the user's existing App (or create a new Project + App named `podcast-generator`).
4. Open **App Settings → User authentication settings** (click **Set up** or **Edit**):
   - **App permissions**: Read
   - **Type of App**: `Native App` (Public client — recommended, no client secret needed) or `Web App, Automated App or Bot` (Confidential client)
   - **Callback URI / Redirect URL**: `http://127.0.0.1:8765/callback`
   - **Website URL**: the user's GitHub repo URL (or `https://github.com`)
   - Click **Save**.
5. Open **Keys and tokens → OAuth 2.0 Client ID and Client Secret**:
   - Copy **Client ID** (and **Client Secret** if Confidential; click **Regenerate** only if needed and with user confirmation).
6. Write `X_CLIENT_ID` (and `X_CLIENT_SECRET` if applicable) directly into `.env` without echoing the secret value to stdout/chat.

### CLI-Only Fallback (No Browser Control)
Give the user the exact 4 settings above (`http://127.0.0.1:8765/callback`, `Native App`, Read permissions) and ask them to paste `X_CLIENT_ID` (and optional `X_CLIENT_SECRET`) into `.env` themselves.

---

## Phase 3 — Cloudflare R2 Storage *(Cloud Daily Mode Only)*

Skip this phase if the user chose Local-Only mode.

Goal: Create **two separate buckets** (`podcast-feed` public, `podcast-state` private), enable the public `r2.dev` URL on `podcast-feed` only, and create a scoped R2 API Token.

### With Browser Control
1. Navigate to `https://dash.cloudflare.com/?to=/:account/r2/overview`.
2. If Cloudflare requests login, 2FA, Turnstile/CAPTCHA, or R2 activation (zero-dollar card verification for the 10 GB free tier), **pause and ask the user** to complete that step.
3. **Create Bucket 1 (Public Feed)**:
   - Click **Create bucket** → name it `podcast-feed` (or a unique suffix if taken) → click **Create bucket**.
   - Open `podcast-feed` → **Settings → Public Development URL (`r2.dev`)** → click **Enable** (or configure a custom domain if the user prefers).
   - Copy the resulting base URL (e.g. `https://pub-xxxxxxxxxxxxxxxx.r2.dev`) → save as `PODCAST_BASE_URL` in `.env` and set `S3_BUCKET=podcast-feed`.
4. **Create Bucket 2 (Private State)**:
   - Return to R2 Overview → click **Create bucket** → name it `podcast-state` → click **Create bucket**.
   - Verify in **Settings** that **Public Development URL** and **Custom Domains** are both **Disabled / OFF**.
   - Save `S3_STATE_BUCKET=podcast-state` in `.env`.
5. **Create Scoped R2 API Token**:
   - Open **R2 Overview → Manage R2 API Tokens → Create API Token**.
   - Token name: `podcast-generator`
   - Permissions: **Object Read & Write**
   - Specify bucket(s): select **Apply to specific buckets only** → choose both `podcast-feed` and `podcast-state`.
   - Click **Create API Token**.
   - From the one-time credentials screen, copy:
     - **Access Key ID** → `S3_ACCESS_KEY_ID` in `.env`
     - **Secret Access Key** → `S3_SECRET_ACCESS_KEY` in `.env`
     - **Jurisdiction-specific S3 endpoint** (`https://<account_id>.r2.cloudflarestorage.com`) → `S3_ENDPOINT_URL` in `.env`
   - Set `PUBLISHER_BACKEND=s3` and `S3_REGION=auto` in `.env`.
   - Never print `S3_SECRET_ACCESS_KEY` to chat.

### CLI-Only Fallback (No Browser Control)
Walk the user through creating the two buckets and the scoped R2 API Token in the Cloudflare Dashboard, then ask them to populate `PODCAST_BASE_URL`, `S3_BUCKET`, `S3_STATE_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, and `S3_SECRET_ACCESS_KEY` in `.env` (or run `./scripts/bootstrap.sh`).

---

## Phase 4 — Authenticate X OAuth & NotebookLM

### 4a. X (Twitter) OAuth 2.0 PKCE Login
1. Start the local callback listener:
   - **With Browser Control**: run `.venv/bin/podcast-gen auth twitter --no-browser` in the background, capture the printed `https://x.com/i/oauth2/authorize?...` URL, open it in the controlled browser, pause if X asks for login/2FA, and click **Authorize app** (with user confirmation). The callback hits `http://127.0.0.1:8765/callback` automatically and saves tokens to `data/state.db`.
   - **Without Browser Control**: run `.venv/bin/podcast-gen auth twitter` and ask the user to click **Authorize app** in their browser.
2. *(Cloud Daily Mode)* Push the initial authenticated database to the **private** R2 bucket:
   ```bash
   .venv/bin/podcast-gen state push
   ```

### 4b. NotebookLM Authentication
- **Local-Only Mode**:
  ```bash
  .venv/bin/podcast-gen auth notebooklm
  ```
- **Cloud Daily Mode** (durable master token for unattended GitHub Actions):
  ```bash
  .venv/bin/podcast-gen auth notebooklm --master-token --account "<user-google-email>"
  ```
- **Human handoff**: Google login / 2FA / passkeys require the user to sign in interactively in the opened browser window. Pause and ask the user to complete Google sign-in; once the command exits cleanly, verify with:
  ```bash
  .venv/bin/podcast-gen auth notebooklm --check
  ```

---

## Phase 5 — Configure GitHub Actions Secrets & Verify End-to-End

### Cloud Daily Mode
1. **Customize schedule** *(if the user requested a different time/timezone in Phase 0)*:
   - Edit the `cron` entries and `ZoneInfo(...)` guard in `.github/workflows/daily-podcast.yml`, commit, and push.
2. **Upload all GitHub Repository Secrets safely**:
   - **Preferred (CLI — zero secret exposure)**:
     ```bash
     ./scripts/push-github-secrets.sh
     ```
     This validates all values, confirms `S3_BUCKET != S3_STATE_BUCKET`, and uploads all 9–10 secrets (`X_CLIENT_ID`, optional `X_CLIENT_SECRET`, `NOTEBOOKLM_MASTER_TOKEN_JSON`, `PODCAST_BASE_URL`, `PODCAST_FEED_TOKEN`, `S3_BUCKET`, `S3_STATE_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`) via `gh secret set` without printing any values.
   - **Browser Control Fallback (if `gh` is not installed/authenticated)**:
     Navigate to `https://github.com/<owner>/<repo>/settings/secrets/actions`, click **New repository secret** for each key listed in `README.md`, and enter values read from `.env` and `~/.notebooklm/profiles/default/master_token.json` without printing them in chat.
3. **Trigger and verify a live workflow run**:
   ```bash
   gh workflow run daily-podcast.yml
   ```
   (Or trigger via browser under **Actions → Daily Commute Podcast → Run workflow**.) Wait for the run to complete and confirm `conclusion == "success"`.
4. **Proceed to Phase 6** to give the user clear instructions for adding the podcast to their favorite player.

### Local-Only Mode
1. Run an end-to-end test:
   ```bash
   .venv/bin/podcast-gen run
   ```
2. Show the user how to start the local server (`podcast-gen serve`) and inspect status (`podcast-gen status`), then proceed to **Phase 6**.

---

## Phase 6 — Subscribe in Your Favorite Podcast Player

Once setup and the first test run succeed, **always present clear, copy-pasteable subscribe instructions** to the user:

1. **Tell the user how to get their private RSS URL locally** (remember: do **not** echo the real `PODCAST_FEED_TOKEN` into shared/public chat logs):
   ```bash
   .venv/bin/podcast-gen status
   ```
   Copy the printed **Feed URL** (`https://<PODCAST_BASE_URL>/feeds/<PODCAST_FEED_TOKEN>/feed.xml`).
   *(Tip: In Cloud mode, you can also open `https://<PODCAST_BASE_URL>/feeds/<PODCAST_FEED_TOKEN>/index.html` in any browser to listen immediately and copy the RSS link straight from your phone.)*

2. **Share the exact steps for major podcast players**:
   - **Apple Podcasts (iPhone / iPad)**: Open **Apple Podcasts** → tap **Library** → tap **`⋯`** (top-right) → **Follow a Show by URL…** → paste the private RSS URL → tap **Follow**.
   - **Apple Podcasts (Mac)**: Open **Apple Podcasts** → menu bar **File → Follow a Show by URL…** (`⇧⌘U`) → paste the URL → click **Follow**.
   - **Pocket Casts (iOS / Android / Web)**: Tap **Discover** (magnifying glass) → paste the private RSS URL into the search bar → press **Search** → open the show → tap **Subscribe**.
   - **Overcast (iOS)**: Tap **`+`** (top-right) → **Add URL** → paste the private RSS URL → tap **Add**.
   - **YouTube Music (iOS / Android / Web)**: Open **Library → Podcasts → Add podcast → Add a podcast by RSS feed** → paste the private RSS URL → **Add**.
   - **AntennaPod (Android)**: Tap **`+ Add Podcast`** → **Add Podcast by RSS Address** → paste the URL → **Confirm** → **Subscribe**.
   - **Castro (iOS)**: Tap **Discover** → paste the private RSS URL into search → select the feed → **Subscribe**.
   - **Any Web Browser**: Open `https://<PODCAST_BASE_URL>/feeds/<PODCAST_FEED_TOKEN>/index.html` for an instant web player + full show notes.
   - **Note on Spotify**: Spotify does not support subscribing to arbitrary private RSS URLs. Recommend one of the apps above (or the built-in web player) instead.

---

## Quick Verification Checklist Before Finishing

- [ ] `.venv/bin/pytest -q` passes
- [ ] `git status` shows no untracked or staged `.env`, `config.yaml`, `data/`, `output/`, or `*.json` token files
- [ ] `S3_BUCKET != S3_STATE_BUCKET` and `S3_STATE_BUCKET` has public access disabled *(Cloud mode)*
- [ ] X OAuth token is valid (`podcast-gen status`) and pushed to private R2 state bucket *(Cloud mode)*
- [ ] NotebookLM auth check passes (`podcast-gen auth notebooklm --check`)
- [ ] First live run succeeded and the user received clear app-by-app subscribe instructions for their podcast player
