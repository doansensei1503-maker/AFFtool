# DATABASE SCHEMA (SQLite MVP)

Source of truth: `app/schema.sql`.

## products
Mọi trường dữ liệu sản phẩm + provenance:
`source, source_url, collected_at, last_updated, data_status(real|mock|manual), confidence, permission_status`.
Điểm cơ hội và phân loại **không lưu** mà được tính khi đọc (luôn mới, có thể test).

## experiments
Thử nghiệm nội dung/kênh: `product_id, name, channel, content_angle, clicks, orders,
commission_earned, hours_spent, status, started_at, notes`.

## commission_ledger
Phân biệt `forecast / pending / confirmed / paid` – chỉ `confirmed`/`paid` được tính là profit thật.

## ai_usage
Log mỗi lần gọi AI: provider, model, tokens, cost ước tính, ok, error (không log key).

## watchlist
Danh sách theo dõi, unique theo product.

## Migration
MVP dùng `CREATE TABLE IF NOT EXISTS`. Khi cần đổi schema sẽ thêm bảng `schema_version`
và file migration – không xóa dữ liệu người dùng.
