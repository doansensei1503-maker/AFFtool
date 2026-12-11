# DIRECTIVE 013 – COMPLETION REPORT

**Baseline:** `f340cd1` · **Version:** v0.5.1 → (v0.5.2 baseline work) · **Tests:** 99 passed (`py -m pytest tests -q`)

## Phase 1 – Audit
- Git baseline xác nhận `f340cd1`, working tree sạch.
- Checkpoint database: `data/affiliate.db.checkpoint-013` (không commit).

## P0 – Lỗi tài chính

### 2.1 NaN / Infinity tại API
- **Lỗi ban đầu:** `amount < 0` không bắt NaN (mọi so sánh với NaN đều False) ⇒ NaN có thể lọt vào DB.
- **File đã sửa:** `app/validation.py` (mới), `app/__init__.py`.
- **Cách sửa:** `math.isfinite()` + từ chối số âm; endpoint trả HTTP 400 kèm thông báo cụ thể.
  Áp dụng cho commissions, costs, performance, experiments, spend/fixed_cost.
- **Test:** `test_api_rejects_nan_infinity_negative`.

### 2.2 Thứ tự lịch sử commission
- Truy vấn lấy "trạng thái hiện hành" dùng `ORDER BY id DESC LIMIT 1`; finance dùng `ORDER BY id`.
- **Test:** `test_commission_history_latest_row_wins_by_id`.

### 2.3 State machine
- `valid_transition()` đã chặn cancelled/refunded → hợp lệ trở lại; paid chỉ → adjusted/refunded.
- API thêm: `adjusted` không được lớn hơn số tiền trước đó (ghi nhận hoàn một phần).
- Mọi điều chỉnh là INSERT mới (append-only), không UPDATE đè.

### 2.4 Verified vs Unreconciled
- `commission_totals()` thêm `verified_confirmed`, `unreconciled_confirmed`, `unreconciled_amount`, `missing_id_rows`.
- Dòng thiếu `commission_id` KHÔNG còn tham gia doanh thu xác minh.
- Finance Center và Dashboard hiển thị riêng số dòng + số tiền chưa đối soát.
- Không tự sinh ID cho dữ liệu cũ.
- **Test:** `test_unreconciled_commission_separated_from_verified`.

### 2.5 Trùng chi phí video
- **Xác định nghiệp vụ:** `content_performance` là SNAPSHOT trạng thái hiện tại của từng video.
- `finance.py` trước đây cộng dồn toàn bộ lịch sử (`SUM`) ⇒ trùng khi nhập lại.
- **Cách sửa:** chỉ lấy snapshot mới nhất mỗi video (`MAX(id) GROUP BY content_item_id`) cho cả product và portfolio.
- Manual cost và video cost là hai nguồn khác nhau (bucket riêng), không cộng trùng cùng một khoản.
- **Test:** `test_video_cost_snapshot_not_summed`.

### 2.6 Financial Service
- `app/finance.py` là nguồn thống nhất: Profit, Finance Center, Dashboard, Action Center, Decision Engine.
- Không còn dùng `SUM(commission_earned)` cho lợi nhuận.

## P0 – Compliance (§3)
- API `/decision` tự tính `can_promote` và **ghi đè** kết quả AI nếu vi phạm (không tin AI tự khai).
- Trả `permissions: {research, test, promote}` và `blocked_reasons`.
- Tạo campaign với sản phẩm chưa vượt Compliance → **HTTP 409**.
- **Test:** `test_campaign_blocked_for_unverified_product`.

## P1 – Reviews (§IX)
- `app/privacy.py` (mới): che email, số điện thoại, số dài, ngày, tiền tố tên, địa chỉ.
- **Trung thực:** chỉ là regex – KHÔNG tuyên bố ẩn danh hoàn toàn.
- Chỉ review có `permission_status` đã xác minh và không mock mới được gửi AI.
- Phân tích trả về `review_ids_used`.
- **Test:** `test_review_permission_and_privacy`.

## P1 – Action Center / Dashboard / Operations
- Action Center UI: hoàn thành / bỏ qua / hoãn / đổi ưu tiên / lọc theo ưu tiên & sản phẩm; trạng thái lưu DB.
- Dashboard UI: hiển thị tài chính thật, "No Data" thay vì số 0 khi chưa có dữ liệu.
- Operations: PATCH/DELETE cho affiliate links, campaigns, content items; danh sách lịch sử performance.
- **Test:** `test_operations_crud`, `test_performance_history_listing`.

## P0 – Gemini (§XI)
- Không đổi model/key/auth. Không retry 400.
- Báo cáo: `docs/GEMINI_400_DIAGNOSTIC_REPORT.md` (không chứa secret).
- Trạng thái: **BLOCKED**.
