# Spec 002: Thematic PM Editorial Planner & Multi-Episode Splitting

- **Status:** Shipped
- **Date:** 2026-12-04
- **Related Decisions:** [ADR-002](../decisions/002-notebooklm-chat-for-theme-planning.md), [ADR-003](../decisions/003-dynamic-format-length-and-splitting.md), [ADR-004](../decisions/004-pm-thinkers-mental-model-lens.md)

## 1. Problem & Context
Listening to the first live episode surfaced clear product feedback:
1. **Disorganized flow:** Dumping up to 15 unrelated bookmarks chronologically into one flat Markdown file caused NotebookLM to meander superficially across unrelated topics.
2. **Generic framing instead of PM depth:** The listener is a Product Manager who cares about **core insights**, **what is surprising**, **customer behavior observations & product/UX decisions**, **how products are changing**, and developing sharper judgment across **product sense, metrics, behavioral psychology, and leadership**.
3. **One-size-fits-all format & pacing:** Every episode used the same hardcoded `deep_dive` + `default` length regardless of whether the material warranted a sharp `critique`, a `debate`, a `long` deep dive, or splitting into multiple focused episodes.

## 2. Goals & Non-Goals
- **Goals:**
  - Discover organic themes dynamically from what bookmark authors are actually saying each day (supporting both PM-relevant and non-PM themes without forcing artificial PM framing).
  - Split unrelated or rich themes into **1 to 5 focused podcast episodes** per run (`max_episodes_per_run: 5`), each with an editorial title and theme-grouped show notes.
  - Dynamically pick the best NotebookLM `audio_format` (`deep_dive`, `critique`, `debate`, `brief`) and `audio_length` (`long`, `default`, `short`) per episode — optimizing for **interestingness, learning, surprise, and fun**, never rushing rich material.
  - Pair PM-relevant themes with 1–2 curated world-class product thinkers (including Shreyas Doshi, Paul Graham, Ami Vora, Gibson Biddle, Nikhil Vora, Marty Cagan, Julie Zhuo, Brian Chesky, Elena Verna, Ron Kohavi, Casey Winters, Lenny Rachitsky, Rory Sutherland, Daniel Kahneman, Nir Eyal, BJ Fogg, Claire Hughes Johnson, Gokul Rajaram, and Ben Horowitz) and walk step-by-step through how their brain processes the signal (no shallow buzzword name-dropping).
  - Route standalone 1-off bookmarks into a brisk, fun **"Quick Signals & Wildcards"** closing segment.
  - Publish episodes incrementally as each finishes so partial failures never lose earlier episodes.
  - Start with NotebookLM's built-in chat (`client.chat.ask`) so zero new API keys are required, while keeping the planner protocol pluggable for future LLM backends.
- **Non-Goals:**
  - Holding orphan bookmarks back across multiple days before sweeping (deferred; closing wildcards segment keeps things snappy for now).
  - External Gemini/OpenAI API clustering backend in v2.0 (deferred until we evaluate NotebookLM chat planning quality over several real runs).

## 3. User Experience & Requirements
- **Zero extra setup:** Existing users get thematic clustering, multi-episode splitting, PM thinker walkthroughs, and dynamic format/length out of the box with no new secrets.
- **Configurable in `config.yaml` (`editorial` section):**
  - `enabled: true`, `persona: "Product Manager"`, `focus_pillars: [product_sense, metrics, behavioral, leadership]`
  - `max_episodes_per_run: 5`, `max_bookmarks_per_run: 30`, `include_wildcards_segment: true`
  - Customizable `thinkers` list (defaults to the 19-person roster).
  - `notebooklm.audio_format: auto` and `notebooklm.audio_length: auto` (still pinnable to any fixed format/length).
- **CLI inspection & escape hatches:**
  - `podcast-gen run --dry-run --with-planner` runs the live NotebookLM theme planner and writes `data/digests/plan-*.json` + per-episode themed digests without generating audio.
  - `--no-plan` bypasses theme planning for a single flat episode.
- **Show notes:** Grouped under `<h3>Theme N: ...</h3>` with thesis, thinker lenses, and clickable links to every source tweet/article, plus `<h3>Quick Signals & Wildcards</h3>`.

## 4. Architecture & Implementation Notes
- `src/podcast_generator/models.py` — Added `ThemeGroup`, `PlannedEpisode`, `EditorialPlan`, and per-episode override fields (`audio_format`, `audio_length`, `instructions`, `themes`) on `DigestDocument`.
- `src/podcast_generator/config.py` — Added `ThinkerProfile`, `default_pm_thinkers()`, `EditorialConfig`, and `auto` format/length support on `NotebookLMConfig`.
- `src/podcast_generator/enrichment/planner.py` — Added `EditorialPlanner` protocol, `NotebookLMEditorialPlanner` (temporary triage notebook deleted in `finally`), `extract_json_payload`, `reconcile_plan` (dedup, hallucinated-ID stripping, `max_episodes_per_run` cap leaving overflow pending, missing-ID wildcard sweep), and `build_fallback_plan`.
- `src/podcast_generator/enrichment/digest.py` — Added `build_episode_instructions` and `build_themed_digest`.
- `src/podcast_generator/generators/notebooklm.py` — Honors per-digest `audio_format`, `audio_length`, and `instructions`.
- `src/podcast_generator/pipeline.py` — Upgraded `PodcastPipeline` to `prepare_digests` + `generate_episodes` with incremental save + RSS publish per episode and partial-failure resilience.
- `.github/workflows/daily-podcast.yml` — Increased `timeout-minutes` from `25` → `90` to comfortably support up to 5 `long` episodes.

## 5. Decisions Made & Alternatives Considered

| Decision | Choice Made | Alternatives Considered | Why We Chose It | Decision Record |
| --- | --- | --- | --- | --- |
| Theme clustering engine | NotebookLM built-in chat (`client.chat.ask`) on a temp notebook, behind a pluggable `EditorialPlanner` protocol | Gemini API (`gemini-2.5-flash`) or OpenAI API immediately; local embeddings/k-means | Zero new API keys/secrets for users and fast iteration on prompt quality first; easy to add Gemini/OpenAI backend later if latency or JSON reliability warrants it | [ADR-002](../decisions/002-notebooklm-chat-for-theme-planning.md) |
| Episode splitting & format/length | Dynamic per-episode format (`auto`) and length (`auto`, biased to `long`), up to 5 episodes/run, incremental RSS publish | Always 1 daily episode; fixed `deep_dive`/`default`; hold orphans for 5–7 days | Gives each rich theme the depth it deserves without diluting unrelated topics; incremental publish protects against NotebookLM daily rate limits | [ADR-003](../decisions/003-dynamic-format-length-and-splitting.md) |
| Editorial lens & thinkers | Walk step-by-step through 1–2 matched product thinkers' mental models on PM themes; keep non-PM themes authentic; closing wildcards segment | Generic PM prompt without named thinkers; force PM angle onto every non-PM bookmark | Listening to how top product minds reason compounds PM judgment over months, while keeping non-PM topics genuinely fun and natural | [ADR-004](../decisions/004-pm-thinkers-mental-model-lens.md) |

## 6. Verification & Iteration Plan
- Added 7 new unit/E2E tests in `tests/test_editorial_planner.py` and `tests/test_notebooklm_generator.py` (24/24 tests passing).
- After listening to 3–5 live episodes over the next few days, evaluate:
  1. Theme splitting granularity (too many short episodes vs. too broad)
  2. Depth and authenticity of the Product Thinker reasoning walkthroughs
  3. NotebookLM chat JSON reliability vs. whether adding an optional `GEMINI_API_KEY` planner backend is worthwhile
