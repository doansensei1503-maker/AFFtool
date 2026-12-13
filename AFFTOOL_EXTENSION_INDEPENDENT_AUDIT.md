# AFFTOOL_EXTENSION_INDEPENDENT_AUDIT.md

## 1. Scope and baseline

Independent audit of the existing AFFtool Companion Extension, performed before and after remediation.

| Item | Value |
| --- | --- |
| Repository | `https://github.com/doansensei1503-maker/AFFtool` |
| Branch | `directive-018` |
| Audit baseline commit | `3682548fee9d315160130f5a859cdf094bf2f589` (parent `e010ad8807f4046da91396090941dc87027cad8f`) |
| Local HEAD at remediation start | `f2a63cb` |
| Extension version | `1.2.0` → `1.3.0` |
| Manifest | MV3 throughout |
| Architecture preserved | AFFtool Core SQLite (`affiliate.db`), Dual AI Agent, Unified API Gateway, Smart Context, Intelligence Blue design system |
| Audit date | 2026-12-14 |

Mandatory source files reviewed: `extension/manifest.json`, `background.js`, `common.js`, `sidepanel.js`, `sidepanel.html`, `popup.html`, `options.html`, `README.md`, `PRIVACY.md`; plus `app/__init__.py`, Product/AI/Task services, `ai_request_ledger`, and extension test suites.

## 2. Method

1. Source audit: adapter pipeline, extraction fields, timeout map, token handling, chat state, page classification, backend capture endpoint, and permission declarations.
2. Runtime audit: extension unit tests (`npm run test:ext`), Playwright MV3 acceptance (`tests/e2e/extension.spec.js`), full Python suite, full Playwright suite, loopback pairing probe against AFFtool Core on port 5010, and Chromium browser launches with remote debugging.
3. Reproduction: each EXT issue was tied to concrete source/runtime evidence before a fix was accepted.
4. Post-fix verification: all suites rerun to green; UI/runtime defects found during E2E (BOM in manifest, duplicate DOM ID, signature mismatch, stale test assumptions) were fixed rather than bypassed.

## 3. Findings summary

| ID | Baseline finding | Evidence | Status after remediation |
| --- | --- | --- | --- |
| EXT-001 | Adapter price/seller functions existed but were not fully wired into `extractTabProduct` pipeline | `platformAdapters` had adapter functions; extraction relied on generic meta only | Fixed: platform adapter price/seller/SKU feed the extraction result with provenance |
| EXT-002 | `commission_rate` null on every capture; no distinction between product and affiliate pages | Commission source absent; no source parsing | Fixed: `parseCommission()` reads only displayed percentages, product pages never invent a rate; affiliate pages label source |
| EXT-003 | Stale context on SPA navigation and async capture races | Context bound loosely to `lastCapture`/tab ID | Fixed: capture token, tab ID, URL, and snapshot signature checks invalidate stale results |
| EXT-004 | Global 8000 ms timeout applied to AI | Single timeout in transport | Fixed: probe 1.5 s / read 8 s / write 15 s / AI 300 s; task polling/cancel endpoints used |
| EXT-005 | `ChatSession.stop()` could report transport cancellation before confirmation | Stop path emitted cancellation unconditionally | Fixed: stop emits CANCELLING/UNKNOWN unless backend confirms transport-cancelled |
| EXT-006 | "Đã kết nối" shown when desktop was online but not paired | Status conflated health with pairing | Fixed: `online_unpaired`, `token_rejected`, `version_mismatch`, `wrong_port`, `ready`, `ai_ready` states distinct |
| EXT-007 | Hostname substring detection accepted spoofed domains | `includes("shopee")`-style checks | Fixed: exact host or `.domain` suffix via `domainMatches()` |
| EXT-008 | Name-only product matching could merge different products | Name-only lookup | Fixed: canonical `platform|shop_id|product_id|variant`; name alone never matches |
| EXT-009 | No durable capture outbox; lost writes on worker restart | No persistent queue/idempotency in baseline | Fixed: `afftoolOutbox` + `Idempotency-Key` + backend `ai_request_ledger` dedupe |
| EXT-010 | Popup and side panel shared chat keys | Shared storage key names | Fixed: scoped `chat.sidepanel.*` / `chat.popup.*` keys |
| EXT-011 | AI results not bound to request/task/conversation/snapshot | Loose result handling | Fixed: `requestId`, `taskId`, `conversationId`, `snapshot_signature` bound to every send; stale responses ignored |
| EXT-012 | Legacy teal/orange UI, duplicated fields/buttons | Visual and markup review | Fixed: Intelligence Blue tokens; side panel single workspace, popup quick-only; technical fields under details |
| EXT-013 | API base/token/redirect identity not fully constrained | Loose URL handling | Fixed: loopback allowlist, strip credentials, `redirect: manual`, identity check via `/api/health`, token only to verified AFFtool |
| EXT-014 | `all_urls` risk / permission assumptions | Manifest and permission review | Fixed: only `sidePanel`, `storage`, `activeTab`, `scripting`, `tabs`; loopback host permissions; no `all_urls` |
| EXT-015 | Any http/https page treated as a product | Generic capture on all pages | Fixed: `PAGE_TYPES` classification, `pageActions`, missing-field validation, quality gates |

## 4. Additional defects found during post-fix verification

| Defect | Impact | Fix |
| --- | --- | --- |
| UTF-8 BOM in `manifest.json` | `JSON.parse` in E2E failed; Chrome compatibility risk | Rewrote manifest without BOM; stripped BOM from all extension sources |
| Duplicate `id="btn-compare"` in side panel | Strict-mode DOM violation; ambiguous action target | Renamed page-level action to `btn-compare-page`; both actions wired to real comparison handler |
| Snapshot signature recomputed with `{ title }` only while capture used `url|canonical|sku|title` | Legitimate unsaved snapshots were falsely invalidated (EXT-011 regression) | `signatureRaw` retained on capture; shared `currentSignature()` recomputes identical inputs |
| Status line omitted resolved API base | Could not verify discovery in the UI | Single status line now shows endpoint + distinct pairing/AI state |
| Obsolete E2E references to removed `#c-pid`, `#btn-capture-save` | Test intended to assert behavior of the old form | Rewritten to assert Smart Capture V2 details and fail-closed explicit-save behavior |

## 5. Verification evidence

- `npm run test:ext`: all extension unit suites passed (common/background/adapters), including domain spoof rejection, page classification, commission provenance, canonical identity, scoped chat keys, differentiated timeouts, outbox replay, and adapter extraction.
- `python -m pytest -q`: **289 passed**.
- `npx playwright test`: **44 passed**, including `tests/e2e/extension.spec.js` MV3 acceptance.
- `tests/e2e/extension.spec.js`: real Chromium-based browser, unpacked MV3 extension, service worker startup, pairing via options page, side panel tabs, real `/api/extension/capture` save, structured comparison, single-flight chat with cancellation and error states, responsive widths 320/360/400/480 px, dynamic API base discovery.
- Loopback AFFtool Core health on `http://127.0.0.1:5010/api/health`: app `afftool`, DB writable, `extension.pairing_token_configured: true`, active AI providers include genzshop/ollama/mock.
- Idempotency probe: capture replay with same key returned `duplicate_suppressed: true` and the same product ID.

## 6. Conclusions

The baseline extension was a passive capture form with fifteen concrete architectural defects. The audited source now implements a page-aware Browser Copilot with safe identity, durable recovery, distinct connection semantics, Core-owned AI, and Chrome-first side panel workflow. No new extension was created, Core SQLite architecture was preserved, and all automated suites are green.

Live marketplace verification remains separately gated by account/permission availability; see `AFFTOOL_EXTENSION_ACCEPTANCE_MATRIX.md` for BLOCKED items. No fixture result is claimed as live verification.
