# AFFTOOL_EXTENSION_RELEASE_REPORT.md

## 1. Release identity

| Item | Value |
| --- | --- |
| Product | AFFtool Browser Copilot (existing AFFtool Companion Extension) |
| Version | **1.3.0** |
| Manifest | MV3, no relaxed CSP |
| Branch | `directive-018` |
| Baseline commit | `3682548fee9d315160130f5a859cdf094bf2f589` |
| Local HEAD at start | `f2a63cb` |
| Final source path | `D:\appfilate\tool\extension` (repo: `extension/`) |
| Chrome target | Google Chrome on Windows, MV3 + Side Panel |
| Core | AFFtool Core, SQLite `affiliate.db`, Dual AI Agent, Unified Gateway |

No new extension was created. No separate browser was built. Core architecture was preserved.

## 2. Delivered changes

- Manifest/version/description/action title updated; BOM removed from all extension sources.
- `background.js`: differentiated timeouts, loopback-only URL validation, status verification, durable outbox with idempotent CAPTURE, OUTBOX_LIST/REPLAY messages.
- `common.js`: exact domain detection, page classification, platform adapter pipeline, Smart Capture V2 with provenance/missing fields, commission source policy, canonical product matching, affiliate link classification, scoped ChatSession, request/task/conversation/snapshot binding, local comparison.
- `sidepanel.html/js`: Intelligence Blue workspace, page context chips, real Copilot actions, Dual Agent controls, channel-aware generation, save/copy/publishing package, outbox status/replay, SPA/tab race guards, unique action IDs.
- `popup.html`: quick actions and open-panel only.
- `options.html`: pairing/API configuration and distinct connection status.
- `README.md` / `PRIVACY.md`: Chrome install, reload, pairing, revoke, privacy boundaries.
- `app/__init__.py`: idempotent `POST /api/extension/capture` with `ai_request_ledger` dedupe, token/origin validation, identity-safe update semantics.
- Tests: `tests/extension_common.test.js`, `tests/extension_background.test.js`, `tests/extension_adapters.test.js`, `tests/e2e/extension.spec.js`.
- Eight directive deliverables created/updated (this file plus the other seven `AFFTOOL_EXTENSION_*` / `AFFTOOL_BROWSER_COPILOT_*` files).

## 3. Verification evidence

| Check | Result |
| --- | --- |
| `npm run test:ext` | PASS — common, background, adapters |
| `python -m pytest -q` | PASS — **289 passed** |
| `npx playwright test` | PASS — **44 passed** |
| `tests/e2e/extension.spec.js` | PASS — MV3 load, service worker, pairing, side panel, real capture save, compare, chat single-flight/stop/error, responsive widths, discovery |
| AFFtool Core health | PASS — `http://127.0.0.1:5010/api/health`: app `afftool`, DB writable, token configured |
| Idempotency replay | PASS — same key returned existing product ID with `duplicate_suppressed: true` |
| Chrome binary | Present: 158.0.8127.108 |
| Chromium unpacked MV3 runtime | PASS in Playwright browser project (real msedge channel) |
| Direct installed-Chrome `--load-extension` | BLOCKED by Chrome build policy; manual `chrome://extensions → Load unpacked` required |

## 4. Bugs found and fixed during acceptance

1. BOM in manifest broke JSON parsing → stripped.
2. Duplicate `#btn-compare` DOM ID → page action renamed and wired.
3. Snapshot signature inputs differed between capture and validation → shared `signatureRaw`/`currentSignature()` fix (EXT-011).
4. Connection status omitted resolved endpoint → single status line now shows endpoint and distinct state.
5. Legacy E2E assumptions about removed form fields/flow → tests rewritten to assert the redesigned behavior, not weakened.
6. Mock chat server kept sockets open → explicit socket cleanup; full-body polling for snapshot assertion.

## 5. Known limits / BLOCKED

- No authenticated Shopee / TikTok Shop / Lazada / affiliate account was available; live marketplace capture remains BLOCKED. Fixtures are not claimed as live verification.
- Social publishing pages were not live-posted; publishing assistance produces a package and user guidance only.
- CLI unpacked loading into the installed Google Chrome is refused by this Chrome build; `chrome://extensions` card verification must be done manually after Load unpacked.
- Chrome Web Store submission assets/review are future work; no store approval is claimed.
- Product value benchmark numeric targets are defined, not yet achieved/measured on live users.

## 6. Installation, update, pairing, revoke

1. Run AFFtool Desktop (EXE `http://127.0.0.1:5010`; dev `http://127.0.0.1:5000`).
2. In AFFtool Settings create a 6-digit pairing code (5-minute lifetime).
3. In Chrome open `chrome://extensions`, enable Developer mode.
4. First install: **Load unpacked** → `D:\appfilate\tool\extension`.
5. Update: keep the same extension ID; click **Reload** on the card. Version must read 1.3.0.
6. Open Options or popup → enter pairing code → **Ghép nối**. Leave API base empty for discovery (5010/5000/5177/5200).
7. Verify the side panel's single status line: desktop online / paired / AI ready are distinct; "Đã ghép nối" is not the same as AI ready.
8. Revoke: revoke token in AFFtool Settings, create a new code, pair again; do not reuse the old token.

## 7. Commit and handoff

Working tree contains the modified source and new deliverables on branch `directive-018`. Release commit `ca34e164329c30ecb1f6aa02e22d38bbb425891f` includes:

```
extension/ app/__init__.py tests/extension_*.test.js tests/e2e/extension.spec.js
AFFTOOL_EXTENSION_INDEPENDENT_AUDIT.md
AFFTOOL_EXTENSION_ROOT_CAUSE_ANALYSIS.md
AFFTOOL_BROWSER_COPILOT_ARCHITECTURE.md
AFFTOOL_BROWSER_COPILOT_UI_BLUEPRINT.html
AFFTOOL_EXTENSION_SECURITY_REPORT.md
AFFTOOL_EXTENSION_ACCEPTANCE_MATRIX.md
AFFTOOL_EXTENSION_VALUE_BENCHMARK.md
AFFTOOL_EXTENSION_RELEASE_REPORT.md
extension/README.md extension/PRIVACY.md
```

Do not include temporary `.pytest-*.log` / `.e2e-*.log` artifacts.

## 8. Release conclusion

AUDIT → ROOT CAUSE → FIX → REDESIGN → IMPLEMENT → INTEGRATE → TEST → LOOPBACK VERIFY → BENCHMARK SPEC → RELEASE documentation is complete with green automated evidence. Live marketplace acceptance and manual installed-Chrome card verification remain explicitly BLOCKED and are not claimed. The extension source at `D:\appfilate\tool\extension` is ready for manual Chrome load and further live verification.
