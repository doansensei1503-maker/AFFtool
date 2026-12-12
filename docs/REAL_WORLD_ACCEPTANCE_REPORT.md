# REAL-WORLD ACCEPTANCE REPORT (Directive 016)

Baseline `69aa6dc` → branch `directive-016`. Only evidence-based status.

| Hạng mục | Trạng thái | Bằng chứng |
|---|---|---|
| Windows Runtime | PASS (scripts + live server) | `run_server.py` chạy thật, `/api/health` → ok v0.7.0 db=ok writable=True |
| Backend | PASS | 117 pytest passed |
| Database | PASS | migration + backup; restart giữ dữ liệu (SQLite file) |
| Dashboard | PASS (API) / NOT TESTED (browser) | `test_dashboard_period_scope_and_profit_per_hour` |
| Product Hunter | PASS | product tests |
| Customer Intelligence | PASS | review + privacy tests |
| Content Studio | PASS (API) | `test_content_versioning_keeps_history` |
| Calendar | PASS (API) | `test_calendar_day_week_month` |
| Affiliate Operations | PASS | `test_operations_crud` |
| Performance | PASS | snapshot + diagnosis tests |
| Commission | PASS | `test_financial_acceptance_ledger_states_and_period` |
| Finance | PASS | 3k revenue/1k cost/4h → profit/hour test |
| Action Center | PASS | operator/action tests |
| Viral Intelligence | PASS (observed) / BLOCKED (AI hypotheses) | `test_viral_references_manual_only` |
| AI Operator | PASS (code-first) | `test_operator_daily_and_weekly` |
| AI Live | **BLOCKED** | gateway HTTP 400 cho `gemini-4-carbon` (không đổi model/key) |
| Chrome Extension | NOT TESTED (browser) | helper tests PASS; manifest hợp lệ — chưa đủ để nói "hoạt động" |
| Extension Pairing | PASS (API) / NOT TESTED (browser) | `test_health_and_pairing_persistence` |
| Extension Capture | PASS (API) | `test_extension_capture_dedupes_and_requires_token` |
| Extension Quick Analyze | NOT TESTED (browser) | auth đã sửa tập trung |
| Security | PASS (tested scope) | no secret in health, XSS-safe DOM, DPAPI tests |
| Browser E2E | **NOT TESTED** | không có trình duyệt trong môi trường |
| CI | CONFIGURED | `.github/workflows/ci.yml` (chưa chạy trên GitHub Actions) |
| Documentation | PASS | cập nhật trong directive này |

## Không được tuyên bố
- Browser E2E PASS: **chưa chạy trình duyệt thật**.
- Extension hoạt động: chỉ mới manifest hợp lệ + helper tests.
- Gemini Live: gateway vẫn 400.

## Việc còn lại để đạt full DoD
1. Chạy Playwright UI E2E + Extension E2E trên máy có Chrome.
2. Gemini gateway upstream fix (phía provider).
3. Thu thập 20 sản phẩm thật có nguồn.
