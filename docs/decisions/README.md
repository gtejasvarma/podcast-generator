# Decision Log (`docs/decisions/`)

This folder tracks meaningful product, editorial, security, and architecture decisions made while building `podcast-generator`.

Each decision record captures **what we decided**, **what alternatives we considered**, **why we chose option X**, and **what would trigger revisiting the decision**.

## Decision Index

| ID | Decision | Status | Date | Related Spec |
| --- | --- | --- | --- | --- |
| `001` | [Two-Bucket Cloudflare R2 Architecture & Unlisted Private RSS](001-two-bucket-r2-and-private-rss.md) | Accepted | 2026-12-03 | [Spec 001](../specs/001-x-bookmarks-to-private-podcast.md) |
| `002` | [Use NotebookLM Chat for Theme Clustering & Episode Planning](002-notebooklm-chat-for-theme-planning.md) | Accepted | 2026-12-04 | [Spec 002](../specs/002-thematic-pm-editorial-planner.md) |
| `003` | [Dynamic Format/Length Selection, Up to 5 Episodes/Run & Incremental Publishing](003-dynamic-format-length-and-splitting.md) | Accepted | 2026-12-04 | [Spec 002](../specs/002-thematic-pm-editorial-planner.md) |
| `004` | [Product Thinkers Mental-Model Lens & Authentic Non-PM Handling](004-pm-thinkers-mental-model-lens.md) | Accepted | 2026-12-04 | [Spec 002](../specs/002-thematic-pm-editorial-planner.md) |

---

## Decision Record Template

Save new decisions as `docs/decisions/NNN-<short-slug>.md`:

```markdown
# ADR-NNN: <Short Decision Title>

- **Status:** Proposed | Accepted | Superseded
- **Date:** YYYY-MM-DD
- **Related Spec:** [Spec NNN](../specs/NNN-slug.md)

## Context
What problem, constraint, or trade-off forced a decision?

## Decision
State clearly what we chose to do.

## Alternatives Considered
1. **Option A**: ... (pros / cons)
2. **Option B**: ... (pros / cons)

## Why We Chose This
Concrete rationale linking back to user goals, reliability, cost, or simplicity.

## Consequences & Revisit Triggers
Trade-offs accepted and what real-world evidence would make us revisit this choice.
```
