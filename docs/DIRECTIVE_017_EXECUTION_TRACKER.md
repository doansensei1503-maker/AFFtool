# DIRECTIVE 017 — EXECUTION TRACKER

Baseline: `6446c58` (branch `directive-016`). App version hiện tại: `0.8.0`.
Cập nhật: 2026-12-12. Trạng thái hợp lệ: NOT_STARTED / IN_PROGRESS / IMPLEMENTED / TESTED / ACCEPTED / BLOCKED / FAILED.

| Task | Phase | Priority | Description | Backend | Frontend | Test | Acceptance | Evidence / Remaining |
|---|---|---|---|---|---|---|---|---|
| FIN-001 | 1 | P0 | Current position vs Accrual flow vs Cash flow (state-before/after replay) | PASS | PASS | PASS | TESTED | `app/finance.py: commission_position/period_flows`; `tests/test_financial_integrity.py` (confirmed→paid adds cash, zero accrual). Remaining: E2E browser verify. |
| FIN-002 | 1 | P0 | Cost Event Model: snapshots → one cost event per video/bucket, correction keeps incurred_at | PASS | PASS | PASS | TESTED | `app/db.py:_backfill_video_cost_events`, `app/__init__.py:_record_video_costs_once`; snapshot test không nhân đôi/dời tháng. |
| FIN-003 | 1 | P0 | Campaign reconciliation: campaigns + unallocated == portfolio (revenue & costs) | PASS | PASS | PASS | TESTED | `campaign_finance(since,until)` + TOTAL row in CSV export; test invariant 350k/25k. |
| FIN-004 | 1 | P0 | Work sessions split across midnight/period boundaries; UTC half-open `[start,end)` Asia/Ho_Chi_Minh | PASS | PASS | PASS | TESTED | `app/timeutil.py`, `hours_in_period` proportional overlap; 23:00→01:00 & boundary tests. |
| FIN-005 | 1 | P0 | Atomic `update_cost`/`delete_cost` + `cost_audit`; reject `cost_muse` HTTP 400; NaN/non-VND/bad-date rejected | PASS | PASS | PASS | TESTED | `_cost_payload`, `with c:` transactions; invalid PATCH leaves row+audit untouched. |
| FIN-006 | 1 | P0 | Single financial source across Dashboard/Finance/Campaign/Performance/Operator/Export | PASS | PASS | PASS | TESTED | All screens call `app/finance.py`; export `period=` scoped. Remaining: visual browser pass. |
| RUN-001 | 2 | P0 | Launcher identity via `/api/health`, PID file single-instance, no browser on foreign process | PASS | N/A (bat) | PASS | TESTED | `scripts/run_server.py:is_afftool/write_pid`; `tests/test_runtime_safety.py`. |
| RUN-002 | 2 | P0 | Safe `stop_afftool.bat` (PID file + python verification, never port kill) | PASS | N/A | PASS | TESTED | Script reads `logs/afftool.pid`, verifies python, graceful→force; test asserts no netstat/:5000. |
| RUN-003 | 2 | P0 | Health check: real main-DB write probe with rollback (no temp tables) | PASS | PASS | PASS | TESTED | `health()` INSERT+raise rollback; test asserts writable + no probe row left. |
| RUN-004 | 2 | P0 | SQLite Backup API backup/restore + integrity_check | PASS | N/A | PASS | TESTED | `scripts/backup_database.ps1`, `restore_database.ps1` use `Connection.backup`; snapshot test. |
| RUN-005 | 2 | P1 | Setup/start shortcuts, diagnostics script | PASS | PARTIAL | PARTIAL | IMPLEMENTED | `setup_windows.ps1`, `start_afftool.bat`, `diagnose_afftool.ps1` exist; Windows GUI shortcut not packaged yet. |
| EXT-001 | 3 | P0 | One-time pairing code (hash-only, 5-min TTL, single-use) + revoke rotation | PASS | PASS | PASS | TESTED | `/api/extension/pair-code`, `/api/extension/pair`; Settings UI + Options UI; replay/expired/wrong-code tests. |
| EXT-002 | 3 | P0 | Extension proxy allowlist: loopback only + read/write endpoint patterns, fail-closed | PASS | PASS | PASS | TESTED | `extension/background.js: apiUrl/patternAllowed`; `tests/extension_background.test.js` (non-loopback & non-allowlisted blocked, zero fetch). |
| EXT-003 | 3 | P1 | Platform adapters Shopee/TikTok/Lazada/Generic with product_id/price fidelity | PARTIAL | PARTIAL | PARTIAL | IMPLEMENTED | `extension/common.js: detectPlatform/parsePrice/scrapeActiveTab` generic; dedicated per-platform DOM adapters NOT_STARTED — do not claim full support. |
| EXT-004 | 3 | P1 | Capture preview/edit/dedupe/upsert/watchlist/quick-analyze | PASS | PASS | PASS | TESTED | Capture dedupe tests; preview DOM-safe (textContent). Remaining: live-site capture verification. |
| AI-001 | 8 | P0 | AI status machine: mock_only vs live VERIFIED; fix `health().get("providers")` mock-blind checks | PASS | PASS | PASS | TESTED | `ai_status_dict()` used everywhere; health cache 30s fixes Ollama probe slowness (8s→0s). Live Gemini verification: BLOCKED (no budget/credentials in tests). |
| AI-002 | 8 | P1 | Operator daily/weekly with previous-window comparison; decisions table | PASS | PARTIAL | PASS | IMPLEMENTED | `weekly_review` + `previous_window`; `operator_decisions` schema. UI panel exists; measured-result workflow UI pending. |
| UI-001 | 9 | P1 | Work Log timer/manual/history UI | PARTIAL | PARTIAL | PARTIAL | IN_PROGRESS | Backend `/api/work-sessions` + overlap list PASS; full timer UI pending verification. |
| UI-002 | 9 | P1 | Content versions/restore/approve, production checklist, assets UI | PARTIAL | PARTIAL | PARTIAL | IN_PROGRESS | Backend versions PASS (tests); checklist/assets UI pending browser pass. |
| TEST-001 | 10 | P0 | Unit/API/financial/security/JS tests; CI | PASS | N/A | PASS | TESTED | 132 pytest + extension_common + extension_background Node tests pass locally. CI: see GitHub Actions on push. |
| TEST-002 | 10 | P1 | Browser E2E (Playwright/Chromium) | NOT_STARTED | — | NOT_STARTED | BLOCKED* | *Blocked pending browser-download permission in this environment; evaluate in CI. Not claimed as passed. |
| TEST-003 | 10 | P1 | Chrome Extension E2E (persistent context) | NOT_STARTED | — | NOT_STARTED | BLOCKED* | Same as TEST-002; unit-level background/common tests PASS. |
| TEST-004 | 10 | P1 | Windows runtime + backup/restore + migration test | PASS | N/A | PASS | TESTED | `test_runtime_safety.py`; muse migration + video-cost backfill idempotent. |
| BIZ-001 | 11 | P1 | 30-step business workflow acceptance (fixture) | PASS | PARTIAL | PASS | TESTED | `test_business_workflow_end_to_end` (product→campaign→content→commission→cost→profit→export→calendar). Live/reality acceptance pending real data. |
| REL-001 | 12 | P1 | RC packaging: guides, tracker, acceptance doc, known issues | PARTIAL | FAIL | PARTIAL | IN_PROGRESS | This tracker created. Pending: `DIRECTIVE_017_RELEASE_ACCEPTANCE.md`, extension ZIP script, final docs sync, version bump to 1.0.0 RC after E2E. |

## Ghi chú trung thực (không tuyên bố quá mức)

- Gemini Live: **BLOCKED** trong môi trường test — không dùng mock để giả vờ đã kết nối.
- Browser/Extension E2E với Chromium thật: **BLOCKED*** cho đến khi cài được Playwright browsers (đánh giá lại trên CI).
- Dữ liệu nghiên cứu thật 20/100 sản phẩm: **DATA COLLECTION BLOCKED** — không tạo dữ liệu giả.
- Platform adapters chuyên biệt (EXT-003): mới generic; chưa tuyên bố hỗ trợ đầy đủ từng nền tảng.

## Checkpoint hiện tại

- Phase 1 (FIN-001..006): TESTED.
- Phase 2 (RUN-001..004): TESTED; RUN-005 IMPLEMENTED.
- Phase 3 core (EXT-001/002/004): TESTED; EXT-003 IN_PROGRESS.
- Tiếp tục: adapter từng nền tảng → UI Work Log/Content Studio verification → Playwright E2E trên CI → RC packaging (Phase 12).
