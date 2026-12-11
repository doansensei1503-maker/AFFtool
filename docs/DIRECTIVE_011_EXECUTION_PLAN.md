# DIRECTIVE 011 – KẾ HOẠCH THỰC HIỆN

Commit gốc: `80bca84`. Báo cáo tiếng Việt. Không tích hợp Muse API, không mua thêm API.

## Trạng thái theo phase

Trạng thái hợp lệ: NOT STARTED · IN PROGRESS · IMPLEMENTED · TESTED · LIVE VERIFIED · BLOCKED · ACCEPTED

| Phase | Nội dung | Trạng thái | Bằng chứng |
|---|---|---|---|
| 1.1 Gemini API | Giữ gemini-4-carbon, so sánh request | **BLOCKED** | Cùng endpoint/key/header/body: claude-haiku-4-5 → 200, gemini-4-carbon → 400. Chi tiết: docs/INDEPENDENT_AUDIT_RESPONSE.md |
| 1.2 Bảo mật cấu hình | /api/ai/settings validate trước khi lưu | **TESTED** | `test_settings_invalid_request_keeps_active_credential`, `test_ai_settings_rejects_unapproved_host` |
| 1.3 Product Scoring | NaN/Infinity, return_risk, completeness/reliability | **TESTED** | 5 test scoring mới |
| 1.4 Profit Analytics | State machine, chống trùng, cost buckets, migration | **TESTED** | `test_commission_state_machine_no_double_count`, `test_commission_refund_reduces_net`, `test_cost_buckets`, `test_commission_reconciliation` |
| 2 Product Hunter V2 | Bộ lọc server-side, upsert, PATCH, trend | **TESTED** | `test_hunter_ranks_and_flags`, `test_update_and_upsert`, `test_trend_reports_insufficient_data` |
| 3 Consumer Research | Kho review + phân tích | **TESTED** (analysis: mock) | `test_review_rejects_mock_and_analyze_requires_data` |
| 4 Content Intelligence V2 | Drafts, status | **TESTED** | `test_content_item_status_machine` |
| 5 Muse Prompt Studio V2 | Prompt-only (Gemini) | IMPLEMENTED | Chờ Gemini |
| 6 Viral Intelligence | Chưa triển khai | NOT STARTED | – |
| 7 Affiliate & Content Mgmt | Links, campaigns, calendar | **TESTED** | `test_affiliate_link_and_campaign` |
| 8 Performance & Profit | Nhập kết quả, metrics | **TESTED** | `test_performance_metrics_and_costs` |
| 9 AI Decision Engine V2 | Facts do code tính | TESTED (facts) | `test_decision_keeps_code_facts` |
| 10 Daily Action Center V2 | Task object, loại blocked | **TESTED** | `test_action_center_excludes_blocked_and_has_task_fields` |
| 11 Chrome Extension | E2E trình duyệt thật | NOT STARTED | Không tuyên bố đã test |
| 12 Nghiên cứu thị trường | 10 ngành | NOT STARTED | – |

## Nguyên tắc đã giữ
- Không dùng Mock che lỗi thật; phân biệt provider/model/mock trong `ai_analyses` và `ai_usage`.
- Phép tính tài chính và điểm số do code; AI chỉ giải thích.
- Không commit API Key, dữ liệu cá nhân hay database.
- Không báo VERIFIED khi live test hiện tại thất bại.

## Tiếp theo
1. Chờ gateway GenzShop xử lý gemini-4-carbon (hoặc cấp quyền model khác) → re-verify.
2. Product Hunter V2: thu thập 20 sản phẩm thật đầu tiên có nguồn/time.
3. Chrome Extension E2E thật trong Chrome.
