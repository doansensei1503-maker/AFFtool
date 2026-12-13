# AFFTOOL_EXTENSION_ROOT_CAUSE_ANALYSIS.md

## 1. Why the old extension behaved as a capture form

The baseline design treated every http/https page as a product, reused one timeout for all network work, stored one chat state for all UI surfaces, and equated "desktop health OK" with "extension connected". Those shortcuts produced EXT-001…EXT-015. The common root causes were:

1. **No page model** — URL shape alone was used to decide what data to read.
2. **No identity model** — snapshots, products, AI tasks, and UI scopes were not bound to stable IDs.
3. **No lifecycle model** — transport, worker restart, worker state, and backend task state were conflated.
4. **No provenance model** — a missing value was indistinguishable from a fabricated/guessed value.
5. **No trust boundary** — API base, redirects, token forwarding, and storage had no explicit allowlist.

## 2. EXT-001 — Platform adapters not used

**Root cause:** adapter functions for platform-specific `price()` and `seller()` existed in `platformAdapters`, but `extractTabProduct()` only consumed generic meta/JSON-LD. The adapter layer was effectively dead code.

**Fix:** `extractTabProduct()` now selects the adapter by classified platform and uses adapter price/seller/product ID first, with generic page data as fallback. Results carry `price_source`, `shop_name`, and `provenance`.

**Regression:** `tests/extension_adapters.test.js` asserts "adapter price used in extraction: 1299000", shop ID extraction, and non-product pages returning empty IDs.

## 3. EXT-002 — Commission always null

**Root cause:** no source parsing existed; commission was always assigned `null`, and there was no policy separating a public product page from an affiliate marketplace page.

**Fix:** `parseCommission()` extracts only a displayed percentage in `[0,100]`. On product pages the source label states that no public affiliate rate is available; on affiliate pages it states that the rate belongs to the logged-in account. If no source exists, the field remains empty and is listed in `missing_fields`.

**Regression:** adapter test "no invented commission on product page: null"; E2E asserts the fixture rate field is empty until the user enters `12`.

## 4. EXT-003 — Stale page context

**Root cause:** `lastCapture` was keyed loosely by tab ID/URL; SPA navigations and overlapping async capture calls could render data from a previous product.

**Fix:** `doCapture()` uses an incrementing `captureToken`, checks tab URL before and after async extraction, verifies tab ID, and verifies snapshot signature. `currentSignature()` recomputes the exact capture inputs (`url|canonical|sku|title`). All page re-detection uses the same helper.

**Regression:** E2E activates a second fixture tab, captures, and verifies the second product name and unsaved context; full Playwright suite remains green.

## 5. EXT-004 — AI timeout 8000 ms

**Root cause:** a single timeout constant was used for health checks, reads, writes, and long AI generation. AI tasks could exceed 8 s, while probe latency stayed unnecessarily high.

**Fix:** `TIMEOUTS = { probe: 1500, read: 8000, write: 15000, ai: 300000 }` and `timeoutFor(pathname, method)` in `background.js`; Common transport mirrors the same policy. AI work is executed as a Core task with polling/cancel endpoints; generation is never given the health-check budget.

**Regression:** `tests/extension_background.test.js` and `tests/extension_common.test.js` assert the differentiated map.

## 6. EXT-005 — False transport cancellation

**Root cause:** `ChatSession.stop()` emitted cancellation immediately, even when the backend had not acknowledged an abort. Users were told generation stopped when it might still consume tokens.

**Fix:** stop invalidates the local request ID, emits CANCELLING, calls `/api/ai/tasks/{taskId}/cancel`, then calls `/api/ai/tasks/{taskId}/transport-cancelled`. Only a confirmed response permits a confirmation-class message; otherwise state is UNKNOWN with an explicit no-resend warning.

**Regression:** E2E mock never answers chat, verifies exactly one chat call, asserts `/cancel` and `/transport-cancelled` are called, and checks the UI does not claim cancellation.

## 7. EXT-006 — Incorrect connection status

**Root cause:** `/api/health` success was rendered as "Đã kết nối". No token verification or AI readiness distinction existed.

**Fix:** `connectionStatus()` probes health, token-protected `/api/products`, and `/api/ai/status.live_usable`. States: `online_unpaired`, `token_rejected`, `version_mismatch`, `wrong_port`, `ready`; `ready` carries ` ai_ready`. The single status line now includes the resolved API base. Pairing is required before desktop readiness is described as connected.

**Regression:** options and side panel E2E assert "Đã ghép nối" but explicitly reject the legacy ambiguous "Đã kết nối"; discovery test asserts port 5177 is displayed.

## 8. EXT-007 — Weak platform detection

**Root cause:** hostname substring matching accepted attacker-controlled domains containing `shopee` or `tiktok`.

**Fix:** `domainMatches(host, domain)` requires exact equality or a `.domain` suffix. `detectPlatform()` uses hostname parsing and the exact matcher.

**Regression:** extension unit tests include spoof rejection (`shopee.evil.test`, `tiktok.evil.test`).

## 9. EXT-008 — Unsafe product matching

**Root cause:** same-name products were merged, corrupting prices, shops, and campaigns.

**Fix:** `canonicalIdentity()` builds `platform|shop_id|product_id|variant`. `findProductInAFFtool()` requires both sides to be complete and equal; name-only matches are forbidden. Product URL is a secondary exact match only. The backend capture endpoint also checks platform/product ID before insert.

**Regression:** unit tests cover canonical identity, complete/incomplete identity, and no name-only matching; backend E2E verifies saved product ID.

## 10. EXT-009 — Missing durable capture recovery

**Root cause:** capture was a fire-and-forget fetch; service worker restart or Core downtime lost a user-requested save, and retries could duplicate rows.

**Fix:** `outboxAdd()` writes the payload and idempotency key to `chrome.storage.local` before transport. `outboxMark()` records pending/synced/error/needs_review. `outboxReplay()` is explicit user action, never automatic. Core `POST /api/extension/capture` records `extension_capture|{idem}` in `ai_request_ledger` and returns `duplicate_suppressed: true` on replay.

**Regression:** background tests cover outbox add/mark/replay; live loopback probe confirmed same-ID replay suppression.

## 11. EXT-010 — Shared chat state

**Root cause:** popup and side panel used the same `chrome.storage.local` keys for conversation/task/request/answer, so one surface overwrote another.

**Fix:** `prefixKey(scope, key)` produces `chat.${scope}.${key}`; `ChatSession` receives an explicit `scope` (`sidepanel`, `popup`). Each surface owns its own state.

**Regression:** common tests assert scoped keys and independent task/request storage.

## 12. EXT-011 — Stale AI result

**Root cause:** results were not tied to the originating request, task, conversation, or page snapshot; a late response could attach to a new task/product.

**Fix:** every send binds request/task IDs and `snapshot_signature`; late callbacks with a changed `requestId` are ignored. Saved results carry `request_id`, `task_id`, `conversation_id`, and `data_version = snapshot_signature`. During remediation, E2E exposed a real signature-input mismatch; fixed by retaining `signatureRaw` on capture and recomputing with `currentSignature()`.

**Regression:** E2E asserts unsaved snapshot name reaches the chat payload with `product_id: null`; full suite green.

## 13. EXT-012 — Inconsistent UI

**Root cause:** legacy teal/orange palette, duplicated full chat UIs in popup and side panel, and visible technical fields increased work instead of reducing it.

**Fix:** shared Intelligence Blue tokens (`#2563EB`, `#dbeafe`, dark `#60a5fa`); side panel is the only full workspace; popup is quick actions + open panel. Capture shows key fields first; product/shop ID, page type, currency, missing fields, and provenance sit under "Chi tiết & nguồn dữ liệu". Page-type-specific action chips replace one uniform form.

**Regression:** E2E checks tab switching, no inline JS/CSP violations, and responsive layout at 320/360/400/480 px.

## 14. EXT-013 — Connection identity and security

**Root cause:** arbitrary API base values, redirects, and token forwarding created a token-exfiltration path.

**Fix:** `allowHttpUrl()` accepts only loopback http(s) without embedded credentials; API base is normalized to 127.0.0.1/localhost; fetches use `redirect: "manual"`; identity is verified through `/api/health` before token use; pairing token is only sent to the verified local AFFtool endpoint; Chrome extension origin is validated by the backend capture endpoint.

**Regression:** background tests cover loopback allowlist/redirect behavior; security report documents the boundary.

## 15. EXT-014 — Multi-tab permission

**Root cause:** permission scope was broader than needed and activation was assumed to grant unrestricted reading.

**Fix:** manifest now declares only `sidePanel`, `storage`, `activeTab`, `scripting`, `tabs`; host permissions only loopback. Page content is read only on explicit user action; permission-denied states are shown in-panel, never silently retried.

**Regression:** MV3 acceptance test parses the manifest, verifies no relaxed CSP, no inline scripts, and permitted-tab capture.

## 16. EXT-015 — Invalid product capture

**Root cause:** any http/https page could produce a "product".

**Fix:** `PAGE_TYPES` and `classifyPage()` recognize marketplace product, affiliate marketplace, listing, video, creator dashboard, social publishing, research, and unsupported pages. `pageActions()` maps each type to relevant actions. `missing_fields` and limitations are surfaced; unsupported pages do not enable product-only actions.

**Regression:** unit tests cover product/non-product classification and disabled opportunity actions; E2E checks page context rendering.

## 17. Cross-cutting conclusion

Most defects shared the same pattern: a UI-level shortcut replaced an authoritative system boundary. The remediation consistently moves authority to explicit services — Core for AI and deduplication, Chrome Storage for scoped durable state, canonical identity for product matching, page classification for capability gating, and exact allowlists for network trust.
