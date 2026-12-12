# PRODUCT STATUS – MÓN ĐÁNG MUA / AFFTOOL

**Version:** v1.0.0-rc1 · **Tests:** 152 pytest + 3 bộ Node (common/background/adapters)
+ **9 Playwright E2E trên Chromium thật** (`py -m pytest`, `node tests/*.test.js`, `npx playwright test`)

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

## Gemini / AI live
**BLOCKED (chưa kiểm chứng).** Không có credentials/ngân sách trong môi trường test. Mock
providers được dán nhãn `mock_only` và không bao giờ hiển thị như đã kết nối.
Chẩn đoán: `docs/GEMINI_400_DIAGNOSTIC_REPORT.md`.

## Tài liệu liên quan
`docs/DIRECTIVE_017_RELEASE_ACCEPTANCE.md`, `docs/DIRECTIVE_017_EXECUTION_TRACKER.md`,
`docs/DIRECTIVE_016_SYSTEM_AUDIT.md`, `docs/E2E_ACCEPTANCE_REPORT.md`, `docs/TEST_REPORT.md`,
`docs/DEVELOPMENT_ROADMAP.md`, `docs/NEXT_ACTIONS.md`, `docs/CHROME_EXTENSION_E2E.md`.
