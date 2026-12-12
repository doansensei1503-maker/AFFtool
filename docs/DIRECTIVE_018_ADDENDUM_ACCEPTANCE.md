# DIRECTIVE 018 ADDENDUM — AI GATEWAY INTEGRATION — BÁO CÁO CHẤP NHẬN

**Ngày:** 2026-12-13 · **Branch:** `directive-018` · **Checkpoint trước:** `5524af9`

## 1. Điều tra nguyên nhân Carbon HTTP 400 (§III)

**Kết luận: KHÔNG có bằng chứng gateway từ chối `gemini-4-carbon`. HTTP 400 trong Directive 009 là lỗi client-side/transient, không phải model bị unsupported.**

Bằng chứng live (4 probe có kiểm soát, `scripts/probe_gateway.py`):

| Probe | Cấu hình | Kết quả |
|---|---|---|
| H1 canonical | `/v1/messages`, Bearer, `anthropic-version: 2023-06-01`, `max_tokens:16` | **HTTP 200**, text `"OK"`, `model: gemini-4-carbon` |
| H2 + system | thêm `system` field | **HTTP 200**, `"OK"` |
| H3 max_tokens 64 | tăng token limit | **HTTP 200**, `"OK"` |
| H4 no version | bỏ `anthropic-version` | **HTTP 200** |

AFFtool `GenzShopProvider.complete()` → `AFFTOOL_CONNECTED` (200, 55.7s, model carbon).
`/api/ai/test` → `ok=True, state=VERIFIED, mock=False, cached=False`.
**Không đổi model sang Argon.** Default vẫn là `gemini-4-carbon`.

Lưu ý trung thực: gateway báo `input_tokens` bất thường (~70k cho prompt ngắn) và latency 3s–95s. Ghi nhận nguyên vẹn, không tự sửa.

## 2. Tài liệu shop (§IV)

Notion guide truy cập thành công. Chỉ các biến sau thực sự cần cho API trực tiếp:
`ANTHROPIC_AUTH_TOKEN` (Bearer), `ANTHROPIC_BASE_URL`. Model aliases trong settings.json
chỉ là tham khảo — phải người dùng xác nhận. `CLAUDE_CODE_*`, `API_TIMEOUT_MS` là CLI-only,
**không copy** vào AFFtool. Không giả mạo client identity.

## 3. Triển khai

- `app/ai/connection_state.py` — 13 trạng thái, fingerprint cấu hình; đổi model/gateway/auth/key → VERIFIED cũ vô hiệu.
- `app/ai/config_import.py` — Mode B: chỉ đọc file user chọn, preview đã che key, one-time handle server-side (5 phút), không sửa file gốc.
- `app/__init__.py` — `/api/ai/status`, `/api/ai/test`, `/api/ai/diagnostics`, `/api/ai/import-settings`,
  `/api/ai/conversations`, `/api/ai/chat`; activate/test dùng state machine thật.
- `public/index.html` — AI Connection Center 12 mục; 4 nút riêng Save/Test/Activate/Disconnect;
  AI Assistant dạng chat với 7 context checkboxes, markdown an toàn.
- `app/ai/manager.py` — `stop_reason` + `request_id` từ gateway; làm rõ `available()` chỉ là "có credential", không phải live.

## 4. Kết quả kiểm tra

| Hạng mục | Kết quả |
|---|---|
| 26 acceptance tests (`tests/test_ai_gateway_addendum.py`) | **26 PASS** |
| Tổng pytest | **183 PASS** |
| E2E browser (`tests/e2e/ai_connection_center.spec.js`) | **3 PASS** |
| E2E toàn bộ | **19 PASS** (1 extension flaky, pass khi rerun) |
| Live `/api/ai/test` | **VERIFIED**, carbon, non-mock, non-cache |
| Live `/api/ai/chat` | `AFFTOOL_CHAT_OK`, 2 messages history |
| Build EXE + chạy thật | health ok; AI state `NOT_CONFIGURED` (đúng thiết kế: key nằm riêng trong `%LOCALAPPDATA%\AFFtool\secrets`, người dùng nhập key trong app đóng gói) |
| Linter | Không lỗi |

## 5. Trạng thái chấp nhận

Các lần chạy EXE trước đó trả **exit code 2** vì source app (`scripts/desktop_app.py`) còn giữ mutex đơn nhất và port 5010 — đây là hành vi đúng của single-instance guard. Sau khi dừng source app, EXE chạy thật (port 5010 do `dist/AFFtool/AFFtool.exe` sở hữu), health ok, AI `NOT_CONFIGURED` do tách biệt dữ liệu/secret (`%LOCALAPPDATA%\AFFtool`). Báo cáo này đã đính chính: bằng chứng `LIVE VERIFIED` ở mục 4 đến từ source app/test client, **không phải EXE**.

**AI integration: HOÀN THÀNH — LIVE VERIFIED (source app / API). EXE chưa có key nhập qua UI đóng gói.** Không còn `LIVE VERIFICATION BLOCKED`.

Screenshots thực tế:
- `docs/screenshots/directive018_ai_connection_center.png`
- `docs/screenshots/directive018_ai_assistant.png`

## 6. Tiếp tục

Các task còn lại của Master Directive 018 (BI workspaces, installer/uninstaller, CI) tiếp tục theo tracker.
