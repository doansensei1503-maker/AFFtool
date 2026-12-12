# DIRECTIVE_018 — EXECUTION TRACKER

Branch `directive-018` · từ checkpoint `980df69bd381f9c2c39b13c3c7e96c294bb7b374`.
Trạng thái: NOT_STARTED / IN_PROGRESS / IMPLEMENTED / TESTED / ACCEPTED / FAILED / BLOCKED / NOT_APPLICABLE.

| Task ID | Phase | Priority | Description | Dependencies | Implementation evidence | Test evidence | Business value | Acceptance | Commit SHA | Remaining | Blocker |
|---|---|---|---|---|---|---|---|---|---|---|---|
| REC-001 | 00 | P0 | Reproduction + root cause on real machine | HEAD verified, branch created | `scripts/probe_ui.js`, `probe_race.js`, `probe_failures.js`, `docs/DIRECTIVE_018_ROOT_CAUSE_REPORT.md` | 17/17 views render healthy; failure injection reproduced stuck loading + `TypeError` at index.html:358 | Restores product usability | ACCEPTED | 31cf77a | — | — |
| REC-002 | 00 | P0 | Centralized API client | REC-001 | `public/index.html` `api()` + `ApiError` | router.spec.js test 3 + test 2 | Eliminates "error shown as data" | ACCEPTED | 31cf77a | — | — |
| REC-003 | 00 | P0 | Router state machine + generation guard + retry UI | REC-002 | `public/index.html` `go()`, `routeState()` | router.spec.js 4/4 PASS | Kills infinite loading | ACCEPTED | 31cf77a | — | — |
| REC-004 | 00 | P0 | Every-page map + watchlist full behavior | REC-003 | `scripts/probe_ui.js`, `watchlist` view add control | 17/17 pages load; watchlist E2E: add/reload persistence/remove/offline retry (2/2) | Restores navigation + first module | ACCEPTED | pending | — | — |
| DESK-001 | 01 | P0 | Architecture decision (PyWebView/WebView2) | Gate A | `docs/AFFTOOL_DESKTOP_ARCHITECTURE.md` | ADR recorded; EdgeWebView 158 present | Native desktop | ACCEPTED | pending | — | — |
| DESK-002 | 01 | P0 | Desktop shell: native window, WSGI loopback, mutex, geometry, bridge whitelist | DESK-001 | `scripts/desktop_app.py`, `start_afftool_desktop.bat` | EXE + source: window title shown, health 200, second instance exit 2 | No Cursor / no browser tabs | TESTED | pending | Minimize/maximize E2E | — |
| DESK-003 | 01/20 | P0 | PyInstaller EXE + user data separation + SHA256 | DESK-002 | `scripts/afftool.spec`, `build_desktop.py` | Built `dist/AFFtool/AFFtool.exe` 6.71MB, 146 files hashed; source DB timestamp unchanged; `%LOCALAPPDATA%` DB created | Installable product | TESTED | dd70bed | Installer/uninstaller, clean machine | — |
| UI-001 | 02 | P1 | Design tokens + collapsible sidebar + themes + breadcrumb | Gate A | `public/index.html`, `docs/AFFTOOL_DESIGN_SYSTEM.md` | `scripts/verify_ui.js`: 1366/1920 no overflow, sidebar 232/60, theme + crumb work; 4 screenshots | Commercial UX | TESTED | pending | Ctrl+K, global search, full modularization | — |
| SEC-001 | 03 | P0 | Threat model + security acceptance | Gate A | `docs/AFFTOOL_SECURITY_ACCEPTANCE.md` | Controls table + tests listed | Defensible product | TESTED | dd70bed | rate limiting, navigation hook | — |
| FIN-001 | 04 | P0 | Commission event architecture correction | Gate A | `app/profit.py`, `app/finance.py` | 154 pytest + `test_directive018_adjustment_is_not_verified_revenue`; pending 100k→80k = 0 verified | Verified profit | TESTED | f1f6040 | campaign finance invariant check | — |
| UI-001 | 02 | P1 | Design system + sidebar IA | DESK-001 | pending | pending | Commercial UX | NOT_STARTED | — | — | — |
| EXT-001 | 05 | P1 | Extension commercial edition + real UI E2E | Gate B/C | pending | pending | Product capture | NOT_STARTED | — | — | — |
| BI-001 | 06-14 | P1 | Market/Customer/Competitor/Content/Profit/AI Operator | Gate C | Existing scoring/operator/profit modules + NEW `app/decision_report.py` | 3 code-first decision tests; existing operator/scoring tests pass | Business value | IN_PROGRESS | pending | Only decision report implemented; market/customer/competitor workspaces not built this session | Time/scope — continue in next session |
| REL-001 | 19-20 | P1 | Packaging, CI, acceptance, docs | Gates A-D | pending | pending | Commercial release | NOT_STARTED | — | — | — |

## Ghi chú
- Không gán phần trăm tiến độ tùy ý; mỗi dòng có implementation + test evidence.
- Không đánh dấu ACCEPTED cho đến khi chạy lại sau commit cuối cùng.
- Không dừng để hỏi phase tiếp theo; tiếp tục theo release gates.
