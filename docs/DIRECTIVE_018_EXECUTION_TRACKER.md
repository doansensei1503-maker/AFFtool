# DIRECTIVE_018 — EXECUTION TRACKER

Branch `directive-018` · từ checkpoint `980df69bd381f9c2c39b13c3c7e96c294bb7b374`.
Trạng thái: NOT_STARTED / IN_PROGRESS / IMPLEMENTED / TESTED / ACCEPTED / FAILED / BLOCKED / NOT_APPLICABLE.

| Task ID | Phase | Priority | Description | Dependencies | Implementation evidence | Test evidence | Business value | Acceptance | Commit SHA | Remaining | Blocker |
|---|---|---|---|---|---|---|---|---|---|---|---|
| REC-001 | 00 | P0 | Reproduction + root cause on real machine | HEAD verified, branch created | `scripts/probe_ui.js`, `probe_race.js`, `probe_failures.js`, `docs/DIRECTIVE_018_ROOT_CAUSE_REPORT.md` | 17/17 views render healthy; failure injection reproduced stuck loading + `TypeError` at index.html:358 | Restores product usability | TESTED | pending | commit + re-verify | — |
| REC-002 | 00 | P0 | Centralized API client (status/content-type/schema, timeout, abort, classify, ID, idempotency, controlled retry) | REC-001 | `public/index.html` `api()` + `ApiError` | router.spec.js test 3 (invalid JSON) + test 2 (503) | Eliminates "error shown as data" | TESTED | pending | — | — |
| REC-003 | 00 | P0 | Router state machine + generation guard + retry UI | REC-002 | `public/index.html` `go()`, `routeState()` | router.spec.js test 1/2/4: 4/4 PASS | Kills infinite loading | TESTED | pending | — | — |
| REC-004 | 00 | P0 | Every-page map + watchlist full behavior | REC-003 | `scripts/probe_ui.js` | 17/17 pages load on real DB | Restores navigation | TESTED | pending | Watchlist CRUD/failure test in Gate E | — |
| DESK-001 | 01 | P0 | Architecture decision (PyWebView/WebView2 vs Qt/Tauri/Electron) | Gate A | pending | pending | Native desktop | NOT_STARTED | — | ADR + implementation | — |
| SEC-001 | 03 | P0 | Threat model + local API auth + WebView isolation | Gate A | pending | pending | Defensible product | NOT_STARTED | — | — | — |
| FIN-001 | 04 | P0 | Commission event architecture corrections | Gate A | pending | pending | Verified profit | NOT_STARTED | — | — | — |
| UI-001 | 02 | P1 | Design system + sidebar IA | DESK-001 | pending | pending | Commercial UX | NOT_STARTED | — | — | — |
| EXT-001 | 05 | P1 | Extension commercial edition + real UI E2E | Gate B/C | pending | pending | Product capture | NOT_STARTED | — | — | — |
| BI-001 | 06-14 | P1 | Market/Customer/Competitor/Content/Profit/AI Operator | Gate C | pending | pending | Business value | NOT_STARTED | — | — | — |
| REL-001 | 19-20 | P1 | Packaging, CI, acceptance, docs | Gates A-D | pending | pending | Commercial release | NOT_STARTED | — | — | — |

## Ghi chú
- Không gán phần trăm tiến độ tùy ý; mỗi dòng có implementation + test evidence.
- Không đánh dấu ACCEPTED cho đến khi chạy lại sau commit cuối cùng.
- Không dừng để hỏi phase tiếp theo; tiếp tục theo release gates.
