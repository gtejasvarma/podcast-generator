# Product Specs (`docs/specs/`)

Every product or feature change in `podcast-generator` gets a numbered spec in this folder before or alongside implementation.

Each spec documents:
- **Problem & User Feedback** — What triggered the change
- **Goals & Non-Goals** — Explicit scope boundaries
- **User Experience & Behavior** — How it works from the listener/operator's perspective
- **Technical Design** — Modules, config, and data flow
- **Decisions Made** — Key trade-offs, alternatives considered, why we chose X, and links to full records in [`docs/decisions/`](../decisions/README.md)
- **Verification & Iteration Plan** — How we validate and tune it

## Spec Index

| ID | Spec | Status | Date | Related Decisions |
| --- | --- | --- | --- | --- |
| `001` | [X Bookmarks to Private NotebookLM Podcast Pipeline](001-x-bookmarks-to-private-podcast.md) | Shipped | 2026-12-03 | [ADR-001](../decisions/001-two-bucket-r2-and-private-rss.md) |
| `002` | [Thematic PM Editorial Planner & Multi-Episode Splitting](002-thematic-pm-editorial-planner.md) | Shipped | 2026-12-04 | [ADR-002](../decisions/002-notebooklm-chat-for-theme-planning.md), [ADR-003](../decisions/003-dynamic-format-length-and-splitting.md), [ADR-004](../decisions/004-pm-thinkers-mental-model-lens.md) |

---

## Spec Template

Save new specs as `docs/specs/NNN-<short-slug>.md`:

```markdown
# Spec NNN: <Title>

- **Status:** Draft | In Progress | Shipped
- **Date:** YYYY-MM-DD
- **Related Decisions:** [ADR-NNN](../decisions/NNN-slug.md)

## 1. Problem & Context
What user problem or listening feedback motivated this change?

## 2. Goals & Non-Goals
- **Goals:** ...
- **Non-Goals:** ...

## 3. User Experience & Requirements
Describe the end-to-end behavior, configuration surface, and expected output.

## 4. Architecture & Implementation Notes
Modules touched, data model changes, failure handling.

## 5. Decisions Made & Alternatives Considered
| Decision | Choice Made | Alternatives Considered | Why We Chose It | Decision Record |
| --- | --- | --- | --- | --- |
| ... | ... | ... | ... | [ADR-NNN](../decisions/NNN-slug.md) |

## 6. Verification & Iteration Plan
Tests, dry-run validation, and what signals to evaluate after real usage.
```
