# GEMINI API INTEGRATION (GenzShop gateway)

**Status:** 🟡 Adapter IMPLEMENTED + TESTED (mock); live verification BLOCKED (chưa có key hợp lệ mới).

## Đã biết (thông tin lịch sử, chưa xác minh lại)
- Gateway: `https://1gw.gwai.cloud`
- Endpoint từng thử: `/v1/messages` (Anthropic Messages protocol)
- Model từng thử: `gemini-3.8-flash`
- Từng gặp HTTP 429; `/v1/models` từng trả danh sách model Claude; có lần gọi trực tiếp trả 200.

## Triển khai trong code (cập nhật Directive 004)
`app/ai/manager.py`:
- `GenzShopProvider` hỗ trợ 2 protocol: `anthropic` (`POST /v1/messages`, header `x-api-key`)
  và `openai` (`POST /v1/chat/completions`, `Authorization: Bearer`). Protocol chọn trong Settings.
- Key đọc từ Windows DPAPI (`app/ai/secrets.py`), nhập qua giao diện Settings, không log.
- Manager: request queue (semaphore), rate limit (min interval + honour Retry-After khi 429),
  retry có backoff chỉ cho lỗi retryable, circuit breaker **theo từng provider**, cache TTL + LRU,
  budget ngày (chi phí + số request) lưu trong SQLite, phân loại lỗi
  (auth/not_found/rate_limit/server/timeout/network/budget/config).
- Chi phí chỉ hiển thị khi đã cấu hình đơn giá đã xác minh; nếu không → **UNKNOWN** (không hiển thị số giả).

## Việc cần làm để verify live
1. Thu hồi key cũ (đã lộ) và phát hành key mới.
2. Đặt key vào `.env` local (không gửi qua chat), `GENZSHOP_API_MODE=live`.
3. Gọi `GET {base}/v1/models` để xác định danh sách model thực sự được hỗ trợ.
4. Gửi 1 request tối thiểu, kiểm tra 429 headers (quota/rate limit).
5. Đọc tài liệu chính thức GenzShop để xác nhận điều khoản thương mại + cách tính phí.

## Rủi ro
- Gateway không có tài liệu chính thức → có thể đổi protocol.
- Nếu là reseller gateway, điều khoản có thể cấm chia sẻ lại API cho người dùng thương mại →
  phải thiết kế BYOK hoặc chọn nhà cung cấp khác.
