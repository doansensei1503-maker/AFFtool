# CHANGELOG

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
