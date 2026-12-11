# BÁO CÁO CHẨN ĐOÁN GEMINI – gửi GenzShop

**Ngày:** 2026-12-12 · **Không chứa API Key hay header xác thực.**

## Môi trường
- Gateway: `https://1gw.gwai.cloud` (GenzShop)
- Endpoint: `POST /v1/messages` (Anthropic Messages protocol)
- Model yêu cầu: `gemini-4-carbon`
- Auth: Bearer token (không đính kèm trong báo cáo)
- `anthropic-version: 2023-06-01`

## Kết quả
| Model | Kết quả |
|---|---|
| `gemini-4-carbon` | **HTTP 400** `{"type":"invalid_request_error","message":"bad request"}` |
| `claude-haiku-4-5` | **HTTP 200** – trả nội dung hợp lệ |
| `gemini-4-hydrogen` | HTTP 429 `rate_limit_error` |

## Điểm mấu chốt
Cùng endpoint, cùng API key, cùng header, cùng cấu trúc body; **chỉ khác `model`**:
- với `claude-haiku-4-5` → 200,
- với `gemini-4-carbon` → 400.

⇒ Định dạng request đúng. Lỗi phát sinh khi gateway định tuyến tới model `gemini-4-carbon`.
`GET /v1/models` trả 200 nhưng KHÔNG liệt kê model gemini nào trong danh sách công khai.

## Đề nghị phía GenzShop kiểm tra
1. `gemini-4-carbon` còn tồn tại/được cấp quyền cho key này không?
2. Upstream của model có đang lỗi không?
3. Nếu cần tham số khác (ví dụ bắt buộc `stream: true`), vui lòng cho biết chính xác.

## Trạng thái AFFtool
**BLOCKED** – giữ nguyên cấu hình, không dò thêm model, không retry liên tục HTTP 400.
Các module không phụ thuộc Gemini vẫn hoạt động bình thường.
