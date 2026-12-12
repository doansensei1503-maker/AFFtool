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
