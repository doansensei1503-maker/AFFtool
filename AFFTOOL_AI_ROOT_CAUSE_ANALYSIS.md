# AFFTOOL 2.0 — AI Root Cause Analysis (Directive 019, Phase 01/02)

## Root cause 1 — Configuration was mistaken for identity

The former backend had one `AIProviderManager`, one `ai_model` setting and one `AI_ACTIVE_PROVIDER`. UI modes were strings on the request; they were not first-class agents. Any route change mutated the same global configuration. This produced three coupled failures: no independent prompt/budget, no independent model binding, and no trustworthy label in the UI.

**Fix:** `RuntimeAgent` records (`agent_fast`, `agent_research`) hold independent instructions, budgets, tool sets and model settings. `resolve()` returns a frozen copy from current settings; it never mutates shared state. The gateway remains one infrastructure instance, and the model is bound per request then restored in `finally`.

## Root cause 2 — Routing lacked a zero-cost decision layer

`task_kind()` classified local vs hybrid vs AI, but there was no explicit `agent_id`/`execution` decision object that the UI could audit, and no guarantee that route selection cost zero tokens.

**Fix:** `dual_agent.route()` is rule/regex and explicit-mode only. `RouteDecision.public()` reports `llm_calls_for_routing: 0`. Local hints (`/calc`, `tính `, `hoa hồng `, `lợi nhuận `) run through SQL/pure code, never the gateway.

## Root cause 3 — Late validation could occupy the single AI slot

Parameter conversion occurred inside the generation path in the previous lifecycle. Invalid `max_tokens` or `conversation_id` could raise after claiming the task slot, leaving `PREPARING` and blocking later work.

**Fix:** all input coercion and validation now precede `task_lifecycle.begin()`. Invalid input returns 400 with `error_class=INVALID_REQUEST` and no task is claimed.

## Root cause 4 — Connection truth was distributed

API-key presence, provider health, UI badge and model string were checked in multiple places. A changed key or model could still display an earlier "connected" state.

**Fix:** `app/ai/connection_state.py` is authoritative. `config_invalidates_prior()` voids prior verification when base URL, model, protocol, auth mode or key fingerprint changes; `ai_status_dict()` derives one label from that state.

## Root cause 5 — Replay did not preserve failure semantics

The duplicate branch used `{"ok": True}` as a fallback when no ledger response existed. A replay could therefore report success without answer text.

**Fix:** replay only the stored result; when absent or text-less, return `ok:false` and `INVALID_REQUEST`. The behavior is covered by the lifecycle and full Python suites.

## Root cause 6 — UI state and technical detail raced

`chatState("COMPLETED")` was set before `window._lastAiResult` was written. The detail panel could render before token/model/latency metadata existed.

**Fix:** result data is stored first, then state changes. The detail panel reads model, input/output tokens, latency, agent and route from one snapshot.

## Root cause 7 — Capability gating was implicit

Tool labels did not distinguish LOCAL, READY and BLOCKED. A `BLOCKED` capability must be explicit until a live provider proves it.

**Fix:** a single `TOOL_STATUS` map drives labels and E2E assertions. Web search, image generation and browser capture remain `BLOCKED`; no fake result is generated for them.

## Verification of root-cause closure

- Python: `289 passed`.
- Playwright: `44 passed`.
- Offline token benchmark: 6,271 → 1,465 estimated tokens across 12 scenarios (76.6% reduction).
- JS syntax: `node --check .d019-index-script.js` → OK.
- No user database or running desktop process was modified during analysis.
