# AFFTOOL_EXTENSION_ACCEPTANCE_MATRIX.md

## 1. Legend

- **PASS** — verified by source plus runtime/test evidence.
- **BLOCKED** — requires an account, permission, or external capability not available in this environment; not claimed as passed.
- **TARGET** — acceptance goal, not an achieved metric.

Environment: Windows; Google Chrome 158.0.8127.108 installed; Chromium-based Edge used by Playwright extension project; AFFtool Core loopback on `http://127.0.0.1:5010` (`app: afftool`, DB writable, pairing token configured).

## 2. EXT issue acceptance

| ID | Requirement | Result | Evidence |
| --- | --- | --- | --- |
| EXT-001 | Platform adapters used in extraction | PASS | Adapter tests: price 1299000, canonical shop ID, seller provenance |
| EXT-002 | No fabricated commission; product vs affiliate source distinguished | PASS | `parseCommission()` tests; E2E empty rate until user enters 12 |
| EXT-003 | No stale context on SPA/navigation/async race | PASS | captureToken + tab ID/URL/signature guards; E2E second-tab capture |
| EXT-004 | Differentiated timeouts, AI long-running | PASS | 1.5/8/15/300 s map in background/common tests |
| EXT-005 | No false transport cancellation | PASS | E2E mock: one chat call, cancel + transport-cancelled, no false success |
| EXT-006 | Correct connection status | PASS | Status states distinct; E2E accepts "Đã ghép nối" and rejects legacy "Đã kết nối" |
| EXT-007 | Exact domain validation | PASS | Spoof rejection tests |
| EXT-008 | Canonical product matching | PASS | Identity tests + backend capture by platform/product ID |
| EXT-009 | Durable outbox + idempotency | PASS | Outbox tests + live replay returned same ID with `duplicate_suppressed` |
| EXT-010 | Scoped chat state | PASS | `chat.sidepanel.*` / `chat.popup.*` unit tests |
| EXT-011 | AI result binding | PASS | request/task/conversation/signature tests + E2E snapshot payload |
| EXT-012 | Intelligence Blue UI | PASS | Shared tokens; responsive E2E 320/360/400/480 px |
| EXT-013 | Connection identity/security | PASS | Loopback allowlist, manual redirects, health identity, origin check |
| EXT-014 | Least-privilege permissions | PASS | Manifest parsed in E2E; no all_urls; no relaxed CSP |
| EXT-015 | Page classification + validation | PASS | PAGE_TYPES/pageActions tests; product-only actions gated |

## 3. Workflow acceptance

| Check | Result | Evidence / limitation |
| --- | --- | --- |
| Side Panel is primary workspace | PASS | Only sidepanel has full form/composer; popup quick-only |
| Popup opens side panel | PASS | Popup quick action wiring + MV3 E2E |
| Smart Page Intelligence on supported pages | PASS (fixture) / BLOCKED (live marketplace) | Classification unit tests; live Shopee/TikTok pages not authenticated |
| Affiliate Link Intelligence without rewriting | PASS | `affiliateLinkClass()` tests; user-pasted link only |
| Smart Capture V2 provenance/missing fields | PASS | Extraction tests + E2E details panel |
| Quick Save explicit + no silent overwrite | PASS | Explicit `#btn-save`; capture alone creates no product (E2E) |
| Opportunity local arithmetic, no needless AI | PASS | Local calculation handler; no AI call on capture/opportunity |
| Dual Agent default Fast, Research on selection | PASS | Mode/agent tests; UI buttons separate |
| One-click content generation in side panel | PASS | Generate button sends channel-aware Core request; package export wired |
| Compare selected tabs | PASS | E2E: selected tabs, table values 1.299.000 / 1.099.000, local arithmetic note |
| AI timeout / cancel / error UI | PASS | E2E mock with single-flight, stop, error rendering |
| Offline outbox / replay / no duplicates | PASS (unit + loopback) / BLOCKED (real Core offline simulation on marketplace) | Outbox tests + idempotency probe |
| Pairing / revoke | PASS (pairing E2E + documented revoke) / BLOCKED (live Core revoke UI automation) | Options pairing test; README procedure |
| Worker restart | PASS (state restore UNKNOWN, no resend) / BLOCKED (Chrome process-kill on marketplace account) | ChatSession restore logic + E2E mock resilience |
| Permission denied path | PASS (in-panel explicit message) / BLOCKED (Chrome prompt denial E2E) | readTabSnapshot permission branch |

## 4. Live marketplace status

| Target | Status | Reason |
| --- | --- | --- |
| Shopee product page | BLOCKED | No authenticated Shopee session; fixture tests only |
| Shopee Affiliate page | BLOCKED | Requires Shopee Affiliate account permission |
| TikTok Shop product page | BLOCKED | No authenticated TikTok Shop session |
| TikTok Affiliate page | BLOCKED | Requires TikTok Affiliate account permission |
| Lazada product page | BLOCKED | No authenticated Lazada session; adapter implemented but not live-verified |
| Social publishing page (Facebook/TikTok/Instagram/YouTube) | BLOCKED | No authorized publishing session; publishing package path verified locally |

**No fixture result is reported as live marketplace verification.**

## 5. Browser verification

| Check | Result | Evidence |
| --- | --- | --- |
| Real Google Chrome binary present | PASS | `C:\Program Files\Google\Chrome\Application\chrome.exe`, version 158.0.8127.108 |
| Chrome MV3 source loads in Chromium browser engine | PASS | Playwright `channel: msedge` real browser loaded unpacked `extension/`, service worker started, side panel pages opened |
| Direct `--load-extension` into installed Google Chrome | BLOCKED | This Chrome build refuses CLI `--load-extension` for unpacked extensions (log: `--disable-extensions-except is not allowed in Google Chrome, ignoring`; generic health-check extension also did not install). Manual `chrome://extensions → Developer mode → Load unpacked` remains required. |
| `chrome://extensions` UI check | BLOCKED in current automated profile | No unpacked card appears when CLI load is refused; verify manually after Load unpacked |
| Extension ID / version / permissions / source directory | PASS (source) / BLOCKED (manual UI) | `manifest.json`: MV3, 1.3.0, least-privilege permissions; source `extension/` |
| Connection to AFFtool Desktop | PASS (loopback API) | Core health 200 with pairing token configured; E2E paired via options page |

## 6. Test summary

| Suite | Result |
| --- | --- |
| `npm run test:ext` (common/background/adapters) | PASS — all suites green |
| `python -m pytest -q` | PASS — **289 passed** |
| `npx playwright test` | PASS — **44 passed** |
| `tests/e2e/extension.spec.js` | PASS — real Chromium MV3 extension acceptance |

## 7. Value benchmark status

All five benchmark workflows and measurement dimensions are defined in `AFFTOOL_EXTENSION_VALUE_BENCHMARK.md`. Numeric improvement claims are **TARGET**, not achieved, because live task-by-task timed comparison with identical quality rubric requires the blocked marketplace sessions above.

## 8. Acceptance conclusion

Automated and loopback acceptance is complete and green. Live marketplace and manual Google Chrome `chrome://extensions` card verification remain explicitly BLOCKED due to environment/account constraints and Chrome CLI policy. The release report does not claim those blocked items as passed.
