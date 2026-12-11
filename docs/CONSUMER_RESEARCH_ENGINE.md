# CONSUMER RESEARCH ENGINE

## Kho review
Bảng `reviews`: `product_id`, `rating`, `review_text`, `source_url`, `collected_at`,
`data_status` (real/manual/mock), `permission_status`.

- `POST /api/products/:id/reviews` – thêm review (từ chối `mock`, cắt tối đa 5000 ký tự).
- `GET /api/products/:id/reviews` – danh sách.
- `POST /api/products/:id/reviews/analyze` – Gemini tổng hợp review ĐÃ CÓ.

## Phân mức bằng chứng
Kết quả phân tích gắn mức cho từng chủ đề:
- `observed_fact` – có trực tiếp trong review.
- `data_inference` – suy ra từ nhiều review.
- `ai_hypothesis` – phỏng đoán của AI.
- `unknown` – thiếu dữ liệu kết luận.

## Nguyên tắc
- Không bịa review, không tạo lời chứng thực giả.
- Nếu chưa có review thật → trả lỗi rõ ràng (`evidence_level: no_data`), không phân tích hư cấu.
- Thông tin cá nhân không được lưu.

## Hạn chế hiện tại
Chưa có dữ liệu review thật trong hệ thống; phân tích đã được kiểm thử end-to-end bằng Mock AI.
