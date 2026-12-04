# ADR-004: Product Thinkers Mental-Model Lens & Authentic Non-PM Handling

- **Status:** Accepted
- **Date:** 2026-12-04
- **Related Spec:** [Spec 002](../specs/002-thematic-pm-editorial-planner.md)

## Context
The listener is a Product Manager who wants daily episodes to sharpen **product sense, metrics, behavioral psychology, and leadership** over months of listening — specifically by noticing real customer behavior, dissecting product/UX decisions, and learning *how* world-class product thinkers internalize signals — while still enjoying occasional non-PM bookmarks naturally.

## Decision
1. Add a configurable `editorial` section in `config.yaml` with `persona: "Product Manager"`, `focus_pillars: [product_sense, metrics, behavioral, leadership]`, and a curated 19-person **thinker roster** (including Shreyas Doshi, Paul Graham, Ami Vora, Gibson Biddle, Nikhil Vora, Marty Cagan, Julie Zhuo, Brian Chesky, Elena Verna, Ron Kohavi, Casey Winters, Lenny Rachitsky, Rory Sutherland, Daniel Kahneman, Nir Eyal, BJ Fogg, Claire Hughes Johnson, Gokul Rajaram, and Ben Horowitz).
2. For every **PM-relevant theme**, the planner selects 1–2 matched thinkers and `build_episode_instructions` coaches NotebookLM hosts to:
   - Synthesize the core insight and what's surprising
   - Dissect observed customer behavior and concrete product/UX decisions
   - Walk step-by-step through how those thinkers' brains process the signal (what catches their eye first, what naive take they push back on, what second-order question they ask) — explicitly prohibiting shallow buzzword name-dropping.
3. For **non-PM themes** (`is_pm_relevant: false`), leave `featured_thinkers` empty and instruct NotebookLM to explore the topic authentically on its own terms (core insight, surprise, first-principles mental models, why it's fascinating).

## Alternatives Considered
1. **Generic PM prompt without named thinkers** — Safer stylistically, but misses the compounding mental-model apprenticeship of hearing how distinct great product minds reason about real signals.
2. **Force a PM takeaway on every bookmark regardless of topic** — Feels contrived and boring on pure science, hardware, or cultural bookmarks.
3. **Hardcode the PM persona with no `config.yaml` overrides** — Works for one user, but less useful for engineers, founders, or investors using the public repo.

## Why We Chose This
Delivers a uniquely valuable, fun PM learning format out of the box, respects non-PM curiosity without forced framing, and stays 100% customizable via `config.yaml` for any public user's persona and favorite thinkers.

## Consequences & Revisit Triggers
- Host quality depends on NotebookLM genuinely demonstrating reasoning rather than reciting thinker bios — explicitly guarded in `build_episode_instructions`, and easy to iterate on after listening to a few episodes.
- **Revisit trigger:** Tune thinker descriptions or swap roster members in `config.yaml` / `default_pm_thinkers()` based on which thinker segments feel sharpest vs. repetitive after 1–2 weeks of listening.
