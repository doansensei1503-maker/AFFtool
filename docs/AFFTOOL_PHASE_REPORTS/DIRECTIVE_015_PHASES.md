# AFFTOOL PHASE REPORTS – Directive 015

## PHASE 0 – Repository Audit
- 88 API routes inventoried (before this directive), 106 tests passing at baseline `d4e2f3e`.
- Existing: product hunter, reviews, content, operations CRUD, performance, finance service,
  commission ledger/reconcile, action center, decision engine, AI manager.
- Gaps found: Command Center period filter + profit/hour, weekly business review, performance AI
  diagnosis, viral intelligence, calendar grid view, content versioning.

## PHASE 5 – Viral Intelligence (MVP)
- Added `viral_references` table (public references the user supplies; no scraping).
- `POST/GET/DELETE /api/viral-references`, `POST /api/viral-references/analyze`.
- Engagement rate computed in code; AI returns hypotheses only (`why_it_works`, `learnable`,
  `change`, `differentiated_angles`).
- UI page "Viral". Tests: `test_viral_references_manual_only`.

## PHASE 7 – Performance & Attribution
- `content_metrics` no longer double-counts cost (spend + costs).
- New `GET /api/content-items/<id>/diagnosis` – funnel findings with real numbers.
- Tests: `test_content_diagnosis_code_findings`, `test_performance_metrics_and_costs`.

## PHASE 8 – AI Business Operator (MVP)
- `app/operator.py`: `daily_plan`, `weekly_review`, `_lessons`, `operator_prompt`.
- `GET /api/operator/daily[?ai=1]`, `GET /api/operator/weekly?period=`.
- Action-center logic refactored into `_build_action_center()` (shared, behavior unchanged).
- UI page "AI Operator". Tests: `test_operator_daily_and_weekly`.

## Command Center (Phase 1/1a)
- `portfolio_finance(conn, since)` scopes ledger + costs to one window.
- `GET /api/dashboard?period=day|week|month|all` with profit/hour, active campaigns, performance.
- Tests: `test_dashboard_period_scope_and_profit_per_hour`.

## Verification
`py -m pytest tests -q` → **110 passed**. `node --check` → PASS. Render 14 pages → PASS.
Browser E2E → BLOCKED (no browser environment). Gemini live → BLOCKED (gateway HTTP 400).
