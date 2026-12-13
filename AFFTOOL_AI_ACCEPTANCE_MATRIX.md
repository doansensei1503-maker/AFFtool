# AFFTOOL 2.0 — AI Acceptance Matrix (Directive 019, Phase 17/18)

**Verification date:** 2026-12-14 · **Mode:** offline deterministic + browser E2E. No live paid generation.

| Directive requirement | Acceptance evidence | Status |
|---|---|---|
| Phase 01 full request-path audit | `AFFTOOL_AI_INDEPENDENT_AUDIT.md`, `AFFTOOL_AI_ROOT_CAUSE_ANALYSIS.md` | PASS |
| Reproduce and classify P0–P3 defects | Audit ledger with duplicate replay P0, agent/state P1, capability P2 | PASS |
| Phase 02 two independent agents | `test_agent_registry_is_independent_and_distinct`, `test_custom_model_binding_is_per_agent` | PASS |
| Fast Assistant = `gemini-3.8-flash` | `FAST_MODEL_DEFAULT` and binding test | PASS (configured) |
| Research Intelligence = `gemini-4-carbon` | `RESEARCH_MODEL_DEFAULT` and binding test | PASS (configured) |
| Independent prompts/budgets/timeout/tools | `RuntimeAgent` registry; dual-agent tests | PASS |
| Phase 03 one key / one gateway / two agents | Single `AIProviderManager`; per-request dynamic model binding; `finally` restore | PASS |
| Centralized connection state machine | `app/ai/connection_state.py`; `ai_status_dict()` derives one label | PASS |
| Phase 04 zero-token local router | `route()` rule/regex, `llm_calls_for_routing=0`, no gateway call in local test | PASS |
| Local-first calculation | `local_query`/`try_local` and finance SQL; local chat test has 0 tokens | PASS |
| Phase 05 Intelligence Blue workspace | `#2563eb`, `#f8fafc`, dark `#0b1120` / `#60a5fa`; E2E token assertions | PASS |
| Remove duplicate headers/back buttons/badges | Single shell, one badge; workspace/navigation E2E | PASS |
| Phase 06 one `+` menu, seven tools | `ai_composer_tools.spec.js` asserts seven tools | PASS |
| Honest capability gating | `TOOL_STATUS` READY/local/BLOCKED; E2E status labels | PASS |
| Phase 07 smart context chips | Opt-in `product`/`document`, bounded handoff, chip policy doc | PASS |
| Deep research local-first pipeline | `deep_research` route, data version, one generation, evidence boundary test | PASS |
| Image capability honesty | Image mode routes to `IMAGE` with no agent; UI label `BLOCKED` | PASS |
| Security: no key leakage in logs | Security report; secrets outside DB; offline test credentials | PASS |
| Duplicate replay correctness | Replay only stored result; 22 lifecycle tests + full suite | PASS |
| Technical detail panel freshness | `window._lastAiResult` written before state change; efficiency E2E | PASS |
| Global search stale input | `closeGlobalSearch()` clears topbar input; shell E2E | PASS |
| Python regression | `py -3 -m pytest -q --disable-warnings` → 289 passed | PASS |
| Playwright regression | `npx playwright test` → 44 passed | PASS |
| JS syntax | `node --check .d019-index-script.js` → OK | PASS |
| Offline token benchmark | 6,271 → 1,465 estimated tokens (76.6% reduction) | PASS (offline) |
| Windows EXE rebuild | `python scripts/build_desktop.py` → 148 files hashed; see release report | PASS after final rebuild |
| 12 mandated deliverables | All 12 files present | PASS |

## Not accepted as live

`gemini-3.8-flash` / `gemini-4-carbon` acceptance quality, web search, image generation and browser capture are **not** claimed live. They are labeled configured or `BLOCKED`. Live verification requires an authorized paid request and explicit capability proof.
## Final verification record

- Final commit: `b8adc40` (final build-evidence documentation commit); implementation commit `f74fc08`.
- Rebuilt `dist/AFFtool/AFFtool.exe` SHA256: `340F93EB196D5F7DFDF46D79710C30F922021C83C6152B1CEA4C5FF835BD6ED1`.
- Installed/running EXE SHA256 unchanged: `0778DBD462E71A95DF3F2F90F033B62CFF7D81369FDEE087E3A0B14E19435FDA`.
- Rebuilt EXE smoke test: `/api/health` HTTP 200, `status=ok`, `database.writable=true`, version `1.0.0-rc1`; process stopped after probe.
