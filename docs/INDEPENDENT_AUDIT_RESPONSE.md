# PHẢN HỒI KIỂM TOÁN ĐỘC LẬP (Directive 011)

## 1. Gemini API – HTTP 400

Không kết luận "gateway không ổn định" chỉ từ HTTP 400. Đối chiếu request:

| Trường | Directive 008 (thành công) | Hiện tại (thất bại) |
|---|---|---|
| Endpoint | `POST https://1gw.gwai.cloud/v1/messages` | giống hệt |
| Protocol | anthropic | anthropic |
| Auth mode | bearer | bearer |
| User-Agent | `afftool/0.3 (+https://github.com/...)` | giống hệt |
| Content-Type | application/json | giống hệt |
| anthropic-version | 2023-06-01 | giống hệt |
| Model | gemini-4-carbon | gemini-4-carbon |
| Body | `{model, max_tokens, messages}` | giống hệt |
| Error code | – | 400 invalid_request_error |
| Request ID | – | không có trong header |

### Bằng chứng cô lập biến
Cùng endpoint, cùng API key, cùng header, cùng cấu trúc body, chỉ đổi `model`:
- `claude-haiku-4-5` → **200** (trả nội dung hợp lệ).
- `gemini-4-carbon` → **400** `invalid_request_error: bad request`.

⇒ Request của AFFtool đúng định dạng; lỗi nằm ở phía gateway/upstream khi định tuyến model
`gemini-4-carbon`. `gemini-4-hydrogen` trả **429 rate_limit** (model có quyền nhưng đang giới hạn).

### Trạng thái
**BLOCKED** – giữ model gemini-4-carbon, không dò thêm model, không tự retry 400.
Không có API Key hay raw header nào được ghi vào log/báo cáo.

## 2. Hạn chế
- Không thể xác nhận nguyên nhân phía GenzShop (không có access log của họ).
- Chrome Extension chưa được test trong trình duyệt thật → chưa tuyên bố E2E.
