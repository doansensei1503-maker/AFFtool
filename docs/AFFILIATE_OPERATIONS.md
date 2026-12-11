# AFFILIATE OPERATIONS

## Affiliate links
- `POST /api/affiliate-links` – link do NGƯỜI DÙNG cung cấp (bắt buộc http/https).
- `GET /api/affiliate-links`.

## Campaigns
- `POST /api/campaigns` `{name, product_id?, affiliate_link_id?}`.
- `GET /api/campaigns`.

## Content calendar
- `POST /api/content-items`, `PATCH /api/content-items/:id`, `GET /api/content-items?status=&platform=`.

## Hoa hồng (commission ledger)
- `POST /api/experiments/:id/commissions`
  `{commission_id, order_id?, transaction_id?, state, amount}`.
- Trạng thái: forecast → pending → confirmed → paid; adjusted; cancelled; refunded.
- Cùng `commission_id`, trạng thái mới chỉ đổi "bucket", KHÔNG cộng trùng.
- Chuyển trạng thái không hợp lệ bị từ chối (ví dụ paid → pending).

## Chi phí
- `POST /api/products/:id/costs` `{bucket, amount}` với bucket:
  `gemini`, `muse`, `sample_product`, `ads`, `content_production`, `other`.

## Lợi nhuận
- `GET /api/products/:id/profit` – đối soát: hoa hồng ròng đã xác nhận − tổng chi phí, do code tính.
- Phân biệt: hoa hồng dự kiến / xác nhận / đã nhận / hoàn / hủy; chi phí Gemini, Muse,
  sản phẩm mẫu, quảng cáo, sản xuất nội dung; lợi nhuận trước thuế.

## Nguyên tắc
- Không tạo link affiliate giả, không tự đăng bài.
- Không coi `commission_earned` chưa xác nhận là lợi nhuận thực.
