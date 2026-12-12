# CHANGELOG

## [directive-018 checkpoint] – 2026-12-13 (Master Directive 018)
### Fixed (P0 — product acceptance failure)
- Root cause of infinite "Đang tải…" confirmed and fixed: centralized `api()` now validates
  HTTP status/content-type/JSON, and `go()` is a state machine (INITIAL/LOADING/READY/EMPTY/
  ERROR/CANCELLED) with try/catch, 15s hard timeout, generation guard and retry UI.
- API client adds timeout, AbortController, cancellation, error classification (400/401/403/
  404/409/415/422/429/500/503), request ID, idempotency headers for writes, controlled GET retry.
- Commission `adjusted` is now an EVENT, not a settlement state: pending 100k → adjusted 80k
  stays pending (verified revenue 0); a paid 200k → adjusted 150k stays verified 150k.
- EXE bundle now includes `schema.sql`; frozen app writes DB to `%LOCALAPPDATA%\AFFtool`.

### Added
- Native desktop shell (`scripts/desktop_app.py`, PyWebView/WebView2 + waitress), Win32 named
  mutex single instance, geometry memory, allowlisted native bridge.
- Buildable `AFFtool.exe` via `scripts/build_desktop.py` + SHA256SUMS; real screenshots.
- UI shell: collapsible grouped sidebar, light/dark themes, breadcrumb, focus states.
- Code-first evidence-grounded product decision report (no "nên bán" without evidence).
- Watchlist add control + full CRUD/offline E2E; 4 router regression specs.

## [1.0.0-rc1] – 2026-12-12 (Master Directive 017)
### Fixed (P0 — financial integrity)
- Split the single "commission" number into three distinct truths: **Position** (latest state
  per `commission_id`), **Accrual** (verified revenue *change* inside a window, replayed
  state-before vs state-after) and **Cash** (`paid` receipts in the window). `confirmed → paid`
  no longer inflates revenue.
- **Cost events** (`cost_entries` with immutable `incurred_at`) replace cost-inside-snapshot.
  Re-logging views for an old video no longer moves its production cost into the current month;
  editing an amount keeps the original date and writes an audit row.
- Campaign reconciliation invariant enforced and tested: `SUM(campaigns) + unallocated ==
  portfolio` for both accrual revenue and cost.
- Work sessions split proportionally at midnight and window edges; all windows are UTC
  half-open `[start, end)` resolved in `Asia/Ho_Chi_Minh`.
- Unreconciled commissions (no `commission_id`) are quarantined out of verified revenue and
  reported separately with a manual reconcile flow.
- Invalid named period (e.g. `bad`) now returns HTTP 400 instead of silently using all-time.
### Fixed (P0 — Windows runtime)
- Launcher verifies app identity via `/api/health` before opening a browser and refuses to
  launch when the port belongs to a foreign process; `logs/afftool.pid` enforces single instance.
- `stop_afftool.bat` stops only the recorded PID, after confirming it is `python.exe` — never
  kills by port.
- Health probe writes to the real main DB and rolls back (no temp tables); read-only DB is
  reported honestly as not writable.
- Backup/restore use the SQLite Online Backup API with `PRAGMA integrity_check`.
### Fixed (P0 — extension security)
- Replaced unauthenticated pairing with a **one-time 6-digit code**: hashed, 5-minute TTL,
  single use, generated in Settings; exchanged for the persistent token.
- Proxy allowlist: loopback-only base plus endpoint regexes for permitted GET/POST; fails closed.
### Added
- Platform adapters for Shopee VN, TikTok Shop VN, Lazada VN and generic, reading only public
  DOM/meta/JSON-LD. Unknown product IDs/prices are returned empty — never invented. Unit-tested.
- **Work Log** with backend summary that agrees with finance hours, plus timer and manual entry UI.
- **Content Studio**: version history/restore/approve, production checklist (auto-seeded, 12
  steps), asset references (labels/URLs only — media is never stored).
- **Operator decision loop**: log decision → status → measured result, with a review that flags
  "done but unmeasured".
- **Profit scenario** endpoint + UI; every projection is explicitly labelled and all arithmetic
  stays in code.
- **Funnel diagnosis** panel in the Performance screen (weakest stage with real numbers).
- Real-Chromium **Playwright E2E**: 9 core specs + 1 **real MV3 extension** spec
  (unpacked load, pairing, capture, dedupe, no-overwrite, revoke, SW restart, allowlist);
  dedicated CI `e2e` job under xvfb.
- `scripts/package_extension.py` → extension ZIP; `scripts/build_release.py` →
  reproducible release artifact (`git archive` of the exact commit + SHA256SUMS,
  refuses a dirty tree and aborts if a secret/forbidden file is found).
- `scripts/create_shortcuts.ps1` (Desktop + Start Menu, no IDE needed).
- `docs/REAL_DATA_ONBOARDING.md` + `templates/products_import.csv` (20 real products).
- Windows fixes found by real-machine testing: launcher UTF-8 console (cp1252 crash),
  `stop_afftool.bat` block-parsing bug, redirect-safe delay, process-IDENTITY check
  (never kills another python), `-Yes` for unattended restore, ANSI-safe diagnostics.

### Known limits (not claimed as done)
- Gemini/Claude/GPT **live** connection is unverified (no credentials/budget in test env);
  mock providers are labelled `mock_only` and never presented as live.
- Extension capture against real marketplace pages is unverified; adapters are unit-tested only.
- Real market research data (20–100 products) is not fabricated.


## [0.7.0] – 2026-12-12 (Master Directive 016)
### Fixed (P0/P1)
- Profit/hour is now period-scoped: revenue, costs and DATED working hours share the same window;
  `work_sessions` table (product/campaign/content/activity, start/end, minutes). Legacy
  `experiments.hours_spent` is preserved but undated (excluded from period reports).
- Dashboard supports day/week/month/all (Asia/Ho_Chi_Minh) and custom `YYYY-MM-DD..YYYY-MM-DD`.
- Extension writes authenticate centrally in the background worker (pairing token on every write).
- Pairing token persists in local settings → extension survives app restart; `/api/extension/revoke`
  rotates it.
- `/api/extension/capture` dedupes by (platform, product_id) or normalized URL; returns created flag.
- Extension renders untrusted page data with DOM APIs (no `innerHTML`); Vietnamese price parsing
  (thousands/decimal separators, ranges) tested in node.
- `/api/health` reports real version, DB status/writable, AI provider summary, pairing flag (no secrets).
- Weekly review ranks content only from snapshots inside the period.
- `PATCH/DELETE /api/content-items/<id>` return 404 for missing rows.
### Added
- Content versioning: `content_versions` (append-only), list/restore/approve endpoints.
- Calendar day/week/month API + UI page.
- `scripts/` Windows setup/start/stop/diagnose/backup/restore + `run_server.py` launcher
  (single instance, health-gated browser open, 127.0.0.1 only).
- CI workflow `.github/workflows/ci.yml`, `requirements.txt`, extension helper tests.
- Docs: system audit, API/UI test matrix, Windows/extension install guides, real-world acceptance.

## [0.6.0] – 2026-12-12 (Master Directive 015)
### Added
- **AI Affiliate Business OS** architecture docs (architecture, roadmap, workflow, data spec,
  AI operator spec, acceptance criteria, phase reports).
- Command Center: `GET /api/dashboard?period=day|week|month|all` – period-scoped finance,
  profit per working hour, active campaigns, performance summary. UI period filter.
- Viral Intelligence MVP: `viral_references` table + CRUD + analyze (observed engagement computed
  in code; AI returns hypotheses only). UI "Viral" page.
- Performance funnel diagnosis: `GET /api/content-items/<id>/diagnosis` (views→clicks→orders→
  commission→cost) with real numbers and concrete fixes.
- AI Business Operator MVP (`app/operator.py`): daily plan and weekly review from real data,
  optional AI explanation that never invents numbers. UI "AI Operator" page.
### Fixed
- `content_metrics` double-counted cost (spent both as `spend` and `costs`).
- `create_experiment` now persists `campaign_id`.
### Changed
- Action-center logic extracted into `_build_action_center()` (shared by operator, behavior identical).
- `portfolio_finance(conn, since)` supports time windows for both ledger and costs.

## [0.5.3] – 2026-12-12 (Directive 014)
### Removed
- **Muse hoàn toàn khỏi AFFtool**: endpoint `/api/products/<id>/muse`, `muse_prompt()`, nút "Tạo Muse Prompt",
  "Sao chép Muse Prompt", `copyMuse()`, `_lastMuse`, bucket chi phí `muse` trong nghiệp vụ mới.
- Dữ liệu lịch sử KHÔNG bị xóa: `cost_entries.bucket='muse'` → `content_production` và
  `content_performance.cost_muse` → `cost_production` qua data-migration có backup (tổng chi phí không đổi).
  Cột `cost_muse` giữ lại chỉ để đọc dữ liệu cũ.
### Fixed
- Performance snapshot: field không gửi **kế thừa** snapshot trước; `0` là giá trị thật; thiếu dữ liệu = NULL
  (không tự gán 0).
- Đối soát commission: transaction nguyên tử, chống gửi lặp, dòng cũ `superseded_by=<id>`, history hiển thị cả trước và sau.
- CSV export theo campaign: chỉ tính doanh thu/chi phí gắn với campaign; phần chưa gán vào một nhóm `unallocated`;
  chống formula injection; `kind` không hợp lệ → HTTP 400.
- Cost management: 404 khi PATCH/DELETE id không tồn tại; audit trail `cost_audit` cho mỗi lần sửa/xóa.
- `content_metrics` không còn cộng trùng chi phí (spend + costs).

## [0.5.2] – 2026-12-12 (Directive 013)
### Security / correctness
- API từ chối NaN/Infinity/số âm cho mọi trường tiền tệ (`app/validation.py`, HTTP 400).
- Commission history lấy theo `id` xác định; adjusted không vượt số tiền trước đó.
- Tách doanh thu **verified** và **unreconciled** (thiếu `commission_id` không vào doanh thu xác minh).
- Chi phí video là snapshot mới nhất mỗi video – không SUM lịch sử (chống double-count).
- Compliance cưỡng chế ở backend: Decision Engine ghi đè AI; tạo campaign bị chặn → 409.
- Reviews: che dữ liệu cá nhân (regex, không bảo đảm ẩn danh hoàn toàn); chỉ gửi AI khi quyền đã xác minh;
  trả `review_ids_used`.
### Added
- Action Center UI: hoàn thành/bỏ qua/hoãn/đổi ưu tiên/lọc.
- Dashboard hiển thị tài chính thật + "No Data".
- Operations CRUD (PATCH/DELETE affiliate links, campaigns, content items) + danh sách performance.
- Tài liệu: `docs/DIRECTIVE_013_*`, `docs/FINANCIAL_INTEGRITY_AUDIT.md`, `docs/API_ENDPOINT_COVERAGE.md`,
  `docs/BROWSER_E2E_REPORT.md`.

## [0.5.1] – 2026-12-12 (Directive 012)
### Fixed
- `commission_totals`: refunded/cancelled giờ bị LOẠI KHỎI doanh thu (không còn trừ hai lần vào đơn khác).
  Ví dụ: A paid 500k + B refunded 100k, chi phí 150k ⇒ lợi nhuận 350k.
- Hỗ trợ hoàn một phần / điều chỉnh (dòng mới cùng `commission_id`, dòng mới thắng).
- Từ chối NaN/Infinity/số âm trong tính tiền.
- Trend: tính riêng giá/doanh số/hoa hồng cho từng khung 24h/7d/30d; thiếu dữ liệu → UNKNOWN (không giả biến động).
### Added
- `app/finance.py`: Financial Service dùng chung cho Profit, Dashboard, Action Center, AI Decision Engine.
- AI Decision Engine dùng financial facts thật + guard `can_promote`.
- Daily Action Center V3: task_key ổn định, lưu trạng thái (done/snoozed/skipped), ưu tiên, hạn chót.
- Product Hunter UI: bộ lọc đầy đủ, hiển thị nguồn/thời điểm, sửa sản phẩm.
- Operations UI: Affiliate Link Manager, Campaign Manager, Content Calendar, Finance Center.
- Reviews UI + import CSV (dedupe, từ chối mock).
- Giới hạn kích thước request body 5 MB.
- Tài liệu: `docs/GEMINI_400_DIAGNOSTIC_REPORT.md`, `docs/CHROME_EXTENSION_E2E.md`,
  `docs/DEVELOPMENT_ROADMAP.md`, `docs/NEXT_ACTIONS.md`.

## [0.5.0] – 2026-12-12 (Directive 011)
### Fixed (P0)
- `scoring.py`: từ chối NaN/Infinity; `return_risk` ngoài 0–1 không bị ép ngầm; tách
  `completeness` và `reliability`; `high_opportunity` cần dữ liệu thiết yếu; promotion cần quyền đã xác minh.
- `/api/ai/settings`: validate toàn bộ trước khi lưu; request lỗi không đổi credential đang hoạt động.
- `profit.py`: state machine (forecast/pending/confirmed/paid/adjusted/cancelled/refunded);
  chống cộng trùng theo `commission_id`; bucket chi phí; lợi nhuận trước thuế.
- `db.py`: migration cộng dồn có backup, không xóa dữ liệu.
### Added
- Product Hunter V2: bộ lọc server-side, `PATCH /api/products/:id`, `POST /api/products/upsert`,
  `GET /api/products/:id/trend`.
- Consumer Research: `reviews`, phân tích review theo mức bằng chứng.
- Affiliate operations: `affiliate_links`, `campaigns`, `content_items`, `content_performance`, `cost_entries`.
- Commission reconciliation API + `/api/products/:id/profit`.
- Daily Action Center V2: task object (ưu tiên, lý do, phút, hành động tiếp), loại sản phẩm bị chặn.
### Investigated
- Gemini HTTP 400: cùng request, `claude-haiku-4-5`→200 nhưng `gemini-4-carbon`→400 ⇒ lỗi phía gateway
  định tuyến model. **BLOCKED**, không đổi model. Xem `docs/INDEPENDENT_AUDIT_RESPONSE.md`.

## [0.4.0] – 2026-12-12 (Directive 009)
### Added
- **Product Hunter** (`/api/hunter`): xếp hạng cơ hội, compliance gate, confidence, lọc theo nền tảng/tên,
  lịch sử giá/doanh số (`product_history`), so sánh sản phẩm cùng ngành hàng.
- **Consumer Intelligence** (`POST /api/products/:id/consumer`): chân dung, nhu cầu, nỗi đau, rào cản,
  ngôn ngữ khách hàng, FAQ, bằng chứng nội dung; giả thuyết AI tách riêng khỏi kết luận dữ liệu.
- **Content Intelligence** (`POST .../content`): 5 góc, 10 hook, kịch bản 10/20/30s, storyboard, caption,
  CTA, tiêu đề, từ khóa, hashtag, nội dung riêng TikTok/Reels/Shorts; lưu draft (`content_drafts`).
- **Muse Prompt Studio** (`POST .../muse`): prompt ảnh/video, negative prompt, góc quay, ánh sáng,
  chuyển động, timeline 9:16 10 giây; nút sao chép prompt. Không kết nối Muse API.
- **AI Decision Engine** (`POST .../decision`): số liệu tài chính/điểm số do code tính, AI chỉ giải thích
  bằng chứng/rủi ro/độ không chắc chắn.
- **Daily Action Center** (`/api/action-center`): việc ưu tiên, cảnh báo, ngân sách; không hiển thị số liệu giả.
- Mọi phân tích AI lưu vào `ai_analyses` với `data_status = ai_hypothesis` + evidence (dữ liệu đã gửi).
### Fixed
- Gateway allowlist + HTTPS cho mọi đường gửi credential (Settings, Model Discovery, Activation).
- Kiểm tra ngân sách trước request activation; chi phí activation probe được ghi nhận.
- Verification không dùng cache/fallback (`use_cache=False`, `allow_fallback=False`).
- Thay đổi thông số kết nối sẽ vô hiệu hóa trạng thái VERIFIED.
- Model discovery không còn gửi API key tới host chưa được phê duyệt.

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
