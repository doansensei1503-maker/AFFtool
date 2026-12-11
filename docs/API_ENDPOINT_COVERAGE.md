# API ENDPOINT COVERAGE

**Date:** 2026-12-12 · Mọi endpoint dưới đây được gọi qua Flask test client (integration).

| Method | Endpoint | Mã trả về | Test |
|---|---|---|---|
| GET | `/api/health` | 200 | smoke |
| GET | `/api/dashboard` | 200 | smoke |
| GET/POST/DELETE | `/api/products` | 200/201/400 | products |
| GET | `/api/products/<id>` | 200/404 | products |
| PATCH | `/api/products/<id>` | 200/400 | `test_update_and_upsert` |
| POST | `/api/products/upsert` | 200/201/400 | `test_update_and_upsert` |
| POST | `/api/products/<id>/snapshot` | 201 | trend |
| GET | `/api/products/<id>/trend` | 200 | `test_trend_reports_insufficient_data` |
| GET | `/api/hunter` | 200 | `test_hunter_ranks_and_flags` |
| GET | `/api/products/<id>/profit` | 200 | finance tests |
| POST | `/api/products/<id>/costs` | 201/400 | `test_api_rejects_nan_infinity_negative` |
| POST | `/api/experiments` | 201/400 | experiments |
| POST | `/api/experiments/<id>/commissions` | 201/400 | commission tests |
| POST | `/api/experiments/<id>/metrics` | 200/404 | smoke |
| POST | `/api/products/<id>/decision` | 200/400 | `test_decision_keeps_code_facts` |
| GET | `/api/action-center` | 200 | action tests |
| POST | `/api/action-center/tasks/<key>` | 200/400 | `test_task_state_persists` |
| GET/POST | `/api/affiliate-links` | 200/201/400 | operations |
| PATCH/DELETE | `/api/affiliate-links/<id>` | 200/400/404 | `test_operations_crud` |
| GET/POST | `/api/campaigns` | 200/201/400/409 | `test_campaign_blocked_for_unverified_product` |
| PATCH/DELETE | `/api/campaigns/<id>` | 200/400 | `test_operations_crud` |
| GET/POST | `/api/content-items` | 200/201 | calendar |
| PATCH/DELETE | `/api/content-items/<id>` | 200/400/404 | `test_content_item_status_machine` |
| POST/GET | `/api/content-items/<id>/performance` | 201/200/400 | `test_performance_history_listing` |
| GET | `/api/content-items/<id>/metrics` | 200/404 | `test_performance_metrics_and_costs` |
| GET/POST | `/api/products/<id>/reviews` | 200/201/400 | `test_review_permission_and_privacy` |
| POST | `/api/products/<id>/reviews/import` | 200/400 | `test_review_csv_import_dedupes_and_rejects_mock` |
| POST | `/api/products/<id>/reviews/analyze` | 200/400 | review permission |
| GET/POST | `/api/ai/status`, `/api/ai/settings` | 200/400 | settings tests |
| GET | `/api/watchlist` | 200 | smoke |

## Quy ước mã trạng thái
Không tìm thấy = 404 · Dữ liệu sai = 400 · Xung đột (Compliance) = 409 · Tạo mới = 201.

## Chưa kiểm thử
- Các endpoint AI live (phụ thuộc Gemini BLOCKED).
- Endpoint chưa có test riêng được liệt kê là "smoke" (gọi 200, chưa assert sâu).
