# AFFTOOL PRODUCT ROADMAP

Phases from Master Directive 015. Status reflects TESTED evidence only.

| Phase | Scope | Status | Evidence |
|---|---|---|---|
| 0 | Repository audit | DONE | 88 routes inventoried, gaps identified |
| 1 | Finance/data integrity + Muse removal | DONE | Directive 014 (`d4e2f3e`), 106 tests |
| 2 | Market & Product Intelligence | PARTIAL | Hunter V2 + scoring exist; trend per-window exists |
| 3 | Customer Intelligence | PARTIAL | Reviews + evidence levels + privacy exist |
| 4 | Content Production Engine | PARTIAL | Content Intelligence + drafts exist; versioning/export pending |
| 5 | Viral Intelligence | MVP DONE | `viral_references` + observed-vs-hypothesis analysis |
| 6 | Affiliate Operations & Calendar | PARTIAL | Links/campaigns/content CRUD; day/week/month calendar view pending |
| 7 | Performance & Attribution | DONE | Snapshot inherit, metrics, funnel diagnosis, ledger split |
| 8 | AI Business Operator | MVP DONE | Daily plan + weekly review (code-first, AI optional) |
| 9 | Full E2E & Business Acceptance | BLOCKED | Browser E2E needs a real browser environment |

## Deliberately deferred
- Content versioning / asset management (Phase 4) - needs media storage design.
- Calendar day/week/month grid view (Phase 6) - data supports it; UI pending.
- Browser E2E - no browser environment available here (documented, not faked).
- Gemini live - gateway returns HTTP 400 for `gemini-4-carbon` (unchanged model/key).
