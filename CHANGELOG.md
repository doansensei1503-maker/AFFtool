# CHANGELOG

## [0.3.1] – 2026-12-12 (Directive 008)
### Fixed
- `GenzShopProvider`: authentication mode tách khỏi protocol; chỉ gửi một header xác thực
  (Bearer hoặc x-api-key); `User-Agent` để vượt Cloudflare WAF; không theo redirect.
- Lỗi HTTP giờ trả chi tiết có cấu trúc (type/code/message đã redact/request-id/retry-after/latency).
- Phát hiện: JSON lỗi trong HTTP 200, JSON không hợp lệ, nội dung rỗng → đều là thất bại.
- Activation: allowlist gateway (`1gw.gwai.cloud`, `gwai.cloud`, localhost) + bắt buộc HTTPS.
- State machine kết nối: NOT_CONFIGURED/CONFIGURED/VERIFIED/AUTH_ERROR/MODEL_ERROR/RATE_LIMITED/GATEWAY_ERROR.
- Endpoint `GET /api/ai/models` + nút Refresh Models (chỉ truy vấn, không suy đoán model).
### Verified (live)
- `gemini-4-carbon` + Anthropic Messages + Bearer: VERIFIED. `gemini-4-argon`/`gemini-3.8-flash`: 403 model_not_allowed với key hiện tại.

## [0.3.0] – 2026-12-12 (Directive 005)
### Added
- Kích hoạt Gemini một bấm: `POST /api/ai/activate` – validate đầu vào → gọi thử tối thiểu (ping, 16 tokens)
  tới gateway thật → chỉ khi thành công (không phải mock) mới lưu key bằng DPAPI, lưu cấu hình,
  đặt GenzShop làm provider mặc định và khởi tạo lại AI Manager ngay (không cần restart).
- `POST /api/ai/disconnect` – xóa key an toàn và bỏ provider mặc định.
- `/api/ai/status` trả thêm `ai_active`, `last_check`, `last_check_ok`.
- Manager hỗ trợ `default_provider`: mọi module AI dùng chung một provider mặc định.
- Giao diện "Cài đặt AI" trong sidebar: nhập key, ẩn/hiện, Base URL, Model, Protocol, nút kích hoạt,
  test, ngắt kết nối, trạng thái, lịch sử token, hạn mức ngày, lịch sử lỗi, thời điểm kiểm tra gần nhất.
- Chỉ báo trạng thái AI trên thanh điều hướng ("● Gemini AI – Đã kết nối" / chưa kết nối).
- Giá trị mặc định điền sẵn: GenzShop Gateway, `https://1gw.gwai.cloud`, `gemini-3.8-flash`,
  Anthropic Messages (`/v1/messages`), có thể sửa.
- Không báo thành công nếu chỉ nhận phản hồi mock; lỗi kích hoạt không ghi đè cấu hình đang chạy.

## [0.2.1] – 2026-12-12 (Directive 004 follow-up)
### Fixed (P0)
- `scoring.py`: input validation (bỏ giá trị ngoài miền, NaN, bool), confidence = độ phủ trọng số ×
  chất lượng provenance × confidence khai báo, compliance gate chặn mock/không quyền/giá âm.
- `profit.py`: `spend` là chi phí (không còn cộng nhầm vào doanh thu); thêm `commission_totals()`
  chống tính trùng hoa hồng; CTR khi có impressions; sample_ok.
- `importer.py`: chống trùng (product_id+platform hoặc name+platform+price), validation khoảng giá trị,
  provenance, chống CSV formula injection cả import và export.
- Local API: kiểm tra Host (chống DNS rebinding), Origin, CSRF (chỉ nhận JSON, ngoại lệ CSV import),
  pairing token chỉ cấp cho origin của Chrome extension.
- API key: DPAPI bắt buộc trên Windows, không còn fallback plaintext âm thầm; `data/secrets/` bị Git ignore.
- Budget: dự toán chi phí trước request + giữ chỗ (reservation) cho request đang chạy.

### Added (research)
- Cập nhật MARKET_RESEARCH, CONSUMER_RESEARCH, COMPETITOR_ANALYSIS, PLATFORM_ALGORITHM_RESEARCH,
  TIKTOK/FACEBOOK/YOUTUBE_GROWTH_STRATEGY, CONTENT_STRATEGY với nguồn công khai có dẫn chứng.

## [0.2.0] – 2026-12-11 (Directive 004)
### Changed
- Scope: chỉ tích hợp GenzShop Gemini API. Muse API đánh dấu OUT OF SCOPE (Muse Studio dùng độc lập);
  TikTok Shop / Shopee API ra khỏi phạm vi hiện tại.
- Viết lại AI Provider Manager: request queue (semaphore), rate limit + honour `Retry-After` khi 429,
  retry chỉ cho lỗi retryable, circuit breaker **theo từng provider**, cache TTL + LRU,
  persistent usage tracking (SQLite), daily budget theo chi phí và số request, phân loại lỗi,
  provider health check, mock response được đánh dấu rõ (`mock=true`).
- Chi phí API chỉ hiển thị khi có đơn giá xác minh; nếu không → **UNKNOWN** (không số giả).
- API key lưu bằng Windows DPAPI (`app/ai/secrets.py`), nhập qua giao diện, chỉ trả về dạng masked.
- Settings có màn hình AI Configuration: Base URL, Key (masked), Model, Protocol, Max tokens,
  Daily cost/request limit, Timeout, Test Connection, API Status, Token usage, Error history.
- Bảng `settings` trong SQLite cho cấu hình AI.

### Security
- Không còn key trong `.env` là đường chính; key không nằm trong frontend/extension/log.
- `.env.example` cập nhật (không giá trị thật).

## [0.1.0] – 2026-12-11
### Added
- Khởi tạo dự án: Flask + SQLite local-first.
- Product database với provenance fields; CRUD, CSV import/export, compare, watchlist.
- Opportunity scoring (0–100) + classification + compliance gate; profit metrics + break-even.
- Experiment tracker + commission ledger (forecast/pending/confirmed/paid).
- AI Provider Manager: GenzShop (Anthropic protocol), Ollama, Mock; retry/backoff,
  circuit breaker, cache, daily budget cap, usage log.
- Dashboard SPA (`public/index.html`).
- Chrome Extension MV3: popup, side panel, options, capture, pairing token, origin validation.
- 19 unit/API tests; smoke test live server.
- Docs: audit, API research, feasibility matrix, PRD, architecture, schema, scoring.

### Security
- `.gitignore` bảo vệ `.env`, DB, cache, venv.
- Không credential trong code/history (đã audit).
