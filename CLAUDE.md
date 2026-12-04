# Claude Code Instructions (`podcast-generator`)

Read and follow [`AGENTS.md`](AGENTS.md) for repository conventions and security invariants.

When the user asks you to **set up, configure, bootstrap, or deploy** `podcast-generator`, execute the step-by-step workflow in **[`docs/AGENT_SETUP.md`](docs/AGENT_SETUP.md)**:

- If you have browser control tools (e.g., Claude in Chrome / Playwright MCP / Computer Use), proactively navigate the X Developer Console and Cloudflare R2 Dashboard to configure OAuth 2.0, create the public + private R2 buckets, mint a scoped R2 API token, and write values directly to `.env` — pausing only for sign-in, 2FA, CAPTCHA, or billing screens.
- Use `./scripts/push-github-secrets.sh` to upload all GitHub Actions Secrets without echoing any secret values into tool output or conversation context.
- Verify everything with `.venv/bin/pytest -v` and a test workflow run before finishing.

For every **product or feature change**, always:
- Write or update a numbered spec in [`docs/specs/`](docs/specs/README.md) (including decisions made, alternatives considered, and why we chose X).
- Record key trade-offs in [`docs/decisions/`](docs/decisions/README.md) and keep both README indexes up to date.
