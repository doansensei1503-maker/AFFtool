# CONTENT WORKFLOW

## Luồng
1. Chọn sản phẩm → **AI Intelligence** → "Tạo chiến lược nội dung" (`POST /api/products/:id/content`).
2. Chọn hook/kịch bản → **Lưu draft** (`POST /api/products/:id/content-drafts`).
3. Tạo **Content item** trong lịch (`POST /api/content-items`).
4. Cập nhật trạng thái (`PATCH /api/content-items/:id`):
   idea → researching → draft → approved → generating → ready → published → measuring → archived.
5. Nhập kết quả video (`POST /api/content-items/:id/performance`) → xem metrics
   (`GET /api/content-items/:id/metrics`).

## Trạng thái nội dung hợp lệ
`idea`, `researching`, `draft`, `approved`, `generating`, `ready`, `published`, `measuring`, `archived`.

## Nguyên tắc
- Kết quả AI lưu với `data_status = ai_hypothesis`.
- Không tự đăng bài; không tạo link affiliate giả.
- Không mặc định hook đầu tiên: người dùng chọn.
- Nội dung faceless, nguyên bản, trung thực; không review giả.

## Ghi chú
Content Studio V2 đầy đủ (tạo theo từng tác vụ, schema validation, export TXT/MD/CSV) là hạng mục
tiếp theo; API nền tảng và lưu trữ đã có.
