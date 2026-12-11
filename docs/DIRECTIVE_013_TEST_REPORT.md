# DIRECTIVE 013 – TEST REPORT

**Command:** `py -m pytest tests -q` · **Result:** 99 passed
**JS:** `node --check` trên script của `public/index.html` → exit 0

## 12.1 Financial
| Test | Nội dung | Kết quả |
|---|---|---|
| `test_refund_does_not_subtract_from_other_orders` | A 500k paid + B 100k refund − 150k cost = 350k | PASS |
| `test_partial_refund_and_adjustment` | hoàn một phần qua adjusted | PASS |
| `test_commission_state_machine_no_double_count` | confirmed→paid không cộng trùng | PASS |
| `test_commission_refund_reduces_net` | refund toàn phần | PASS |
| `test_non_finite_money_is_rejected` | NaN/Infinity/âm trong tính toán | PASS |
| `test_api_rejects_nan_infinity_negative` | API trả 400 | PASS |
| `test_commission_history_latest_row_wins_by_id` | dòng mới nhất theo id | PASS |
| `test_unreconciled_commission_separated_from_verified` | tách verified/unreconciled | PASS |
| `test_video_cost_snapshot_not_summed` | snapshot mới nhất, không SUM | PASS |
| `test_cost_buckets` | phân nhóm chi phí | PASS |

## 12.2 Compliance
| Test | Kết quả |
|---|---|
| `test_campaign_blocked_for_unverified_product` | PASS (409) |
| `test_promotion_requires_permission` | PASS |
| `test_action_center_excludes_blocked_and_has_task_fields` | PASS |

## 12.3 Operations
| Test | Kết quả |
|---|---|
| `test_operations_crud` | PASS |
| `test_performance_history_listing` | PASS |
| `test_content_item_status_machine` | PASS |
| `test_review_csv_import_dedupes_and_rejects_mock` | PASS |
| `test_review_permission_and_privacy` | PASS |

## 12.4 UI
- `node --check` PASS.
- Browser E2E: **BLOCKED** – xem `docs/BROWSER_E2E_REPORT.md`.

## Không có test bị skip để tạo cảm giác PASS.
