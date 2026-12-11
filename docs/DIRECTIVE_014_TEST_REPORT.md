# DIRECTIVE 014 – TEST REPORT

**Lệnh:** `py -m pytest tests -q` · **Kết quả:** `106 passed` (v0.5.3)

## Test mới / cập nhật

| Test | Kiểm chứng |
|---|---|
| `test_muse_endpoint_removed` | `/muse` → 404/405, không còn `muse_prompt`, `muse` ∉ COST_BUCKETS |
| `test_muse_costs_are_migrated_without_changing_totals` | manual 700 + video 300 → `content_production` 1000, `cost_muse`=0 |
| `test_performance_snapshot_inherits_and_distinguishes_zero` | snapshot đầu NULL; update views giữ cost; `0` là 0 thật; commission cập nhật; NaN → 400; item lạ → 404 |
| `test_video_cost_snapshot_not_summed` | chỉ snapshot mới nhất mỗi video được tính |
| `test_finance_center_ledger_reconcile_and_export` | verified 500k→570k, unreconciled 70k→0, missing 1→0; gửi lặp 409; history 2 dòng; summary CSV; kind lạ 400 |
| `test_campaign_export_attributes_money_once` | 3 campaign × 100k + unallocated 50k; không trùng; tổng khớp portfolio |
| `test_campaign_csv_blocks_formula_injection` | `=HYPERLINK` bị chặn bằng tiền tố `'` |
| `test_cost_crud_audit_trail` | PATCH/DELETE 404; audit `update`,`delete`; validate bucket/amount |

## Kiểm tra khác
- `node --check` trên script của `public/index.html`: PASS.
- Render (node với DOM stub) 12 trang dashboard/actions/products/hunter/operations/performance/reviews/profit/ai/settings/compare/watchlist: PASS.

## Không chạy được
- Browser E2E thật: BLOCKED (không có môi trường trình duyệt).
- Chrome Extension E2E: BLOCKED (cần Chrome thật).
- Gemini live: BLOCKED (gateway trả HTTP 400 cho `gemini-4-carbon`).

Không có test nào bị skip để đạt PASS.
