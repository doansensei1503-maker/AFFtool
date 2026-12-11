# FINANCIAL INTEGRITY AUDIT

**Date:** 2026-12-12 · **Source of truth:** `app/finance.py` + `app/profit.py`

## Nguyên tắc
1. Hoa hồng chỉ đến từ commission ledger; mỗi `commission_id` chỉ có một trạng thái hiện hành (dòng `MAX(id)`).
2. Không cộng toàn bộ lịch sử của cùng commission.
3. `refunded` / `cancelled` bị loại khỏi doanh thu – không trừ vào đơn khác.
4. Dòng thiếu `commission_id` = **unreconciled**, tách khỏi doanh thu xác minh.
5. `content_performance` là snapshot: chỉ dòng mới nhất của mỗi video được tính.
6. Chi phí manual (bucket) và video (snapshot) là hai nguồn riêng, không cộng trùng cùng một khoản.
7. Doanh thu dự báo (forecast/pending) KHÔNG vào lợi nhuận đã xác nhận.
8. Mọi số tiền phải hữu hạn; NaN/Infinity/âm bị từ chối ở API và bị vô hiệu hoá trong hàm tính.

## Công thức
```
verified_confirmed = confirmed + paid + adjusted − unreconciled_confirmed
total_cost         = Σ manual buckets + Σ video snapshot buckets
profit_before_tax  = verified_confirmed − total_cost
roi                = profit_before_tax / total_cost   (nếu cost > 0)
```

## Kiểm chứng
- A paid 500.000, B refunded 100.000, cost 150.000 ⇒ profit 350.000 (test PASS).
- Paid 500.000 + 1 dòng thiếu ID 70.000 ⇒ verified 500.000, unreconciled 70.000 (test PASS).
- Hai snapshot video cost_muse 1000 rồi 1500 ⇒ chi phí 1500, không phải 2500 (test PASS).

## Hạn chế đã biết
- Chưa quy đổi USD (gateway credit) → VND vì không có tỷ giá xác minh.
- Chưa có công cụ đối soát thủ công gán ID cho dòng cũ.
