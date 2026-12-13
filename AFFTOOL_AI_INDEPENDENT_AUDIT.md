# AFFTOOL 2.0 — AI Independent Audit (Directive 019, Phase 01)

**Date:** 2026-12-14 · **Branch:** `directive-018` · **Source HEAD at start:** `7465c37`
**Scope:** `UI → Composer → Request Handler → AI Router → Context Manager → Agent → API Gateway → Provider Adapter → Response Handler → Storage → UI Rendering`
**Method:** source trace + offline Flask/Playwright reproduction. No live paid generation; no user DB mutation.

## 1. Summary

The previous single-pipeline implementation had one shared model and one shared connection state. The UI already exposed ECO/BALANCED/DEEP but the backend did not bind them to two distinct agents. This audit confirmed the need for a real dual-agent registry, a deterministic zero-token router, a centralized connection state machine, and honest capability gating. Additional defects inherited from independent audits were triaged against the current tree before final remediation.

## 2. Lifecycle trace

| Stage | Owner | Observed behavior before Directive 019 | Current control |
|---|---|---|---|
| UI composer | `public/index.html` | One model label; duplicate headers/back buttons in some routes | Single AI workspace, one `+` tool menu, one connection badge |
| Request handler | `app/__init__.py:ai_chat` | Validated late; malformed parameters could enter lifecycle | Fail-safe pre-validation before `task_lifecycle.begin()` |
| Router | `app/ai/task_router.py` | Local `LOCAL_ONLY/HYBRID/AI_REQUIRED` classification | Kept; wrapped by `app/ai/dual_agent.py` route decision |
| Context manager | `trim_context`, `compact_product` | Bounded, opt-in contexts only | Preserved; per-agent budgets applied |
| Agent | none | No independent agent identity/prompt/budget | `agent_fast` and `agent_research` registered |
| Gateway | `AIProviderManager` | Single shared `model` setting | One gateway, per-request dynamic model binding and restore |
| Provider adapter | `GenzShopProvider` | Anthropic protocol; key passed per call | Unchanged; no key persistence in app DB |
| Response handler | `app/__init__.py` | UI detail sometimes one render behind | `window._lastAiResult` set before `chatState("COMPLETED")` |
| Storage | SQLite ledger/lifecycle | Duplicate replay could fabricate `ok:true` with no text | Replay now reproduces stored outcome only; no fake success |
| Rendering | `public/index.html` | Web/image/browser shown as if available | `BLOCKED` labels until live capability verification |

## 3. Defect classification and evidence

### P0 — duplicate replay fabricated success
- **Reproduction:** a duplicate `request_id` whose task run had no valid stored text returned `ok: true`.
- **Evidence:** previous branch `out = ... or {"ok": True}` in `app/__init__.py` duplicate branch.
- **Remediation:** replay only stored result; if absent or text-less, return `ok:false` with `INVALID_REQUEST`.
- **Regression:** full suite `289 passed`; lifecycle suite `22 passed`.

### P1 — no independent agent identity or model binding
- **Reproduction:** `/api/ai/status` exposed only one model; `mode=deep_research` changed prompt but not agent model.
- **Evidence:** `app/ai/dual_agent.py` added with `FAST_MODEL_DEFAULT=gemini-3.8-flash`, `RESEARCH_MODEL_DEFAULT=gemini-4-carbon`; test `test_chat_route_and_model_binding_payload` asserts two distinct outbound models.
- **Remediation:** dynamic per-request gateway binding restored in `finally`; agent identity and route metadata returned to UI.

### P1 — global search left a stale query after close
- **Reproduction:** type ≥2 chars → modal opens; close → topbar input retained text; next reopen pre-filled unexpectedly and fired duplicate search input events.
- **Evidence:** `closeGlobalSearch()` only removed the modal.
- **Remediation:** clear `#global-search` on close; search still local-only and stale-response protected via `gsSeq`.

### P1/P2 — inherited audit findings already resolved at HEAD
- `D1` research intent `NameError`: current endpoint imports `research_scope as rs` before use.
- `D2` malformed `max_tokens`/`conversation_id`: pre-validation returns 400 before lifecycle begin.
- `D3` uncertain reservations: lifecycle keeps `RECONCILING/UNKNOWN` and does not claim gateway cancellation.
- `D4` `recent_history` SQL: bounded via `MAX_HISTORY_MESSAGES=4`; no full-history dump.
- `D5–D7` auth/ID failures: error classes mapped; malformed IDs no longer 500.
- `D14` cache identity: protocol/base/auth are part of cache key.
- Finance/migration findings from independent audit are fixed in commits `64f2ed5`, `3ea41d9`, `7465c37` and `24d0ba9`.

### P2 — unsupported capabilities were not honest
- **Reproduction:** image and browser tools could be interpreted as live.
- **Evidence:** `TOOL_STATUS` now marks web/image/browser `BLOCKED`, product/research/workflow `READY`, attach `local`.
- **Remediation:** UI and E2E assert status labels; no paid call is made when selecting a tool.

## 4. Audit verdict

The audited request path is now deterministic, auditable and bounded. All local-only tasks make zero AI calls. Paid calls require explicit configuration, a verified connection state, and a single task lifecycle. Capability claims not verified live are reported as `BLOCKED`, not silently simulated. Live model quality, live latency and actual cost remain **unverified** because no authorized live API run was performed.
