# AFFtool 2.0 — Gate A capability and performance baseline

Commit: `de3e12f` · Branch: `directive-018` · Date: 2026-12-13

## Scope

Gate A audited the real app before redesign. No paid AI calls were made. The prototype
`AFFtool_2_0_prototype.html` is a design reference only; no demo data or mock actions were
copied into production.

## Measured environment

- CPU: 11th Gen Intel Core i5-1135G7 @ 2.40GHz, 4 cores / 8 logical processors
- RAM: 8 GB
- GPU / display: Intel Iris Xe Graphics, 1920×1080
- Browser probe: Edge Chromium via Playwright, local throwaway SQLite
- Unit baseline: `py -3 -m pytest -q` → 258 passed
- E2E baseline: `npx playwright test --workers=1 --reporter=line` → 40 passed
- Local dataset: 1 product, 0 reviews, 1 conversation, 2 messages, 21 usage rows,
  0 drafts, 0 content items, 0 verified performance rows

## Performance baseline (before redesign)

Measured with `scripts/perf_probe.js`, navigation wait = `window.current` transition,
API = direct `/api/dashboard?period=week` fetch. `aiChatCalls=0` at every viewport.

| Viewport | First paint | Nav p50 | Nav p95 | Nav max | Dashboard API |
|---|---:|---:|---:|---:|---:|
| 1280×720 | 86 ms | 175 ms | 323 ms | 323 ms | 23 ms |
| 1366×768 | 90 ms | 68 ms | 234 ms | 234 ms | 38 ms |
| 1920×1080 | 79 ms | 62 ms | 210 ms | 210 ms | 20 ms |

No horizontal overflow was reported at these viewports in the probe. Cold startup and
125%/150% DPI scaling still need dedicated desktop measurement.

## Capability mapping (existing backend, no new AI core)

| Product area | Real endpoint/service | UI status before redesign |
|---|---|---|
| Overview | `/api/dashboard`, `/api/research/summary`, `/api/tasks` | Existing cards; needs action-first layout |
| Research | `/api/research/local-report`, `/api/research/workflow`, `/api/hunter` | Existing but split across views; one-goal entry needed |
| Products | `/api/products`, `/api/products/<id>/*`, `/api/watchlist`, `/api/products/compare` | Existing search/history/profit/compare; needs canonical profile and bulk clarity |
| Content | `/api/content-drafts`, `/api/products/<id>/content-drafts`, `/api/calendar`, `/api/content-items/*` | Existing draft/version/calendar; needs research-to-draft flow |
| Performance | `/api/commissions`, `/api/costs`, `/api/content-items/<id>/performance`, `/api/finance/export.csv` | Existing verification rules; needs unified funnel/trend/breakdown |
| AI Workspace | `/api/ai/conversations`, `/api/ai/chat`, `/api/ai/tasks/*`, `/api/ai/saved-results` | Single pipeline preserved; needs visual refinement |
| Companion | Same AI endpoints, current entity refs | Open/close/back fixed in `de3e12f`; needs compact product styling |
| Extension | `/api/extension/pair`, `/api/extension/capture`, shared backend | Real capture/chat; needs 320–480px polish |
| Settings | `/api/ai/status`, `/api/ai/settings`, `/api/ai/activate` | Real connection center; no key shown |

## Known limits to preserve honestly

- AI status after migration: `key_configured=true`, `state=CONFIGURED_NOT_VERIFIED`,
  `live_usable=false`. No live verification without paid approval.
- Externally sourced market metrics are unavailable unless a source is connected.
  Research reports must remain PARTIAL and must not fabricate search volume, sales,
  market share or conversion rates.
- Verified/estimated/pending financial data must stay separated.
- Performance targets for DPI 125%/150%, cold start and extension responsiveness are
  not yet claimed; they require post-redesign measurement.
