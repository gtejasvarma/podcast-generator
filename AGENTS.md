# Agent Instructions (`podcast-generator`)

## Guided Setup (Claude Code / Codex / Browser-Capable Agents)

When a user asks to **set up, configure, bootstrap, or deploy** this repository, follow **[`docs/AGENT_SETUP.md`](docs/AGENT_SETUP.md)** step by step.

- **If you have browser automation tools** (Playwright MCP, Chrome MCP, Computer Use, etc.), take action directly in the X Developer Console (`developer.x.com`) and Cloudflare R2 Dashboard (`dash.cloudflare.com`) to configure OAuth 2.0, create the public feed + private state buckets, create the scoped R2 API token, and populate `.env`.
- **Always pause for human handoff** on login screens, 2FA/passkeys, CAPTCHAs, and billing/credit confirmations.
- **Never echo secrets** into chat or terminal output. Write credentials directly to `.env` (`chmod 600 .env`) and upload GitHub Actions Secrets via `./scripts/push-github-secrets.sh`.
- **Never commit** `.env`, `config.yaml`, `data/`, `output/`, `*.db`, `storage_state.json`, or `master_token.json`.

## Product Changes: Specs & Decision Log (Required)

For **every product or feature change** made in this repository:

1. **Write or update a spec** in [`docs/specs/`](docs/specs/README.md) (`docs/specs/NNN-<slug>.md`) using the template in `docs/specs/README.md`:
   - Clearly capture problem/feedback, goals/non-goals, user experience, technical design, and a **Decisions Made & Alternatives Considered** table explaining what we chose, what alternatives we considered, and why we chose X.
   - Update the Spec Index in `docs/specs/README.md`.
2. **Maintain the decision log** in [`docs/decisions/`](docs/decisions/README.md) (`docs/decisions/NNN-<slug>.md`) for every meaningful product, editorial, security, or architecture trade-off:
   - Document context, decision, alternatives considered, rationale ("why we chose X"), and revisit triggers.
   - Link each decision record from its parent spec and update the Decision Index in `docs/decisions/README.md`.

## Repository Overview

- Package source: `src/podcast_generator/` (CLI entrypoint: `podcast-gen` → `podcast_generator.cli:cli`)
- Specs & decisions: `docs/specs/` and `docs/decisions/`
- Tests: `.venv/bin/pytest -v`
- Local bootstrap script: `./scripts/bootstrap.sh`
- Non-echoing GitHub secret uploader: `./scripts/push-github-secrets.sh`
- Daily workflow: `.github/workflows/daily-podcast.yml` (hardened to redact private feed URLs, bucket names, and NotebookLM account metadata in CI logs)

## Security Invariants

1. `S3_BUCKET` (public podcast feed) and `S3_STATE_BUCKET` (private `state.db` containing X OAuth refresh tokens) must remain separate buckets.
2. In CI (`GITHUB_ACTIONS=true` or `CI=true`), never log `PODCAST_BASE_URL`, `PODCAST_FEED_TOKEN`, `S3_STATE_BUCKET`, or Google account email addresses.
