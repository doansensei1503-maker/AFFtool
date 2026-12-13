# NEXT GENERATION — CHECKPOINT (Milestone 1–2 xong, 13/12/2026 05:47)

Branch `directive-018`, HEAD trước `5524af9`. Backup: `backups/pre-nextgen-20261213-051951`
(code + `data/affiliate.db`, migration an toàn). 17 file thay đổi cũ được bảo toàn.

## Đã làm — MILESTONE 1 Stabilize & 2 Optimize AI

### Root cause đã xác định (có bằng chứng)
1. **Lãng phí token — phía AFFtool:**
   - `app/__init__.py:ai_analyze` nhúng toàn bộ dict sản phẩm đã `_enrich()` vào prompt.
   - `app/ai/manager.py:_budget_blocked` chỉ check USD; khi `price=None` → `estimate_cost=None`
     → `spent=0` → **budget guard vô hiệu**. Không có token cap/request cap thực thi.
   - `max_retries=2` + `RETRYABLE` chứa `timeout` → timeout có thể tạo retry (gateway có thể
     đã tiêu thụ token). Đã đổi `max_retries=0`, bỏ timeout khỏi RETRYABLE.
   - Không có idempotency backend cho `/api/ai/chat`; click nhiều lần = nhiều outbound call.
2. **Lỗi bấm gửi nhiều lần:** `sendChat()` không có in-flight guard; frontend có 1 handler
   nhưng không chặn re-entry → 10 click = 10 request.
3. **max_tokens mismatch:** bản ghi DB `output_tokens=31542` trong khi cấu hình gửi đi 1200
   → ** Usage bất thường do gateway báo, không phải client đổi tham số**. Không sửa số liệu;
   đã thêm cờ `usage_mismatch` + backfill 11/19 bản ghi lịch sử (giữ nguyên số gốc).
4. **Không phải AFFtool:** 53 request ngày 11/12 và phần lớn 2,33M tokens ngày 12/12 là từ
   key dùng ở nơi khác (Claude Code). Không thể quy lỗi cho AFFtool; benchmark so sánh
   payload offline bên dưới là bằng chứng AFFtool giảm được bao nhiêu.

### File sửa / mục đích
- `app/ai/manager.py`: `usage_mismatch()`, `ai_task_key()`, UsageStore ghi 25 field observability;
  `_budget_blocked(prompt,max_tokens)` với input/output token cap + strict USD; reservation
  chống race; `AIResult.usage/stop_reason/request_id`; no blind retry.
- `app/ai/task_router.py` (mới): LOCAL_ONLY rule engine, recent-history (4), compact_product
  (field-level), trim_context có cờ truncated.
- `app/__init__.py`: `/api/ai/chat` dùng idempotency ledger + mode budget (ECO 4k/800 mặc định)
  + `/calc` local-only + meta logging; AI_SETTING_* thêm daily_input/output_tokens, strict, ai_mode.
- `app/db.py`, `app/schema.sql`: migration additive 20 cột `ai_usage` + bảng `ai_request_ledger`;
  backfill cờ mismatch (không đổi số).
- `public/index.html`: `sendChat` single-flight (`CHAT.state`, AbortController, X-Request-ID),
  hiện ngay câu hỏi, nút Dừng, Enter/Shift+Enter, markdown tables/code, advanced disclosure,
  selector chế độ ECO/BALANCED/DEEP + token caps + strict USD.
- `tests/test_nextgen_token_budget.py` (8 tests), `tests/e2e/ai_connection_center.spec.js` (+1 test click 10 lần),
  `scripts/benchmark_tokens.py`.

### Kết quả
- pytest **191 passed**; E2E **20 passed** (Edge channel do browser cache Playwright mất).
- Benchmark offline cùng câu hỏi hoa hồng: 533 → 116 estimated input tokens (**giảm 78.2%**),
  1416 → 363 bytes. History 4 lượt: 53 tokens thay vì 40 lượt: 552 tokens.
  **Không đạt 90% — không báo cáo 90%.** Chất lượng đầu ra chưa benchmark cùng条件 với baseline.
- Live API **không gọi** trong checkpoint này (theo directive: key đã lộ cần thay trước).
- Screenshot UI mới: `docs/screenshots/directive018_ai_assistant.png`, `..._connection_center.png`.

## CÒN LẠI (bắt đầu từ đây, không đọc lại全流程)
- Milestone 3: AI Workspace hoàn chỉnh (rename/search/xóa hội thoại, attachments local, streaming
  nếu gateway hỗ trợ, stop generation scope). Action Engine (tool registry schema, confirmation).
- Milestone 4: unify sidebar/services; 7 workspace; shared refs Product→Research→Content→Campaign.
- Milestone 5: task queue. Milestone 6: Windows launcher verify + security review + docs.
- Cần người dùng: **thay API key cũ** (đã lộ trong ảnh) trước live acceptance; xác nhận có cho phép
  tối ưu sâu hơn (potential 90%) với cùng bộ câu hỏi benchmark.
- `docs/DIRECTIVE_018_ADDENDUM_ACCEPTANCE.md` đã đính chính EXE verification ở phiên trước.

## Gate 0 — Repository Integrity (13/12/2026)
- Local HEAD trước: `5524af9`; GitHub audit thấy 157 pytest/16 E2E vì mọi thay đổi NextGen
  nằm ở working directory, chưa commit. `origin/directive-018` lúc đó = local.
- Backup `backups/pre-nextgen-20261213-051951` đọc được: products=1, ai_usage=19.
- 17 file Addendum cũ + NextGen được phân loại, quét secret (không có key), commit checkpoint
  `66defdd` (22 file, +1973/-203). Push thành công lên `origin/directive-018` (0/0, không force).
- `pytest.ini` mới ignore `backups/` để tránh trùng module test.

## Gate 1 — Call graph (đã audit, mọi generation đi qua manager)
```
Web UI sendChat / ai_analyze / ai_research / ai_workflow / activation / test-connection
  -> app.config["AI_MANAGER"].complete()  [budget guard + reservation + usage + no blind retry]
  -> GenzShopProvider.complete() -> POST https://1gw.gwai.cloud/v1/messages
Activation probe -> AIProviderManager.complete_probe() (guard riêng, 16 max_tokens, 1 call)
Model discovery / test-connection GET -> urllib read-only (không generation)
Local-only calc / router / context-preview / actions -> no outbound call
```
- Sửa `ai_analyze`: bỏ `_enrich()` full dict, dùng `compact_product()` + ledger idempotency.
- Sửa activation probe: bỏ direct `GenzShopProvider.complete()`, đi qua `complete_probe()`
  (reservation, budget, usage log một lần). Không còn call site nào bypass guard.

## Hoàn thiện Token Optimization / Milestone 3-5
- `task_router.try_local`: tiếng Việt tự nhiên `hoa hồng 12% của 500000`, `lợi nhuận ...`
  tính local, không cần `/calc`, không gọi AI.
- `recent_history`: FULL history trong SQLite; truy xuất last N + đoạn liên quan bằng local
  term matching (Unicode-safe), KHÔNG AI summary, KHÔNG embedding API.
- `app/ai/actions.py`: Tool Registry 9 tool, schema validate, read/write tách biệt,
  write cần `confirm`, chặn field nhạy cảm shell/python/js, tối đa 4 bước/tác vụ.
- API mới: `/api/ai/conversations/<id>/rename|archive|pin`, `DELETE` có confirm,
  `/api/ai/context-preview`, `/api/ai/actions`, `/api/ai/actions/run`,
  `/api/tasks` + status(log) cho queue local/network/ai.
- UI: search, đổi tên, lưu trữ/khôi phục, xóa có xác nhận, context inspector; composer cố định.
- Không streaming (gateway chưa xác nhận hỗ trợ) — KHÔNG tuyên bố có.

## Benchmark offline mở rộng (16 scenario)
`py scripts/benchmark_tokens.py`: baseline 7143 → new 1663 estimated input tokens
(**76.7%** trung bình 12 prompt scenarios; KHÔNG báo 90%). Duplicate submit 2 lần
= 1 outbound call, duplicate_suppressed=True. Local preprocessing ~40ms.
Timeout/gateway mismatch measured bằng guard flags, không gọi live. Cột actual token,
latency gateway, cost, chất lượng model: BLOCKED chờ key mới + phê duyệt budget.

## Trạng thái nghiệm thu
- Milestone 1-2: OFFLINE VERIFIED (200 pytest, 21 E2E sau khi thêm workspace spec).
- Milestone 3-5: IMPLEMENTED + OFFLINE VERIFIED. Không LIVE VERIFIED.
- Milestone 6: PARTIAL→OFFLINE VERIFIED — `py scripts/build_desktop.py` rebuild thành công
  (146 files hashed); EXE chạy một mình chiếm cổng 5010 (PID 8552), `/api/health` ok,
  `/api/ai/conversations|actions|tasks|status` trả 200 (DB local `%LOCALAPPDATA%`, AI chưa cấu hình),
  shutdown sạch port 5010 free. Unsigned (không mua code-signing). Installer/shortcut/uninstaller:
  PARTIAL (release packaging cũ chưa đổi). Không có live AI verification.
- Business acceptance: BLOCKED (không có live API/marketplace data thật).
- Không paid API call; provider vẫn GenzShop/gemini-4-carbon.

### Test commands
```
py -m pytest -q                        # 200 passed
npx playwright test                    # 21 passed (Edge channel)
py scripts/benchmark_tokens.py         # offline, 76.7% estimated reduction
```

## P0 — AI REQUEST LIFECYCLE / SINGLE PIPELINE (13/12/2026 07:05)

### Kiểm toán → gaps đã sửa
- Trước: frontend có single-flight nhưng chỉ 3 state thấp; backend CHƯA có trạng thái tác vụ
  có thẩm quyện, CHƯA có concurrency limit=1, CHƯA phân biệt same-ID/same-payload vs conflict,
  timeout chưa có UNKNOWN, manager có thể fallback âm thầm sang provider khác.
- Sau: `app/ai/task_lifecycle.py` — bảng `ai_task_runs`, 11 state, transition atomic có validate,
  global lock, `begin()` nhận 1 slot; stale >15 phút → UNKNOWN (không kẹt loading).
- `app/__init__.py:ai_chat()` là pipeline DUY NHẤT: VALIDATING→PREPARING→[local] COMPLETED
  hoặc QUEUED→CONNECTING→GENERATING→COMPLETED/FAILED/TIMED_OUT/UNKNOWN. Local-first mở rộng:
  commission/profit/ROI/tìm/sắp xếp/lọc/thống kê/đếm/trùng — không gọi AI.
- `mark_generation()` bảo đảm tối đa MỘT generation call/tác vụ; `allow_fallback=False`
  (không Ollama/Mock/provider khác), `max_retries=0`.
- Request ID trùng + payload khác → 400 INVALID_REQUEST; cùng payload → replay kết quả đã lưu,
  **không cộng token, không tạo bản ghi generation mới**. Không dedupe vĩnh viễn theo nội dung.
- Task-specific caps: chat 1000/500, sản phẩm 2000/800, review 3000/800, content 2000/1200,
  so sánh 3000/1000 — lấy min với chế độ ECO/BALANCED/DEEP.
- Anomaly circuit: `usage_mismatch` hôm nay > `ai_anomaly_ack_count` → chặn generation,
  error USAGE_MISMATCH; endpoint `/api/ai/anomaly/acknowledge` chỉ mở lại sau user xác nhận.
  Không tự retry, giữ nguyên usage gốc.
- API `/api/ai/tasks/active`, `/api/ai/tasks/<id>`, `/api/ai/tasks/<id>/cancel` — poll status
  KHÔNG sinh generation. Frontend khôi phục trạng thái khi mở lại workspace/refresh.

### UI
- Composer cố định; `sendChat()` khóa VALIDATING trước await đầu tiên, disable Gửi, bật Dừng,
  hiển thị user message ngay, spinner + thời gian đã xử lý (không % giả), error class rõ ràng
  với nút Thử lại có kiểm soát; markdown/bảng/code an toàn; usage thu gọn.
- Status header: "Đã lưu cấu hình / Đã xác minh kết nối / provider" — không hiện nhiều provider.
- Cảnh báo key cũ lộ ảnh + hướng dẫn thay; để trống giữ key đã lưu.

### Bằng chứng
- `tests/test_ai_request_lifecycle.py`: 22 tests offline (20 acceptance + 2 bổ sung).
- `py -m pytest -q`: **222 passed**. `npx playwright test`: **21 passed** (5 aicc, 1 workspace).
- `py scripts/benchmark_tokens.py`: 76.7% estimated reduction, 1 outbound cho 2 submit trùng.
- Không paid API call; KHÔNG LIVE VERIFIED; business acceptance vẫn BLOCKED chờ key mới.

### State transition (tóm tắt)
`IDLE → VALIDATING → PREPARING → {COMPLETED(local) | QUEUED → CONNECTING → GENERATING → COMPLETED|FAILED|TIMED_OUT|UNKNOWN|CANCELLED}`; terminal → IDLE.

Commit P0: xem git log trên `directive-018`.

### Windows Release sau P0
`py scripts/build_desktop.py` chạy lại thành công (146 files, unsigned). EXE chạy đơn lẻ,
chiếm cổng 5010, `/api/health`=200, `/api/ai/tasks/active`=`IDLE`, `/api/ai/actions`=200,
`/api/ai/status`=200; shutdown sạch (port free). Không có paid call. Chưa ký code signing.

## P0 Independent Audit Correction (sau 2f7ce4e)

### Root cause đã sửa
- Cancel lifecycle: Task ID/Request ID sinh sau một số thao tác UI; `stopChat()` chỉ abort fetch,
  không gửi cancel backend; callback muộn vẫn có thể render final message. Nay sinh ID trước
  outbound, lưu ngay, cancel qua backend + xác nhận transport, callback cũ bị vô hiệu bằng
  `CHAT.requestId`.
- Backend: `finish()` lưu state/result/error riêng lẻ; terminal bị callback muộn ghi `FAILED`;
  stale 15 phút bị coi là gateway đã dừng; slot release quá sớm. Nay `finish()` atomic,
  terminal immutable, thêm `CANCELLING`/`RECONCILING`, cancel giữ slot đến reconcile,
  timeout/network → `UNKNOWN` kèm risk note, không tự retry.
- Generation timing: `GENERATING` từng được gọi sau `complete()`. Nay chuyển trạng thái ngay
  trước outbound; `generation_calls` chỉ tăng khi `will_generate()` xác nhận cache miss +
  provider sẵn sàng + budget/breaker cho phép. Cache hit/budget block/local task → 0.
- Single pipeline: `complete()` mặc định `allow_fallback=False`; `ai_analyze()` đi chung
  lifecycle, prefer `genzshop`, cache key gồm data version/model/prompt version/scope.
- Payload budget: trước đây chỉ trim context rồi nối system + question. Nay đo toàn bộ prompt
  cuối bằng conservative estimate; vượt cap → `TOKEN_LIMIT` trước outbound. Đây là ước tính,
  không phải hard cap tokenizer tuyệt đối.
- Budget admission: `_budget_blocked()` + `_reserve()` tách rời. Nay `admit()` check+reserve
  trong một critical section; `settle()` persist usage rồi release; timeout giữ reservation;
  thiếu một trong hai bảng giá → cost UNKNOWN, không phải 0; lỗi đọc usage DB → fail-closed.
- Anomaly circuit: đếm theo ngày/count dễ reset qua midnight/restart. Nay lưu anomaly ID đã
  xem xét trong settings; mọi bản ghi chưa ack chặn generation, ack đúng ID mới mở.
- Idempotency: `begin()` ưu tiên Request ID/fingerprint trước global busy; cùng ID/payload khác
  → `INVALID_REQUEST`; cùng ID/completed → replay. `ai_analyze()` không dedupe chỉ theo
  product ID + question.

### State transition mới
`IDLE → VALIDATING → PREPARING → {COMPLETED(local) | QUEUED → CONNECTING → GENERATING →
COMPLETED | FAILED | CANCELLING → CANCELLED | RECONCILING → UNKNOWN}`;
uncertain timeout/network → `UNKNOWN` (giữ reservation, không retry). Terminal không ghi đè.

### Bằng chứng offline
- Targeted: `py -m pytest tests/test_p0_audit_correction.py tests/test_ai_request_lifecycle.py -q`
  (fixture stub, 0 paid call).
- Full regression cuối: `py -m pytest -q` → **236 passed** (sau khi frozen code).
- EXE rebuild: `py scripts/build_desktop.py` → 146 files hashed; smoke test 4 endpoint
  `/api/health`, `/api/ai/tasks/active`, `/api/ai/status`, `/api/ai/actions` → 200 hết;
  shutdown sạch. (Checkpoint cũ ghi `/api/actions` là nhầm tên endpoint.)
- E2E: `npx playwright test --workers=1 --reporter=line` → **22 passed** (serial, DB fixture dùng chung).
  Parallel run có thể lệch do chia sẻ DB; isolated rerun (`router` 4 passed; `extension`+`aicc` 6 passed)
  xác nhận không có lỗi ứng dụng. GitHub ghi 21 passed là full-suite cũ; bản này có 22 spec.
- Không LIVE VERIFIED. Không paid generation. Key đã lưu được giữ qua migration/build; key cũ
  lộ vẫn cần người dùng thay trước live acceptance.

## PRODUCT & UX REFOUNDATION — Gate A/B/C/D/E (13/12/2026)

### Gate A — Kiểm kê trước thay đổi
- 17 route/menu cũ trong `public/index.html`: actions, dashboard, products, hunter, operations,
  performance, calendar, operator, viral, reviews, worklog, studio, ai, settings (15 view functions)
  cộng compare/watchlist/profit (tổng 17 mục điều hướng theo audit). Ảnh thật trước đổi:
  `docs/screenshots/before/` (1280x720, 1366x768, 1920x1080, scaling 125%/150%, light/dark).
- Pain points xác nhận bằng ảnh/DOM: title và sidebar "Món Đáng Mua"; AI nằm nhóm Hệ thống;
  AI Assistant tách AI Operator; người dùng chọn checkbox ngữ cảnh thủ công; không có result panel;
  route `research/catalog/content/performance` mới trả lỗi NOT_FOUND (ảnh baseline `view-*-1366x768.png`).

### Capability mapping (không mất nghiệp vụ)
| Cũ | Mới | Ghi chú |
|---|---|---|
| Việc hôm nay + Command Center | Tổng quan | read-only, local metrics |
| Product Hunter, Reviews, Viral, Market/Customer/Competitor Research | Nghiên cứu | 5 section; import/capture; source+timestamp |
| Products, Watchlist, Compare, Profit Calculator (product scope) | Sản phẩm | watchlist là filter, compare theo checkbox |
| Content Studio, Content Calendar, Campaign | Nội dung | draft/campaign/calendar aggregate |
| Performance, Profit Calculator (portfolio scope) | Hiệu suất | finance integrity giữ nguyên |
| AI Assistant + AI Operator | AFFtool AI | standalone + embedded companion, chung task state |
| Operations, Work Log, Automation | Tác vụ | alias route `tasks` → `operations` |
| Cài đặt AI | Cài đặt | không đổi auth, chỉ đổi nhãn |

### Gate B — Product architecture / rebranding
- Title/sidebar/AI header/system prompt/desktop window title/extension manifest+popup+options+sidepanel:
  dùng AFFtool / Affiliate Intelligence / AFFtool AI / AFFtool Companion.
- Prompt version bump `afftool-prompt-v3`; không xóa nội dung người dùng chứa tên cũ.
- Nav mới: 5 mục nghiệp vụ + 4 tiện ích (AI, Tác vụ, Cài đặt, Tìm kiếm). Route cũ giữ internal
  (`hunter`, `studio`, `operator`, `performance-legacy`, `watchlist`, `compare`, `profit`, …).

### Gate C — Core workspaces
- `public/index.html`: thêm `overview`, `research`, `catalog`, `content`, `performance` (read-only
  aggregate); `/api/research/summary` mới là endpoint chỉ đọc, không sinh AI.
- Research có 5 section, hiển thị missing data thay vì số giả; Products có compare/watchlist/contextual
  actions; Content và Performance dùng service/finance hiện có.

### Gate D — AI experience
- Standalone `ai` view: conversation sidebar, composer, skills, context chips tự nhận diện, result panel
  có collapse/expand/fullscreen, lưu báo cáo local. Giữ nguyên DOM contract E2E (`#chat-*`, "Đã lưu trữ").
- Embedded companion: open từ topbar/bất kỳ workspace, ngữ cảnh tự lấy từ route/product đang mở,
  elevation sang full-screen không gửi lại request, dùng chung conversation/task state.
- `sendChat(inputSel)` single-flight giữ nguyên; context chips là checkbox `.chat-ctx` nên vẫn tương
  thích API context cũ. Mở panel/view không gọi `/api/ai/chat`.

### Gate E — Browser Companion
- `extension/manifest.json` v1.1.0, sidePanel API, read-only default, tab source hiển thị rõ.
- Side panel design system đồng nhất, tabs Trang/Sản phẩm/Hỏi AI/Kết nối, compare multi-tab,
  pairing token, revoke từ app core.
- Bridge fail-closed allowlist + schema validation bổ sung trong `extension/background.js`;
  payload capture đã validate name/price/commission/url; không lưu provider key trong extension.

### Gate F — Acceptance evidence
- Script chụp ảnh thật: `scripts/capture_product_ui.js`, `scripts/capture_extension_ui.js`.
- Kiểm tra UI tự động: `scripts/verify_refoundation.js` (nav 9 nút, 5 route READY, 0 AI call khi mở,
  companion+elevation, context chips=2 khi ở AI workspace, 0 console error).
- Ảnh thật: `docs/screenshots/before/` và `docs/screenshots/after/` (1280x720, 1366x768, 1920x1080,
  125%/150% scaling, light/dark, AI full-screen, AI side panel),
  `docs/screenshots/after/extension-side-panel-1280x800.png`.
- Step count trước/sau (không tính cấp quyền/xác nhận/dữ liệu còn thiếu):
  mở AI theo ngữ cảnh 3 → 1 (nút ✧ trên topbar, ngữ cảnh tự nhận); lưu sản phẩm đã nhận diện
  2 → 1 (nút "Đọc và lưu" trong Companion); so sánh sản phẩm đã chọn 3 → 1 (checkbox + "So sánh");
  tạo nội dung từ hồ sơ sản phẩm 4 → 2; tính lợi nhuận 3 → 1; tìm sản phẩm 3 → 1 (Ctrl+K);
  gửi chat 1 → 1 nhưng chặn re-entry (10 click vẫn 1 request).
- Test commands/results:
  - `py -3 -m pytest -q` → **236 passed**.
  - `npx playwright test --workers=1 --reporter=line` → **26 passed** (22 cũ + 4 refoundation;
    ai_connection_center cập nhật theo chip động).
  - `npx playwright test --project=extension --workers=1 --reporter=line` → **1 passed**.
  - `py -3 scripts/build_desktop.py` → bundle 146 files hashed; EXE smoke 5 endpoint
    (`/api/health`, `/api/ai/tasks/active`, `/api/ai/status`, `/api/ai/actions`,
    `/api/research/summary`) → HTTP 200 hết.
  - `node scripts/verify_refoundation.js` → 0 AI call khi mở giao diện, 0 console error.
- Security review thủ công: extension dùng activeTab/scripting, không cookie/password/token;
  bridge fail-closed + origin loopback + schema validation; provider key không lưu trong extension;
  không gọi paid API trong development. Không dùng native messaging (không cần cho packaging hiện tại).
- Blockers / chưa hoạt động: chưa LIVE VERIFIED với provider thật (key cũ cần thay); market/customer/
  competitor chưa có nguồn tự động hợp lệ nên UI hiển thị missing data và import/capture thay vì số giả;
  attachment file trong AI composer chưa triển khai; dark mode extension chưa toggle trong side panel.

## MANDATORY AI EFFICIENCY & UX ACCEPTANCE (13/12/2026)

### Nguồn cấu hình AI (audit runtime)
- `scripts/audit_ai_config.py` (mới) in ra nguồn cấu hình, **không in giá trị key**.
- Development shell: không có biến môi trường provider nào (`GENZSHOP_API_KEY`, `ANTHROPIC_API_KEY`,
  `OPENAI_API_KEY`, `GEMINI_API_KEY` đều absent). Runtime lấy key từ
  `data/secrets/genzshop_api_key.bin` (DPAPI) và settings `ai_*` trong `data/affiliate.db`.
- Desktop runtime dùng cùng `create_app()`/secret path; Browser/Extension không chứa provider key,
  chỉ pairing token. Browser UI không có trường key trong chat; settings hiển thị mask, để trống giữ key cũ.
- Một `AIProviderManager` duy nhất tại `app.config["AI_MANAGER"]` (`create_app` → `rebuild_ai()` khi
  đổi cấu hình). Không tạo manager riêng cho AI Workspace/Companion/Extension.

### Gap đã sửa (chỉ phần còn thiếu)
- `app/intelligence.py:analyze`: gọi `manager.complete` với `prefer="genzshop"`,
  `allow_fallback=False`, `use_cache=True`, meta đầy đủ — mọi research/product/content analysis
  đi chung single gateway.
- `app/ai/manager.py:complete`: thêm `max_input_tokens` — kiểm tra **toàn bộ payload cuối cùng**
  (system + question + context) trước cache/provider/reservation. Giới hạn theo tác vụ:
  chat = `min(mode.input, cap_in)`, analyze = 3000, intelligence = 4000. Không có outbound call
  khi vượt cap.
- `app/ai/manager.py:build_manager_from_env` và `.env.example`: fallback env đồng nhất
  30 requests/ngày, 60.000 input tokens/ngày, 24.000 output tokens/ngày. User settings trong DB
  vẫn ưu tiên, không bị ghi đè.

### Cơ chế đã có, đối chiếu trực tiếp
- `sendChat(inputSel)`: `chatState("VALIDATING")` trước await đầu tiên; `BUSY_STATES` chặn Enter/click;
  task/request ID tạo trước request; 10 click vẫn 1 request. Không auto retry (`max_retries=0`,
  timeout không nằm trong `RETRYABLE`). `allow_fallback=False` mọi call site.
- Cancel: `stopChat()` gửi `/api/ai/tasks/<task_id>/cancel` rồi `/transport-cancelled`; UI nói rõ
  gateway có thể vẫn sinh token, không tuyên bố đã dừng sinh. Late response → UNKNOWN, không lưu final.
- Local `/calc`, rule engine, local search: `provider=local`, 0 outbound. Cache hit: `cached=true`,
  0 outbound. Anomaly/usage mismatch persistent qua day rollover/restart. Cost unknown = `None`, không phải 0.
- Concurrency=1 (`threading.Semaphore(1)`), atomic admission (`BEGIN IMMEDIATE`), reservation giữ khi
  transport outcome không xác định.

### Nghiệm thu offline
- Targeted: `py -3 -m pytest -q tests/test_nextgen_token_budget.py tests/test_p0_audit_correction.py tests/test_ai_request_lifecycle.py`
  → **48 passed** (gồm test full-payload cap mới).
- E2E mới: `tests/e2e/ai_efficiency_acceptance.spec.js` (4 tests) → **4 passed offline**:
  không AI call khi mở workspace/AI/settings; 1 click = 1 task = 1 response; Enter bị khóa;
  `/calc` local; nút Dừng gửi đúng Task ID.
- Full test: `py -3 -m pytest -q` → **237 passed**;
  `npx playwright test --workers=1 --reporter=line` → **30 passed** serial.
- Request log E2E: `chat_post=1`, `cancel_post=1`, `ai_test_post=0`, `ai_activate_post=0`
  (các test khác chặn request bằng Playwright route nên không xuất hiện trong server log).
- EXE: rebuild → 146 files hashed; smoke 4 endpoint HTTP 200. Không paid API, không LIVE VERIFIED.

## Final correction — P0 persistence, results storage and local research (2026-12-13)

### Root cause đã sửa
- Reservation là dict RAM trong `AIProviderManager`; mất khi rebuild/restart, không có Task ID/Request ID,
  và reconcile endpoint không biết phải giải phóng hold nào. Giờ `ai_reservations` trong SQLite lưu
  `reservation_id`, `task_id`, `request_id`, estimated cost (NULL = UNKNOWN), input/output tokens,
  trạng thái uncertain và thời điểm settle. Mọi admission đi qua một policy chung trong
  `AIProviderManager._admission_error()`, được thực thi nguyên tử trong `UsageStore.reserve()`.
- Không có startup recovery: task `GENERATING` cũ chiếm slot vĩnh viễn. `task_lifecycle.recover_startup()`
  chuyển mọi task HELD khi boot sang `UNKNOWN`, giữ reservation nhưng đánh dấu uncertain; không retry,
  không giả vờ gateway đã dừng. `create_app()` gọi recovery trước khi phục vụ request.
- Activation probe có pre-check riêng. Đã bỏ pre-check; `complete_probe()` dùng cùng `admit()`,
  cùng global semaphore và cùng policy budget.
- Khi usage không đo được (timeout/network, mismatch hoặc thiếu token telemetry), reservation không được
  tự giải phóng. Chỉ `/api/ai/tasks/<id>/reconcile` với `confirm: true` mới release hold tương ứng.
- Báo cáo AI từng lưu vào một key localStorage duy nhất và bị cắt 4000 ký tự. Giờ bảng
  `ai_saved_results` lưu full content, đầy đủ result/conversation/task/request/entity refs, source,
  data_version và created_at. `/to-draft` tạo bản ghi `content_drafts` thật với `script` là toàn bộ nội dung.
- Research Workspace trước đây chỉ hiển thị dữ liệu local mà không có quy trình rõ ràng. Endpoint
  `/api/research/local-report` thu thập products/reviews/product_history/ai_analyses thật, chống trùng
  theo tên+platform, trả `data_status=PARTIAL` và limitation rõ ràng; không gọi AI, không tạo dữ liệu giả.

### Files/functions chính
- `app/schema.sql`: `ai_reservations`, `ai_saved_results` và index.
- `app/ai/manager.py`: `UsageStore.admission_snapshot/reserve/settle_reservation/reservations_for/
  mark_reservations_uncertain`; `AIProviderManager._admission_error/admission_error/admit/settle/
  release_uncertain/release_task_reservations/mark_task_reservations_uncertain`;
  `_call_with_retry()` và `complete_probe()` gắn Task ID/Request ID và giữ hold khi usage unknown.
- `app/ai/task_lifecycle.py`: `recover_startup()`, `bind_reservation()`, `TaskRun.public()` trả reservation_id.
- `app/__init__.py`: startup recovery; binding reservation trong chat/analyze; reconcile release;
  saved-results GET/POST/GET-id/to-draft; research local report; bỏ pre-check activation.
- `tests/test_p0_audit_correction.py`, `tests/test_ai_saved_results.py`: regression offline cho restart,
  reconcile, unknown usage, two reports và draft thật.

### Trạng thái kiểm thử
- P0 + storage targeted: xác nhận offline, không gọi provider thật.
- Full pytest và E2E/c packaging được cập nhật ở phần tổng kết cuối sau khi UI/extension hoàn tất.

## Intelligence & Simplicity Upgrade — hoàn tất vòng này (2026-12-13 10:12)

### Đã làm
- **Desktop P0**: `scripts/afftool.spec` dùng `console=False`; `scripts/desktop_app.py` mở đúng `APP_URL`
  (`/`), không mở `/api/health` dưới dạng trang và không gọi Chrome. EXE đóng gói luôn dùng cố định
  `127.0.0.1:5010` (biến `AFFTOOL_PORT` chỉ có tác dụng khi chạy source/dev). Installer mới
  `scripts/install_windows.ps1` chép bundle tới `%LOCALAPPDATA%\Programs\AFFtool`, tạo shortcut Desktop
  và Start Menu trực tiếp tới `AFFtool.exe`, không chép/xóa `%LOCALAPPDATA%\AFFtool`.
- **AI hai chế độ**: AI Workspace có "Hỏi AI" và "Nghiên cứu sâu", dùng chung `/api/ai/chat`,
  provider, conversation store, lifecycle và budget. Chế độ sâu thêm evidence local có `data_version`,
  sample size, coverage và missing data; scope rộng bắt xác nhận trước khi gửi. Không có AI call khi mở UI.
- **Workflow tích hợp**: `app/ai/task_router.py` thêm 7 template local; `POST /api/research/workflow`
  điều phối Goal → Sources → Collect → Normalize → phân tích local → Report → Business Actions,
  lưu tiến độ vào `agent_tasks`, ghi log từng bước, thu thập nguồn song song bằng thread local,
  lưu báo cáo đầy đủ vào `ai_saved_results` với `research_id`, không generation call. UI Research giờ
  có một ô mục tiêu và một nút thực hiện chính.
- **Product Intelligence**: `app/scoring.py` đổi trọng số theo directive (Nhu cầu 25%, Lợi nhuận 20%,
  Chất lượng 20%, Nội dung 15%, Cạnh tranh 10%, Tin cậy 10%), cho phép override qua `weights=`,
  chuẩn hóa lại và trả `weights_used`; vẫn giữ diagnostic `conversion` cho caller cũ.
- **UI race**: stale route callback trong `go()` không còn ghi đè trạng thái route mới.
- **Extension**: manifest xin quyền `tabs` cần thiết cho so sánh nhiều tab được cấp quyền; sidepanel
  JS đã tách file, không inline handler; unit test extension pass.
- **Docs**: `docs/WINDOWS_INSTALL_GUIDE.md` cập nhật quy trình EXE/installer/extension; release zip
  đổi tên thành `afftool-companion-extension-*.zip`.

### Files/functions chính
- `scripts/desktop_app.py`, `scripts/afftool.spec`, `scripts/install_windows.ps1`,
  `scripts/create_shortcuts.ps1`, `scripts/build_release.py`.
- `app/__init__.py`: `/api/research/workflow`, mode `deep_research` trong `/api/ai/chat`.
- `app/ai/task_router.py`: `WORKFLOW_TEMPLATES`, `match_workflow()`.
- `app/scoring.py`: `quality_component()`, `resolve_weights()`, `score_product(weights=...)`.
- `public/index.html`: mode toggle, scope confirmation, Research workflow UI, `runWorkflow()`.
- `tests/test_ai_saved_results.py`, `tests/test_p0_audit_correction.py`, `tests/test_core.py`,
  `tests/e2e/ai_workspace.spec.js`, `tests/e2e/product_refoundation.spec.js`.

### Nghiệm thu
- `pytest tests -q`: **245 passed**.
- `npx playwright test --workers=1 --reporter=line`: **37 passed**.
- `npm run test:ext`: tất cả unit test extension pass.
- EXE build: `scripts/build_desktop.py` → 147 files hashed; bootloader `runw.exe` (không CMD).
- Installer chạy thật; shortcut Desktop/Start Menu trỏ thẳng `AFFtool.exe`.
- EXE chạy thật với `AFFTOOL_PORT=5011` trong env vẫn lắng nghe `127.0.0.1:5010`, health trả
  `app=afftool`, DB writable; có cửa sổ "AFFtool · Affiliate Intelligence 1.0.0-rc1"; không có
  tiến trình Chrome mới. Ảnh cửa sổ: `docs/acceptance/desktop_runtime_5010.png`.
- Không gọi paid API; mọi stub đều offline.

### Giới hạn còn lại
- Chưa có marketplace API/nguồn thị trường được cấp quyền nên market/competitor luôn gắn `PARTIAL`
  và không hiển thị search volume/doanh số giả.
- "Nghiên cứu sâu" hiện là local-first synthesis với tối đa 1 generation call; chưa thực hiện multi-step
  deep research có ngân sách riêng được phê duyệt.
- Workflow chưa tự động save product/schedule content; các bước business là đề xuất và dùng hành động
  có sẵn trong Products/Content để tránh thao tác trái phép.
- Chưa đo được xuất browser companion trong cửa sổ WebView thật (chỉ có screenshot cửa sổ desktop).

