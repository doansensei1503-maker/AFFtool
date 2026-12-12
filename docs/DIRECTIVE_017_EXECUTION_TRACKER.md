# DIRECTIVE 017 — EXECUTION TRACKER

Baseline: `6446c58` (branch `directive-016`). App version hiện tại: `1.0.0-rc1`.
Cập nhật: 2026-12-12. Trạng thái hợp lệ: NOT_STARTED / IN_PROGRESS / IMPLEMENTED / TESTED / ACCEPTED / BLOCKED / FAILED.

| Task | Phase | Priority | Description | Backend | Frontend | Test | Acceptance | Evidence / Remaining |
|---|---|---|---|---|---|---|---|---|
| FIN-001 | 1 | P0 | Current position vs Accrual flow vs Cash flow (state-before/after replay) | PASS | PASS | PASS | ACCEPTED | `app/finance.py: commission_position/period_flows`; `tests/test_financial_integrity.py`; E2E pending→confirmed→paid = 100k once. |
| FIN-002 | 1 | P0 | Cost Event Model: snapshots → one cost event per video/bucket, correction keeps incurred_at | PASS | PASS | PASS | ACCEPTED | `app/db.py:_backfill_video_cost_events`, `app/__init__.py:_record_video_costs_once`. |
| FIN-003 | 1 | P0 | Campaign reconciliation: campaigns + unallocated == portfolio (revenue & costs) | PASS | PASS | PASS | ACCEPTED | `campaign_finance(since,until)` + TOTAL row in CSV; invariant tests. |
| FIN-004 | 1 | P0 | Work sessions split across midnight/period boundaries; UTC half-open `[start,end)` Asia/Ho_Chi_Minh | PASS | PASS | PASS | ACCEPTED | `app/timeutil.py`, `hours_in_period`; boundary tests; summary API + E2E. |
| FIN-005 | 1 | P0 | Atomic cost update/delete + audit; reject `cost_muse`; NaN/non-VND/bad-date rejected | PASS | PASS | PASS | ACCEPTED | `_cost_payload`, `with c:` transactions. |
| FIN-006 | 1 | P0 | Single financial source across Dashboard/Finance/Campaign/Performance/Operator/Export | PASS | PASS | PASS | ACCEPTED | All screens call `app/finance.py`; E2E finance render. |
| RUN-001 | 2 | P0 | Launcher identity via `/api/health`, PID file single-instance | PASS | N/A (bat) | PASS | ACCEPTED | `scripts/run_server.py:is_afftool/write_pid`. |
| RUN-002 | 2 | P0 | Safe `stop_afftool.bat` (PID file + python verification, never port kill) | PASS | N/A | PASS | ACCEPTED | Reads `logs/afftool.pid`, verifies python. |
| RUN-003 | 2 | P0 | Health check: real main-DB write probe with rollback (no temp tables) | PASS | PASS | PASS | ACCEPTED | `health()` INSERT+rollback; E2E asserts `writable=true`. |
| RUN-004 | 2 | P0 | SQLite Backup API backup/restore + integrity_check | PASS | N/A | PASS | ACCEPTED | `scripts/backup_database.ps1`, `restore_database.ps1`. |
| RUN-005 | 2 | P1 | Setup/start shortcuts, diagnostics script | PASS | PARTIAL | PASS | IMPLEMENTED | Scripts exist; Windows GUI shortcut not packaged. |
| EXT-001 | 3 | P0 | One-time pairing code (hash-only, 5-min TTL, single-use) + revoke rotation | PASS | PASS | PASS | ACCEPTED | `/api/extension/pair-code`, `/api/extension/pair`; replay/expired tests. |
| EXT-002 | 3 | P0 | Extension proxy allowlist: loopback only + endpoint patterns, fail-closed | PASS | PASS | PASS | ACCEPTED | `extension/background.js`; `tests/extension_background.test.js`. |
| EXT-003 | 3 | P1 | Platform adapters Shopee/TikTok/Lazada/Generic with product_id/price fidelity | PASS | PASS | PASS | ACCEPTED* | `extension/common.js: platformAdapters` + JSON-LD; `tests/extension_adapters.test.js` (never invents IDs). *Live-site selectors still need real-page verification. |
| EXT-004 | 3 | P1 | Capture preview/edit/dedupe/upsert/watchlist/quick-analyze | PASS | PASS | PASS | ACCEPTED | Extension MV3 E2E covers capture→dedupe→watchlist→analyze; no-overwrite of verified data fixed (`extension_capture` merge). |
| EXT-005 | 3 | P0 | Real MV3 extension E2E in persistent Chromium context | PASS | PASS | PASS | ACCEPTED | `tests/e2e/extension.spec.js`: unpacked load, SW, options/popup, one-time pairing, fixture capture, dedupe, no-overwrite, watchlist, analyze (mock labelled), offline/restart/reconnect, revoke→401, SW restart persistence, allowlist. |
| AI-001 | 8 | P0 | AI status machine: mock_only vs live VERIFIED | PASS | PASS | PASS | ACCEPTED | `ai_status_dict()` everywhere; health cache 30s. Live Gemini verification: BLOCKED. |
| AI-002 | 8 | P1 | Operator daily/weekly + decisions table + measured-result loop | PASS | PASS | PASS | ACCEPTED | `/api/operator/decisions` CRUD + review; E2E flag + measure. |
| UI-001 | 9 | P1 | Work Log timer/manual/history UI | PASS | PASS | PASS | ACCEPTED | `/api/work-sessions/summary` overlap split; E2E session save. |
| UI-002 | 9 | P1 | Content versions/restore/approve, production checklist, assets UI | PASS | PASS | PASS | ACCEPTED | `tests/test_content_studio.py`; E2E checklist toggle + asset. |
| UI-003 | 9/7 | P1 | Funnel diagnosis panel in Performance | PASS | PASS | PASS | ACCEPTED | `loadDiagnosis()` renders code-computed findings. |
| UI-004 | 9/4 | P1 | Profit scenario UI (labelled projection) | PASS | PASS | PASS | ACCEPTED | `/api/products/<pid>/scenario`; E2E 20 orders. |
| TEST-001 | 10 | P0 | Unit/API/financial/security/JS tests; CI | PASS | N/A | PASS | ACCEPTED | 152 pytest + 3 Node suites; CI runs all. |
| TEST-002 | 10 | P1 | Browser E2E (Playwright/Chromium) | PASS | N/A | PASS | ACCEPTED | `tests/e2e/core.spec.js` — 9/9 passing locally; CI `e2e` job. |
| TEST-003 | 10 | P1 | Chrome Extension E2E (live sites) | NOT_STARTED | — | BLOCKED | BLOCKED | Fixture-level MV3 E2E ACCEPTED (`extension.spec.js`); live marketplaces need real pages + manual pairing. Not claimed. |
| TEST-004 | 10 | P1 | Windows runtime + backup/restore + migration test | PASS | N/A | PASS | ACCEPTED | `test_runtime_safety.py`; migration idempotent. |
| BIZ-001 | 11 | P1 | 30-step business workflow acceptance | PASS | PARTIAL | PASS | ACCEPTED (fixture) | `test_business_workflow_end_to_end` + E2E flow. Live/reality acceptance pending real data (BLOCKED). |
| REL-001 | 12 | P1 | RC packaging: docs, acceptance, extension ZIP, version bump | PASS | PASS | PASS | ACCEPTED | `docs/DIRECTIVE_017_RELEASE_ACCEPTANCE.md`; `scripts/package_extension.py` → `dist/*-1.0.0.zip`; version `1.0.0-rc1`. |

## Ghi chú trung thực (không tuyên bố quá mức)

- Gemini Live: **BLOCKED** trong môi trường test — không dùng mock để giả vờ đã kết nối.
- Extension E2E trên site thật (Shopee/TikTok/Lazada): **BLOCKED** — cần trang thật + ghép nối thủ công. Fixture MV3 E2E đã ACCEPTED.
- Dữ liệu nghiên cứu thật 20/100 sản phẩm: **DATA COLLECTION BLOCKED** — không tạo dữ liệu giả.
- Browser E2E (SPA + API): **ĐẠT** trên Chromium thật (9/9 cục bộ), có job CI riêng.

## Checkpoint hiện tại

- Phase 1 (FIN-001..006): ACCEPTED.
- Phase 2 (RUN-001..004): ACCEPTED; RUN-005 IMPLEMENTED.
- Phase 3 (EXT-001/002/003/004): ACCEPTED (EXT-003 đánh dấu * cho site thật).
- Phase 4/7/8/9 (UI-001..004, AI-002): ACCEPTED.
- Phase 10: TEST-001/002/004 ACCEPTED; TEST-003 BLOCKED.
- Phase 11: BIZ-001 ACCEPTED trên fixture.
- Phase 12: REL-001 ACCEPTED — **v1.0.0-rc1**.
