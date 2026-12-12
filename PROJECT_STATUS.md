# PRODUCT STATUS – MÓN ĐÁNG MUA / AFFTOOL

**Version:** v1.0.0-rc1 · **Branch:** `directive-018` · **HEAD:** `4185420`
**Tests (Directive 018 checkpoint):** 157 pytest + **16 Playwright E2E** (9 core + 1 extension fixture + 4 router + 2 watchlist).
Chi tiết: `docs/DIRECTIVE_018_RELEASE_ACCEPTANCE.md`, `docs/DIRECTIVE_018_EXECUTION_TRACKER.md`.

> **Cập nhật quan trọng:** Directive 017 từng báo cáo "all green" nhưng chủ dự án gặp màn hình
> "Đang tải…" vĩnh viễn. Root cause đã xác định và sửa ở Gate A; xem `docs/DIRECTIVE_018_ROOT_CAUSE_REPORT.md`.
> Các dòng ACCEPTED bên dưới là của hệ thống backend/API; **không** được dùng để phủ nhận lỗi UI đã sửa.

Mỗi module: Backend · Frontend · Unit · Integration · Browser E2E · Live · Acceptance

| Module | Backend | Frontend | Unit | Integration | Browser E2E | Live | Acceptance |
|---|---|---|---|---|---|---|---|
| Profit / Finance (shared service) | ✅ `app/finance.py` | ✅ Finance Center | ✅ | ✅ | ✅ | – | ACCEPTED |
| Financial truth (position/accrual/cash) | ✅ replay | ✅ | ✅ | ✅ | ✅ | – | ACCEPTED |
| Cost events (snapshot decoupled) | ✅ `cost_entries` | ✅ | ✅ | ✅ | – | – | ACCEPTED |
| Work Log | ✅ summary + overlap split | ✅ timer/manual/history | ✅ | ✅ | ✅ | – | ACCEPTED |
| Content Studio (versions/checklist/assets) | ✅ | ✅ | ✅ | ✅ | ✅ | – | ACCEPTED |
| Funnel Diagnosis | ✅ code-first | ✅ Performance panel | ✅ | ✅ | ✅ | – | ACCEPTED |
| Profit Scenario | ✅ code math | ✅ labelled projection | ✅ | ✅ | ✅ | – | ACCEPTED |
| Platform adapters (Shopee/TikTok/Lazada) | ✅ JS | ✅ capture | ✅ | ✅ | ⏳ | ⏳ site thật | ACCEPTED* |
| Chrome Extension pairing + allowlist | ✅ one-time code | ✅ Options | ✅ | ✅ | ⏳ | – | ACCEPTED |
| AI Business Operator + decision loop | ✅ daily/weekly/decisions | ✅ Operator page | ✅ | ✅ | ✅ | BLOCKED (AI) | ACCEPTED (code-first) |
| Product Hunter V2 | ✅ | ✅ filters + edit | ✅ | ✅ | ⏳ | – | ACCEPTED |
| Consumer Research | ✅ reviews + CSV | ✅ Reviews page | ✅ | ✅ | ⏳ | BLOCKED (AI) | ACCEPTED (analysis mock) |
| Content Calendar | ✅ day/week/month API | ✅ Calendar page | ✅ | ✅ | ⏳ | – | ACCEPTED |
| Performance Center | ✅ snapshot inherit | ✅ Performance page | ✅ | ✅ | ⏳ | – | ACCEPTED |
| Daily Action Center V3 | ✅ persisted tasks | ✅ Actions page | ✅ | ✅ | ⏳ | – | ACCEPTED |
| Windows runtime (launcher/PID/backup) | ✅ scripts | N/A | ✅ | ✅ | – | – | ACCEPTED |
| Muse Prompt Studio V2 | REMOVED (Directive 014) | – | – | – | – | – | – |

\* Adapters unit-tested to never invent IDs/prices; selectors against **live** marketplace pages
remain unverified.

## Windows desktop (Directive 018)
- `scripts/desktop_app.py` — cửa sổ thật PyWebView/WebView2 + waitress loopback + named mutex.
- `dist/AFFtool/AFFtool.exe` — build qua `scripts/build_desktop.py`, dữ liệu tại `%LOCALAPPDATA%\AFFtool`.
- Chưa có installer/uninstaller/code-sign → **chưa đạt Commercial RC**.

## Gemini / AI live
**BLOCKED (chưa kiểm chứng live).** UI có thể hiển thị "Đã kết nối" do key đã lưu, nhưng
`last_check_ok=false`; không có bằng chứng live verification trong checkpoint này. Không gọi paid API,
không đổi provider/model (`gemini-4-carbon` qua GenzShop). Mock luôn dán nhãn `mock_only`.

## Tài liệu liên quan
`docs/DIRECTIVE_018_RELEASE_ACCEPTANCE.md`, `docs/DIRECTIVE_018_EXECUTION_TRACKER.md`,
`docs/DIRECTIVE_018_ROOT_CAUSE_REPORT.md`, `docs/AFFTOOL_DESKTOP_ARCHITECTURE.md`,
`docs/AFFTOOL_SECURITY_ACCEPTANCE.md`, `docs/AFFTOOL_DESIGN_SYSTEM.md`, `docs/TEST_REPORT.md`.
