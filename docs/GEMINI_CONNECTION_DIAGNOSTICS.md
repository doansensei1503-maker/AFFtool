# GEMINI CONNECTION DIAGNOSTICS

**Date:** 2026-12-12 · **Status:** CONNECTION VERIFIED (gemini-4-carbon)

## 1. Nguồn tài liệu
- Claude Code local config `~/.claude/settings.json` (chỉ đọc tên trường; giá trị token không hiển thị).
- Hành vi thực tế của gateway `https://1gw.gwai.cloud` qua live probe (chỉ in status/body lỗi đã redact).
- Tài liệu web GenzShop/Notion trong Directive không truy cập được từ phiên này → **không tuyên bố đã đọc**.

## 2. Root cause đã xác minh (bằng live test)
1. **Cloudflare WAF (error 1010):** client Python mặc định (urllib UA) bị chặn → HTTP 403 body `error code: 1010`.
   Khắc phục: gửi `User-Agent` SDK-style.
2. **model_not_allowed (403):** `gemini-4-argon` và `gemini-3.8-flash` không được cấp cho key hiện tại;
   `gemini-4-carbon` trả **200** và nội dung `AFFTOOL_CONNECTED`.

## 3. Giả thuyết HTTP 403 (đã kiểm chứng)
| Giả thuyết | Kết quả |
|---|---|
| Key hỏng | SAI – cùng key chạy được với gemini-4-carbon |
| Auth header sai (x-api-key vs Bearer) | KHÔNG phải nguyên nhân chính – cả Bearer và x-api-key đều 200 với gemini-4-carbon |
| Model không được phép | ĐÚNG – body trả `model_not_allowed` |
| Cloudflare chặn UA | ĐÚNG với client mặc định |

## 4. File đã sửa
- `app/ai/manager.py`: `auth_mode` độc lập protocol; `_headers()` gửi đúng **một** header xác thực;
  `_error_detail()` trích status/type/code/message (redact secret)/request-id/retry-after;
  phát hiện JSON lỗi, JSON không hợp lệ, nội dung rỗng; không theo redirect (`_NoRedirect`).
- `app/__init__.py`: allowlist gateway + bắt buộc HTTPS; `auth_mode` trong settings/activation/status;
  state machine (NOT_CONFIGURED/CONFIGURED/VERIFIED/AUTH_ERROR/MODEL_ERROR/RATE_LIMITED/GATEWAY_ERROR...);
  endpoint `GET /api/ai/models` (Refresh Models).
- `public/index.html`: chọn Authentication Mode, datalist model, nút Refresh Models.
- `tests/test_core.py`: +8 test (host allowlist, no-redirect, error parsing/redaction, empty content, 200-error, invalid JSON, valid response).

## 5. Test đã chạy
`py -m pytest tests -q` → **58 passed**.

## 6. Trạng thái live API
- ✅ `gemini-4-carbon` + Anthropic Messages + Bearer → **VERIFIED** (200, có text, có usage).
- ✅ `gemini-4-carbon` + x-api-key → 200.
- ❌ `gemini-4-argon`, `gemini-3.8-flash` → 403 `model_not_allowed` với key hiện tại.
- ✅ Bài kiểm tra nghiệp vụ (Product Analysis trên sản phẩm thật) → phản hồi đúng dữ liệu, không mock.

## 7. Blocker
- Các model khác cần quyền từ GenzShop. Không tự đổi model khác ngoài danh sách Gemini.
- **2026-12-12 (Directive 009):** gateway trả `400 invalid_request_error: bad request` cho `gemini-4-carbon`
  với mọi max_tokens/độ dài prompt (cả key stored và key Claude Code). `gemini-4-hydrogen` → 429.
  Không có nội dung trả về nên không xác nhận VERIFIED. Hệ thống giữ trạng thái CONFIGURED và báo lỗi thật
  (không còn che bằng Mock).

## 8. Hướng xử lý tiếp
- Nếu chủ dự án được cấp quyền `gemini-4-argon`/`gemini-3.8-flash`, chỉ cần chọn model trong UI.
- Nếu gateway hỗ trợ `/v1/models`, dùng nút Refresh Models để lấy danh sách thực tế.

## 9. Cập nhật 2026-12-13 (Directive 018 Addendum) — Carbon VERIFIED lại
- **Không có bằng chứng gateway từ chối Carbon hiện tại.** 4 live probe với cấu hình canonical
  (endpoint `/v1/messages`, `Authorization: Bearer`, `anthropic-version: 2023-06-01`,
  `max_tokens` 16/64) đều trả **HTTP 200**, nội dung `"OK"`, `model: "gemini-4-carbon"`.
- AFFtool `GenzShopProvider.complete()` với Carbon trả `AFFTOOL_CONNECTED` (HTTP 200).
- `/api/ai/test` qua Flask test client trả `ok=True, state=VERIFIED, mock=False, cached=False`.
- Kết luận: HTTP 400 ghi nhận ở Directive 009 là **client-side / transient**, không phải
  gateway không hỗ trợ model. Không đổi model mặc định; không sử dụng Argon.
- Lưu ý: gateway báo `input_tokens` bất thường (~70k cho prompt ngắn) và latency biến động
  3s–95s. Đây là dữ liệu gateway trả về, được ghi nhận nguyên vẹn vào usage — không tự sửa.
- Shop Notion guide chỉ định nghĩa `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL` và alias model
  cho Claude Code; các biến `CLAUDE_CODE_*` / `API_TIMEOUT_MS` là CLI-only, không copy sang API.
