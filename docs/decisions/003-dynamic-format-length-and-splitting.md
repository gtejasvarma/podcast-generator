# ADR-003: Dynamic Format/Length Selection, Up to 5 Episodes/Run & Incremental Publishing

- **Status:** Accepted
- **Date:** 2026-12-04
- **Related Spec:** [Spec 002](../specs/002-thematic-pm-editorial-planner.md)

## Context
A single daily batch of bookmarks often mixes very different topics (e.g., consumer UX psychology, metrics/growth pitfalls, leadership essays, and non-PM science/hardware). Hardcoding a single `deep_dive` (`default` length) episode forced unrelated topics together and rushed rich material.

## Decision
1. Default `notebooklm.audio_format` and `notebooklm.audio_length` to **`auto`**, allowing the editorial planner to choose per episode:
   - `deep_dive` for rich synthesis & behavioral/systems thinking
   - `critique` for product/UX/strategy teardowns & metric traps
   - `debate` for contrarian takes & genuine trade-offs
   - `brief` for light standalone signals / wildcards
   - Length biased toward **`long`** so dense topics get full room to breathe (30–60 min if the material warrants it).
2. Allow splitting up to **`max_episodes_per_run: 5`** episodes per run (evaluating up to `max_bookmarks_per_run: 30` pending bookmarks), bumping GitHub Actions `timeout-minutes` from `25` to `90`.
3. **Save and publish incrementally after each episode finishes** so partial failures (e.g., NotebookLM daily generation quotas on episode 4) leave earlier episodes live in the RSS feed and later episodes' bookmarks safely `pending` for the next run.
4. Sweep standalone 1-off bookmarks into a closing **"Quick Signals & Wildcards"** segment on the final episode rather than dropping them.

## Alternatives Considered
1. **Always produce 1 flagship episode per day** — Simpler runtime, but forces unrelated topics into one episode and prevents matching NotebookLM's `critique` / `debate` formats to specific themes.
2. **Hold orphan 1-off bookmarks in `pending` for 5–7 days waiting for related bookmarks** — Could build deeper themes over a week, but adds aging state logic and delays hearing timely bookmarks.
3. **Publish RSS only after all N episodes succeed** — Risky: a single NotebookLM timeout on episode #4 would discard episodes #1–#3 from the feed.

## Why We Chose This
Optimizes directly for listener delight: every episode feels cohesive, uses the right conversational format, gives rich ideas full depth, and never loses completed episodes if NotebookLM rate-limits mid-batch.

## Consequences & Revisit Triggers
- Multi-episode `long` runs take longer in GitHub Actions (covered by `timeout-minutes: 90` and unlimited free public-repo minutes).
- **Revisit trigger:** If after a few days of listening the planner splits too aggressively (producing too many thin episodes) or hits NotebookLM's daily audio quota regularly, tighten the splitting heuristic in `build_planning_prompt` or lower `max_episodes_per_run`.
