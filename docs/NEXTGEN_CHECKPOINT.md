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
