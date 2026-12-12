# PRODUCT STATUS – MÓN ĐÁNG MUA / AFFTOOL

**Version:** v0.7.0 · **Tests:** 117 pytest + extension helper tests (`py -m pytest tests -q`)

Mỗi module: Backend · Frontend · Unit test · Integration test · Browser E2E · Live verification · Acceptance

| Module | Backend | Frontend | Unit | Integration | Browser E2E | Live | Acceptance |
|---|---|---|---|---|---|---|---|
| Profit / Finance (shared service) | ✅ `app/finance.py` | ✅ Finance Center | ✅ | ✅ | ❌ | – | TESTED |
| Product Hunter V2 | ✅ | ✅ filters + edit | ✅ | ✅ | ❌ | – | TESTED |
| Consumer Research | ✅ reviews + CSV | ✅ Reviews page | ✅ | ✅ | ❌ | BLOCKED (AI) | TESTED (analysis mock) |
| Content Calendar | ✅ | ✅ Operations | ✅ | ✅ | ❌ | – | TESTED |
| Affiliate Links / Campaigns | ✅ | ✅ Operations | ✅ | ✅ | ❌ | – | TESTED |
| Performance Center | ✅ snapshot inherit | ✅ Performance page | ✅ | ✅ | ❌ | – | TESTED |
| Content Calendar | ✅ day/week/month API | ✅ Calendar page | ✅ | ✅ | ❌ | – | TESTED |
| Work time tracking | ✅ work_sessions | ✅ via dashboard | ✅ | ✅ | ❌ | – | TESTED |
| Daily Action Center V3 | ✅ persisted tasks | ✅ Actions page | ✅ | ✅ | ❌ | – | TESTED |
| AI Decision Engine V2 | ✅ financial facts | ✅ AI panel | ✅ | ✅ | ❌ | BLOCKED | IN PROGRESS |
| Content Studio V2 | ⚠ | ⚠ | – | – | ❌ | BLOCKED | IN PROGRESS |
| Muse Prompt Studio V2 | REMOVED (Directive 014) | – | – | – | – | – | – |
| Viral Intelligence | ✅ references + analyze | ✅ Viral page | ✅ | ✅ | ❌ | BLOCKED (AI) | TESTED (observed) |
| AI Business Operator | ✅ daily/weekly | ✅ Operator page | ✅ | ✅ | ❌ | BLOCKED (AI) | TESTED (code-first) |
| Chrome Extension | ✅ (existing) | ✅ (existing) | – | – | ❌ | – | BLOCKED |

## Gemini
**BLOCKED.** Cùng request `claude-haiku-4-5` → 200 nhưng `gemini-4-carbon` → 400.
Chẩn đoán không chứa secret: `docs/GEMINI_400_DIAGNOSTIC_REPORT.md`.

## Tài liệu liên quan
`docs/DIRECTIVE_011_EXECUTION_PLAN.md`, `docs/E2E_ACCEPTANCE_REPORT.md`, `docs/TEST_REPORT.md`,
`docs/DEVELOPMENT_ROADMAP.md`, `docs/NEXT_ACTIONS.md`, `docs/CHROME_EXTENSION_E2E.md`.
