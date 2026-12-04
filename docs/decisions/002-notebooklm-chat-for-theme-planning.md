# ADR-002: Use NotebookLM Chat for Theme Clustering & Episode Planning

- **Status:** Accepted
- **Date:** 2026-12-04
- **Related Spec:** [Spec 002](../specs/002-thematic-pm-editorial-planner.md)

## Context
Raw chronological bookmark dumps produced meandering, poorly organized podcasts. We needed an LLM planning step before Audio Overview generation to discover natural themes across pending bookmarks, decide how to split them into 1–5 episodes, and pick the best NotebookLM format, length, and product thinkers per episode.

## Decision
Start with **NotebookLM's built-in chat (`client.chat.ask`)** on a temporary triage notebook (auto-deleted in `finally`), behind a pluggable `EditorialPlanner` protocol — with strict Python JSON extraction (`extract_json_payload`), validation/deduplication (`reconcile_plan`), and graceful single-episode fallback (`build_fallback_plan`).

## Alternatives Considered
1. **Call Gemini API (`gemini-2.5-flash`) or OpenAI API directly for clustering** — Faster (~2s) with native JSON schema enforcement, but requires every user to provision and manage an additional API key and GitHub Secret.
2. **Local embeddings + k-means / HDBSCAN clustering** — Zero external API calls, but adds heavy ML dependencies, still needs an LLM to write crisp editorial titles/theses and select thinkers/formats, and struggles on small batches (5–15 bookmarks).
3. **Skip pre-clustering and rely purely on a better NotebookLM Audio Overview prompt** — Keeps single-notebook simplicity, but cannot split unrelated domains into multiple separate episodes or pick different NotebookLM formats (`critique` vs `debate` vs `deep_dive`) per topic.

## Why We Chose This
Using NotebookLM chat lets us ship theme clustering, multi-episode splitting, and dynamic format selection immediately with **zero new API keys or setup friction** for existing and new users. Putting it behind an `EditorialPlanner` protocol keeps adding an optional Gemini/OpenAI backend trivial later.

## Consequences & Revisit Triggers
- Adds ~10–15 seconds per run to create, query, and delete the temporary triage notebook.
- Relies on NotebookLM chat returning parseable JSON (mitigated by fenced/substring JSON extraction and automatic fallback to a single cohesive episode).
- **Revisit trigger:** If after several live runs NotebookLM chat frequently falls back due to malformed JSON, produces noticeably weaker theme clusters than `gemini-2.5-flash`, or hits notebook rate limits, add an optional `GeminiEditorialPlanner` activated when `GEMINI_API_KEY` is set.
