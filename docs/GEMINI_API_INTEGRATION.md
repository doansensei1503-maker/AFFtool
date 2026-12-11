# GEMINI API INTEGRATION (GenzShop gateway)

**Status:** 🟡 Adapter IMPLEMENTED + TESTED (mock); live verification BLOCKED (chưa có key hợp lệ mới).

## Đã biết (thông tin lịch sử, chưa xác minh lại)
- Gateway: `https://1gw.gwai.cloud`
- Endpoint từng thử: `/v1/messages` (Anthropic Messages protocol)
- Model từng thử: `gemini-3.8-flash`
- Từng gặp HTTP 429; `/v1/models` từng trả danh sách model Claude; có lần gọi trực tiếp trả 200.

## Triển khai trong code
`app/ai/manager.py`:
- `GenzShopProvider` gửi `POST {base}/v1/messages` với header `x-api-key` + `anthropic-version`,
  đọc `content[].text`, ghi nhận `usage` tokens.
- Key chỉ đọc từ env (`GENZSHOP_API_KEY`), không log.
- Manager bọc: retry backoff, circuit breaker, cache, daily budget cap, usage log.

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
