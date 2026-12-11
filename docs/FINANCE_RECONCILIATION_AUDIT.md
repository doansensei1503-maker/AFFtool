# FINANCE RECONCILIATION AUDIT (Directive 014)

## 1. Đối soát commission (reconcile)

| Trước | Sau |
|---|---|
| Ghi chú `[reconciled -> id]` trong text | Cột `superseded_by` (migration additive) |
| Insert + update tuần tự, có thể ghi dở | Một transaction (`with conn:`) – thành công cả hai hoặc không gì cả |
| Gửi lặp có thể tạo thêm bản ghi | Kiểm tra trong transaction → 409, không tạo trùng |
| History chỉ thấy bản ghi mới | History trả cả dòng cũ (`superseded_by=id`) và dòng mới |
| Dòng cũ vẫn bị tính vào unreconciled | `commission_totals()` bỏ qua dòng có `superseded_by` |

Kiểm chứng (`test_finance_center_ledger_reconcile_and_export`):

| Chỉ số | Trước đối soát | Sau đối soát |
|---|---|---|
| verified revenue | 500 000 | 570 000 |
| unreconciled amount | 70 000 | 0 |
| missing_id_rows | 1 | 0 |

## 2. Export CSV theo campaign

- Chỉ tính commission gắn với campaign (qua `experiments.campaign_id` hoặc `commission_ledger.campaign_id`)
  và cost gắn với campaign (`cost_entries.campaign_id`).
- Giao dịch chưa gán nằm trong MỘT dòng `unallocated` – không nhân bản vào từng campaign.
- `kind` không hợp lệ → HTTP 400 (không mặc định xuất products).
- Chống formula injection: chuỗi bắt đầu bằng `= + - @` được thêm `'`.

Kiểm chứng (`test_campaign_export_attributes_money_once`): 3 campaign × 100 000 + 1 chưa gán 50 000
→ mỗi campaign đúng 100 000, unallocated 50 000, tổng khớp portfolio (350 000), không trùng.

## 3. Cost management

- PATCH/DELETE id không tồn tại → 404.
- DELETE ghi `cost_audit` trong cùng transaction với việc xóa.
- PATCH ghi before/after JSON vào `cost_audit`; `GET /api/costs/<id>/audit` xem lịch sử.
- Validate `amount` (finite, không âm), `bucket` (danh sách hợp lệ), `note` (string ≤ 1000).

## 4. Snapshot performance

- Field không gửi → kế thừa snapshot gần nhất.
- `0` tường minh → lưu 0.
- Snapshot đầu tiên thiếu field → NULL (UNKNOWN), không phải 0.
- `commission` trong snapshot là số tự báo cáo – KHÔNG vào doanh thu xác minh (chỉ ledger đã đối soát).

## 5. Double-counting đã sửa

`content_metrics` trước đây truyền cả `spend` và `costs` vào `metrics()`, khiến `metrics()` cộng hai lần.
Đã sửa: chỉ truyền `costs`.
