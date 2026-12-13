# AFFTOOL 2.0 — AI Remediation Report (Directive 019, Phases 01–06)

## Remediation ledger

| ID | Severity | Defect | Fix | Evidence |
|---|---|---|---|---|
| R01 | P0 | Duplicate replay fabricated `ok:true` without text | Replay stored result only; fallback is `ok:false` | `app/__init__.py`, `tests/test_ai_request_lifecycle.py`, 22 lifecycle tests |
| R02 | P1 | No independent agent identity | Added `RuntimeAgent` registry for `agent_fast` / `agent_research` | `app/ai/dual_agent.py`, `tests/test_dual_agent.py` |
| R03 | P1 | No distinct model binding | Per-request gateway model binding with `finally` restore | `app/__init__.py:ai_chat`, `test_chat_route_and_model_binding_payload` |
| R04 | P1 | Route selection not auditable / could cost tokens | Local-only `route()` with `llm_calls_for_routing=0` | `tests/test_dual_agent.py::test_zero_token_local_router` |
| R05 | P1 | Global search retained stale query | Clear `#global-search` on modal close | `public/index.html:closeGlobalSearch`, Playwright shell suite |
| R06 | P1 | Duplicate headers/buttons/badges | Single AI workspace shell and unified connection badge | `public/index.html`, `public/app-shell.css`, E2E workspace suite |
| R07 | P2 | Tool menu did not disclose capability truth | `TOOL_STATUS` with READY/local/BLOCKED labels | `tests/e2e/ai_composer_tools.spec.js` |
| R08 | P2 | Technical detail panel lagged one render | Store `window._lastAiResult` before state change | `public/index.html`, efficiency E2E |
| R09 | P2 | Inherited D1–D7 AI defects | Pre-validation, error classes, bounded history, cache identity | Python suites 289 passed |
| R10 | P2 | Finance/migration audit findings | Accrual windows, orphan amounts, paid adjustment cash, migration preservation | commits `64f2ed5`, `3ea41d9`, `7465c37`, `24d0ba9` |

## Non-destructive controls

- User database: `%LOCALAPPDATA%\AFFtool\affiliate.db` was read/verified but never replaced.
- Running desktop: PID 832 (`C:\Users\Lapto\AppData\Local\Programs\AFFtool\AFFtool.exe`) was left running.
- Installer was not executed; the previously installed EXE hash remains distinct from the rebuilt bundle.
- All tests use temp DBs or stubbed transports. No real API key was used in verification or benchmark.

## Regression result

| Suite | Command | Result |
|---|---|---|
| Python | `py -3 -m pytest -q --disable-warnings` | `289 passed in 68.46s` |
| Browser | `npx playwright test` | `44 passed (1.8m)` |
| JS syntax | `node --check .d019-index-script.js` | OK |
| Offline benchmark | `py -3 scripts/benchmark_tokens.py` | 76.6% estimated token reduction |

## Residual / honest limitations

- `gemini-3.8-flash` and `gemini-4-carbon` are configured model IDs, not proof of provider acceptance. Live verification requires an authorized gateway request.
- Web search, image generation and browser capture remain `BLOCKED`; no mock is substituted.
- Cost, latency and answer quality figures are offline estimates; live values require an authorized live run.
