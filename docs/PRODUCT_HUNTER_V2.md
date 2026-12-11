# PRODUCT HUNTER V2

## API
- `GET /api/hunter` – danh sách xếp hạng. Bộ lọc server-side:
  `q` (tên), `platform`, `category`, `min_score`, `max_score`, `min_confidence`,
  `promotable=1`, `missing_data=1`.
- `PATCH /api/products/:id` – cập nhật một phần (không ghi đè bằng giá trị rỗng, không sửa `source`).
- `POST /api/products/upsert` – upsert theo `(platform, product_id)`; trả `created: true|false`.
- `GET /api/products/:id/history` – snapshot lịch sử.
- `POST /api/products/:id/snapshot` – lưu snapshot có nguồn + thời điểm.
- `GET /api/products/:id/trend` – thay đổi 24h/7d/30d. Thiếu snapshot → `insufficient_snapshots`.
- `GET /api/products/:id/compare` – so sánh cùng ngành hàng.

## Nguyên tắc dữ liệu
- Mỗi sản phẩm có `source`, `collected_at`, `data_status`, `confidence`.
- Snapshot cũ không bị ghi lại thành dữ liệu mới: `product_history` là append-only.
- Không tạo dữ liệu giả để đạt số lượng.

## Mục tiêu dữ liệu
Bắt đầu 20 sản phẩm thật có nguồn, mở rộng 100 sau nghiệm thu. Nhóm thử nghiệm:
đồ gia dụng, đồ bếp, đồ học tập/văn phòng, phụ kiện công nghệ, tiện ích đời sống.

## Ghi chú
Chưa thu thập sản phẩm thật tự động (không scrape trái điều khoản). Nhập qua CSV,
Chrome Extension (khi người dùng chủ động) hoặc dữ liệu người dùng cung cấp.
