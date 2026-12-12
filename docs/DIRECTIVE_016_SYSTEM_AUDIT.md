# DIRECTIVE 016 – SYSTEM AUDIT (Phase 0)

**Repository:** `doansensei1503-maker/AFFtool` · **Branch:** `directive-016` · **Baseline:** `69aa6dc`
**Audit date:** 2026-12-12

## 1. Inventory (before this directive)

- API route rules: ~80 (Flask `url_map`)
- Python test suite: 110 tests (`py -m pytest tests -q`) at baseline
- Frontend: single SPA `public/index.html`, 14 pages
- Chrome Extension MV3: `manifest.json`, `background.js`, `common.js`, `popup.html`,
  `sidepanel.html`, `options.html`
- Database: SQLite `data/affiliate.db` (schema in `app/schema.sql`, additive migrations in `app/db.py`)

## 2. Frontend → API → Database → Logic → Test

| Frontend | API | Database | Business logic | Test |
|---|---|---|---|---|
| Command Center (Dashboard) | `GET /api/dashboard?period=` | products, experiments, campaigns, content_items, commission_ledger, cost_entries, content_performance, work_sessions | `finance.portfolio_finance` | `test_dashboard_period_scope_and_profit_per_hour` |
| Product Hunter | `GET /api/hunter`, `/api/products/*` | products, product_history, watchlist | `scoring.score_product` | `test_hunter_*`, `test_product_*` |
| Reviews | `/api/products/<id>/reviews*` | reviews, ai_analyses | `privacy`, `intelligence` | `test_review_*` |
| Content Studio | `/api/products/<id>/content`, `/content-drafts*`, `/content-versions*` | content_drafts, content_versions | `intelligence.content_prompt` | `test_content_*`, `test_content_versioning_keeps_history` |
| Calendar | `GET /api/calendar`, `/api/content-items*` | content_items | period grouping (Asia/Ho_Chi_Minh) | `test_calendar_day_week_month` |
| Performance | `/api/content-items/<id>/{performance,metrics,diagnosis}` | content_performance | `profit.metrics`, snapshot rules | `test_performance_*` |
| Finance | `/api/{commissions,commissions/reconcile,products/<id>/costs,costs/<id>,finance/export.csv}` | commission_ledger, cost_entries, cost_audit | `finance`, `profit` | `test_finance_*`, `test_financial_acceptance_*` |
| AI Operator | `/api/operator/{daily,weekly}`, `/api/action-center*` | action_tasks, ai_analyses, finance tables | `operator.py` | `test_operator_*` |
| Viral Intelligence | `/api/viral-references*` | viral_references | engagement computed in code | `test_viral_references_manual_only` |
| Work time | `/api/work-sessions*` | work_sessions | `finance.hours_in_period` | `test_work_session_validation` |
| Extension | `/api/extension/{pair,pairing-status,revoke,capture}` | products, settings | pairing + dedupe | `test_extension_capture_dedupes_and_requires_token`, `extension_common.test.js` |
| AI Assistant | `/api/ai/*` | ai_usage | `ai/manager.py` | `test_ai_*` |

## 3. Defects found in audit

| # | Severity | Defect | Location |
|---|---|---|---|
| 1 | P0 | Profit/hour used all-time `experiments.hours_spent` while revenue/costs were period-filtered | `finance.portfolio_finance` |
| 2 | P0 | Working hours had no dates → could not be attributed to a period | schema |
| 3 | P0 | Extension writes (`/api/ai/analyze`, watchlist) sent no pairing token → 401 | `extension/common.js` |
| 4 | P0 | Pairing token lived only in memory → extension disconnected after restart | `pair_extension` |
| 5 | P0 | `/api/extension/capture` INSERTed blindly → duplicates | `extension_capture` |
| 6 | P0 | Extension rendered page data with `innerHTML` (XSS risk) | `extension/common.js` |
| 7 | P1 | Price parsing stripped all non-digits ("1.299.000" range/decimals wrong) | `extension/common.js` |
| 8 | P1 | `/api/health` returned hardcoded `version 0.1.0`, no DB/AI status | `health` |
| 9 | P1 | Weekly review ranked all-time videos as "best of week" | `operator.weekly_review` |
| 10 | P1 | `PATCH/DELETE /api/content-items/<id>` returned success for missing rows | content item routes |
| 11 | P1 | No content versioning (edits overwrote history) | content_drafts |
| 12 | P1 | No calendar day/week/month views | frontend |
| 13 | P1 | Docs (AI_HANDOVER) stale: version 0.1.0, 19 tests | docs |

## 4. Working / partially working / not working at baseline
- Working (tested): products CRUD, scoring, reviews + privacy, content analysis (mock), operations CRUD,
  performance snapshots, finance service, commission ledger/reconcile, action center, decision engine.
- Partially: AI live (gateway HTTP 400), extension (auth/dedupe/XSS), calendar (no grid UI).
- Not working: profit/hour per period, persistent pairing, content versioning.

## 5. Not verifiable in this environment
- Real Chrome browser E2E and Extension E2E (no browser installed).
- Gemini live (gateway returns HTTP 400 for `gemini-4-carbon` – unchanged model/key).
