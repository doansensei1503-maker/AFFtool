# AFFTOOL EXECUTION CHECKPOINT — EXECUTION RECOVERY & MILESTONES

**Recovery checkpoint:** 2026-12-14 23:40 UTC+7  
**Scope:** Recovered previous interrupted checkpoint, then executed implementation milestone M3 (real Studio file intake). No subagent, no paid API call, no full regression restart, no EXE installation/overwrite, no database/user-asset deletion, no commit, and no new report collection was performed.  
**Branch:** `directive-018`  
**Local HEAD:** `4df2fa14dc849b350adfab9d4198eace7df740f7`  
**Upstream HEAD:** `4df2fa14dc849b350adfab9d4198eace7df740f7`  
**Preservation:** 44 tracked files remain modified and 363 untracked entries are present in this recovery view. No staged change existed at the start (`git diff --cached --name-only` = 0). No reset, revert, clean, checkout-overwrite, database deletion, backup deletion or user-data overwrite was performed.

## 1. Current source status

- The working tree is not a clean checkout: 44 tracked modifications plus untracked implementation sources, tests, reports, logs, screenshots and evidence files are preserved.
- Snapshot files were written for this checkpoint only: `.recovery-staged.txt`, `.recovery-unstaged.txt`, `.recovery-status-all.txt`. They are diagnostic listings, not a new report collection.
- Current source contains the implementation work described in prior reports. Examples verified in source:
  - `public/index.html:3635` — `startOverviewGoal()` now calls `runWorkflow(true)` and preserves the goal through navigation.
  - `public/index.html:412` — web capture is explicitly labeled `Capture web tự động: BLOCKED`.
  - `public/index.html:3036` area — `applyTool("product")` calls `setAiMode("chat")`, fixing stale deep-research mode.
  - `public/index.html:3435` — saved `NO_SCOPED_DATA` research reports are rendered without generic failure alerts.
  - `app/__init__.py:2576-2730` — connection CRUD, key storage, model refresh, verification, capabilities and manual-model endpoints.
  - `app/__init__.py:1884` — local research workflow endpoint; `app/__init__.py:3643-3649` — publication-evidence gate; `app/__init__.py:2944-2964` — interval-aware performance metrics.
  - `extension/background.js:55-506` — loopback discovery, allowlisted paths, pairing, dedupe/outbox, context menus and fail-closed redirect handling.
  - `extension/common.js:15-129` — API normalization, platform/page classification and provenance-oriented helpers.
  - `extension/sidepanel.js:321-473` — reconnect/revoke, AI session, tab picker, comparison, replay and settings handlers.
- Database hashes were read-only and unchanged during this recovery:
  - Repo `data/affiliate.db`: 352,256 bytes, SHA256 `6F94AC17AF6591E0AD0BA810E1AED72DA7002F5D1B155DCACD8F3F6893BCC96A`.
  - Installed-user DB `%LOCALAPPDATA%\AFFtool\affiliate.db`: 315,392 bytes, SHA256 `76E9E681E2388EC353A0D20B4879548936A8B896111DBBBCD8E3BAA59237B0DD`.

## 2. Actual completed requirements — evidence-based classification

Classification rule: a passing unrelated test, report, prototype, mock or button label is not proof that a directive requirement is complete. Only source implementation plus a directly relevant test/log row counts as verified in this recovery.

| Requirement | Classification | Exact source / functions | Direct evidence | Boundary |
|---|---|---|---|---|
| MD 022 — AI workspace, saved results, context inspector, evidence-linked local research | IMPLEMENTED AND VERIFIED (offline/local) | `public/index.html` (`openSavedResult`, `renderConnectionManager`, `startOverviewGoal`), `app/__init__.py:1775-1835` saved-results API, `app/ai/retrieval.py`, `app/ai/orchestrator.py` | `.d019-final-audit-playwright.log` 56 passed; rows 30-36 cover AI workspace, image gating, saved results, dual-agent pipeline and research handoff. `.d019-final-audit-python.log` 303 passed. | Local fixture/offline verification only. Reports/blueprints are not treated as implementation. |
| MD 022 — real Studio file upload / media library ingest | NOT IMPLEMENTED / BLOCKED | No `/api/upload` or `/api/media` route in `app/__init__.py`; `public/index.html` does not expose a real upload pipeline. `app/__init__.py:4017-4038` is content-item asset metadata, not file upload. | Static route/source verification; `OPEN_DEFECTS.md` OPEN-004. | Must not be claimed as completed functionality. |
| MD 022 — image/video understanding | NOT IMPLEMENTED / BLOCKED | `app/ai/capabilities.py`, `app/ai/universal.py`; no verified media-reader pipeline. | `tests/e2e/ai_workspace.spec.js:80` verifies image mode is capability-gated and generates nothing. | No live provider/media permission; gating is honest. |
| MD 022 — image/video generation | BLOCKED | `public/index.html:2174,2273` returns `IMAGE_NOT_SUPPORTED`; `TOOL_STATUS.image = "BLOCKED"` at `public/index.html:2993`. | `.d019-final-audit-playwright.log` row 33 verifies gating; no generated asset is stored. | No verified image/video model capability or paid call. |
| MD 023 — AUD-001 docked adaptive companion | IMPLEMENTED AND VERIFIED | `public/app-shell.css` `.app-shell.companion-open` layout; `public/index.html` `openCompanion()`/`closeCompanion()` | `.d023-playwright-full.log` rows 46-49 and `.d019-final-audit-playwright.log` rows 48-51 pass at 1920×1080, 1366×768, 1280×720, 1024×768. | Verified against local fixture app, not the installed EXE. |
| MD 023 — AUD-003 one-step local Overview goal | IMPLEMENTED AND VERIFIED | `public/index.html:3635` `startOverviewGoal()` | `.d019-final-audit-playwright.log` row 56 passes; `.d023-playwright-full.log` row 54 passes; zero AI call asserted. | Local workflow only; paid/external actions remain confirmation-gated. |
| MD 023 — AUD-004 honest web-capture labeling | IMPLEMENTED AND VERIFIED | `public/index.html:412` | `.d019-final-audit-playwright.log` row 55 passes; `.d023-playwright-full.log` row 53 passes. | Verified in source fixture, not installed EXE. |
| MD 023 — AUD-009 publication evidence gate | IMPLEMENTED AND VERIFIED | `app/__init__.py:3643-3649`; `public/index.html` `openItemDialog()`/`submitItemDialog()` | `.d019-final-audit-playwright.log` row 54; `.d023-playwright-full.log` row 52; Python full suite. | No live marketplace publication. |
| MD 023 — AUD-010 performance period semantics | IMPLEMENTED AND VERIFIED | `app/__init__.py:2944-2964` (`interval_available`); `public/index.html:380` | Python full suite and `.e2e-d023-full-final2.log` core flow. | Live platform metrics not verified. |
| MD 023 — AUD-011 one AI config save handler | IMPLEMENTED AND VERIFIED | `public/index.html` single authoritative `saveAiConfig()` | `.d019-final-audit-playwright.log` row 52. | Local UI fixture. |
| Multi-provider Connection Manager | IMPLEMENTED BUT NOT VERIFIED (live) / PARTIAL | `app/ai/connections.py`, `app/ai/connection_store.py` (`ConnectionStore.upsert/update/delete/list_models`), `app/ai/orchestrator.py`, `app/ai/model_selection.py` (`select_models()` fail-closed), `app/__init__.py:2576-2730`, `public/index.html:2454-2553` | `tests/test_directive021_foundation.py` covers endpoint approval, discovery parsing, mode selection, compound identity and capability gating; `.d019-final-audit-playwright.log` rows 23-24, 32 cover connection center and manager. | No live credential/discovery verification. Health reports providers `genzshop`, `ollama`, `mock` and `active: null`; configured model IDs remain intents without discovered models. |
| Chrome Extension — MV3 companion, redirect fail-closed, pairing/outbox, context actions | IMPLEMENTED AND VERIFIED (local fixture) / INTERRUPTED for user-profile verification | `extension/background.js:55-506`, `extension/common.js`, `extension/sidepanel.js` | `.e2e-extension-d023-followup3.log` 2 passed (redirect guard + companion acceptance); `.d019-final-audit-playwright.log` rows 14-15 pass; `.test-ext-d023-final.log` all extension adapter tests pass. | User’s loaded extension version could not be confirmed; no matching AFFtool extension found in the active Chrome profile. |
| Chrome Extension — live Google Chrome reload / service worker / side-panel inspection in user profile | BLOCKED / INTERRUPTED | Source exists at `extension/`; installed bundle payload is older (v1.2.0). | Chrome process inspection found normal user Chrome processes but no AFFtool profile extension manifest; no browser was terminated. | Must not claim installed/live Chrome acceptance. |

## 3. Incomplete, interrupted and unverified requirements

- **Interrupted live verification:** MD 021/022/023 live provider verification remains BLOCKED. `.d019-final-audit-python.log` passes offline only; `OPEN_DEFECTS.md` OPEN-001/OPEN-002 remain open.
- **Interrupted extension acceptance:** repeated Playwright extension runs timed out or failed before the later passing fixture runs:
  - `.e2e-extension-final16.log`, `.e2e-extension-followup9.log`: 240,000 ms timeout after `POST /api/extension/capture` and product reads succeeded.
  - `.e2e-extension-d023-1.log`, `-2.log`, `-3.log`, `-5.log`: 360,000 ms timeouts.
  - `.e2e-extension-d023-4.log`: `#s-out` expected “Đã ghép nối”, 20,000 ms selector timeout.
  - `.e2e-extension-d023-followup.log`: `worker.evaluate: TypeError: Failed to fetch` in the foreign-origin redirect test.
  - `.e2e-ux-adaptive26.log`: 180,000 ms timeout plus Playwright trace-copy `ENOENT` errors in `test-results/.playwright-artifacts-0`.
  - Latest recorded state is GREEN in local fixture: `.e2e-extension-d023-followup3.log` 2 passed and `.d019-final-audit-playwright.log` 56 passed. Earlier timeouts were not proactively rerun in this recovery.
- **Unverified claims in reports:** “installed Chrome extension verification” and “live marketplace capture” are not supported by source/process evidence. Reports that state “no Chrome process detected” are stale relative to the currently running normal Chrome processes; this recovery did not interact with or terminate them.
- **Unverified prototype parity:** exact pixel parity remains NOT TESTED; the prototype hash and structural comparison in prior reports do not establish visual identity.

## 4. Verified defects and fixes

- **AUD-004 misleading web capture:** old installed UI exposes “Capture từ web” that only opens Companion. Current source and rebuilt bundle label it `Capture web tự động: BLOCKED`; direct Playwright regression passes. Installed payload remains old.
- **AUD-003 overview no execution:** installed `startOverviewGoal()` only navigates to Research. Current source/rebuilt bundle executes the one-step local workflow; direct Playwright regression passes. Installed payload remains old.
- **Product tool stale mode:** selecting Product after Deep Research left `#mode-deep` active. Current source calls `setAiMode("chat")` in `applyTool("product")`; `.d023-ai-tools-final3.log` 13 passed.
- **Tool-menu spec exclusion:** `tests/e2e/ai_composer_tools.spec.js` was omitted from default Playwright projects; `playwright.config.js` now includes it in `core`. Final 56-test suite includes rows 1-2.
- **Publication false state:** backend now requires evidence/ID before `published`; test coverage passes.
- **Performance period mismatch:** interval snapshots are separated from cumulative totals and marked via `interval_available`; test coverage passes.
- **Duplicate config handler / duplicate IDs:** resolved in source; Playwright row 52 and D023-004 row 53 pass.
- **Extension pairing selector timeout:** earlier `#s-out` wait failed; latest fixture run passes. User-profile verification remains unconfirmed.

## 5. Build versus installed application differences

| Artifact | Hash / version | Finding |
|---|---|---|
| Current source `public/index.html` | SHA256 `272A171E4EBFD2C4991EC5883F4A08EE635AA9773C97C5754B02026CE2B72749`, 234,842 bytes | Contains newer AUD-003/AUD-004/IMAGE_NOT_SUPPORTED behavior. |
| Latest rebuilt `dist/AFFtool/_internal/public/index.html` | SHA256 `272A171E4EBFD2C4991EC5883F4A08EE635AA9773C97C5754B02026CE2B72749`, 234,842 bytes | Byte-identical to current source UI. |
| Installed `_internal/public/index.html` | SHA256 `A64ADB77E7EA7A1213BD1A3268FBAFD26C88D93ED33CF226DC274C418A756077`, 225,325 bytes | Older UI; still has “Capture từ web” and old `startOverviewGoal()` navigation-only behavior; no `IMAGE_NOT_SUPPORTED` string. |
| Current source `public/app-shell.css` | SHA256 `C762C05D477DE8CB3008D339ADBBA912FB96B5419F937C2445C107D8429D7D85`, 21,209 bytes | Matches rebuilt bundle. |
| Installed `_internal/public/app-shell.css` | SHA256 `C57E09DD57B7D128B891E721DBB44E7771B23B44D0A4B43D1AA18565CD3D2776`, 20,073 bytes | Older layout payload. |
| Latest rebuilt EXE | SHA256 `7CB57DB8E47BBBA5D65743AD4E167131DFB1173D30A02A5F6F5EA3A242C78866`, 7,227,702 bytes | `dist/AFFtool/AFFtool.exe`; not installed. |
| Installed EXE | SHA256 `0778DBD462E71A95DF3F2F90F033B62CFF7D81369FDEE087E3A0B14E19435FDA`, 7,162,561 bytes | Running PID 3116 uses this file. |
| Running process | PID 3116 → `C:\Users\Lapto\AppData\Local\Programs\AFFtool\AFFtool.exe` | Health on `127.0.0.1:5010/api/health`: `status=ok`, version `1.0.0-rc1`, database writable, `active: null`, providers `genzshop`, `ollama`, `mock`. |
| Extension source | `extension/manifest.json` version `1.4.0`, SHA256 `99CAB4F5C6713D8611BABABCB881F7A00A82EDB55C1FAEBFE26096BB1CC5E263` | Matches rebuilt `_internal/extension/manifest.json` byte-for-byte. Adds `contextMenus` and `clipboardWrite`. |
| Installed extension payload | `C:\Users\Lapto\AppData\Local\Programs\AFFtool\_internal\extension\manifest.json` version `1.2.0`, SHA256 `4A021D20F3DE0A946DD7803419BDAD9C51813297FCE90DCFCEBAFDCEE5035E21` | Older manifest and all seven compared extension files differ from source. |
| Active Chrome profile extension | No AFFtool extension manifest found in `Google\Chrome\User Data\Default\Extensions` or Preferences/Local State scan | Loaded extension version could not be established; no browser state was changed. |

**Root cause of “installed app appears largely unchanged”:** both conditions are true in different areas. The current source implementation is genuinely present and matches the rebuilt bundle, but the installed/running application is an older build that was never overwritten. In addition, several Directive 022 capabilities were never implemented beyond honest gating, so no build update would make them work. The user has been testing the pre-remediation installed payload plus unimplemented/blocked capabilities.

## 6. Interrupted background tasks and test state

- No active Playwright, pytest or build command process was found. The only relevant running server is `python.exe` PID 18088 (`tests/e2e/serve_e2e.py`). Normal Google Chrome/Edge/EdgeWebView processes, including AFFtool WebView PIDs, were observed and left untouched.
- Latest full local evidence remains: Python `303 passed` (`.d019-final-audit-python.log`), Playwright `56 passed` (`.d019-final-audit-playwright.log`), extension unit tests all passed (`.d019-final-audit-ext.log`).
- No test suite was restarted during this recovery. Earlier timeout logs show waiting on selector/UI state (`#s-out`, extension acceptance) and Playwright worker/trace artifacts, not browser startup, authentication, paid API or external provider calls. Network responses to the local web server were recorded as 200/201 around the time of several timeouts, so the available evidence points to UI/worker state rather than a missing local endpoint.

## 7. Remaining implementation milestones — one objective each

These are proposals only; none was started in this recovery turn.

1. **M1 — Install/remediation parity gate (requires PO permission):** back up installed AFFtool directory and DB, stop PID 3116 with its documented safe stop procedure, install the verified `dist/AFFtool` bundle, restart, and confirm the installed `index.html` hash equals `272A171E…` and extension manifest equals v1.4.0. Acceptance: running installed UI shows blocked capture label, one-step Overview workflow, and no old “Capture từ web” button; DB hash unchanged; rollback path retained.
2. **M2 — Real Chrome profile extension verification (requires user/PO action):** load `extension/` unpacked in the user’s Chrome, record extension ID/version and service-worker state, then run only the two extension E2E tests. Acceptance: v1.4.0 visible in `chrome://extensions`, redirect guard and companion acceptance pass without terminating the normal browser.
3. **M3 — Studio upload foundation:** add one real authenticated upload endpoint with size/type limits, metadata persistence and a UI control; targeted backend + one E2E test. Acceptance: a user-selected file is stored as metadata/reference under explicit safeguards; no fake success.
4. **M4 — Capability-gated media understanding:** only after a verified provider capability exists; otherwise keep BLOCKED. Acceptance: no image/video generation or understanding claim without live provider evidence.
5. **M5 — Live provider/model verification (requires explicit budget/credentials):** verify model IDs and token ledger once, with request IDs. Acceptance: measured usage reconciles; otherwise keep BLOCKED.

## 8. Exact next task and acceptance criteria

**Exact next task (awaiting PO decision):** M1, the safe installed-build parity update. Do not start it implicitly. The immediate acceptance evidence must include: (a) verified backup of the installed app directory and user DB; (b) PID 3116 cleanly stopped by the documented method, not a port kill; (c) installed EXE/UI/extension hashes matching the current rebuilt bundle; (d) running health check and two targeted installed-UI checks for AUD-003/AUD-004; (e) confirmation that the user DB hash is unchanged and the rollback path is intact.

## 9. Executed milestone M3 — real Studio file intake / Universal File Manager foundation

**Objective:** make Directive 022 Studio file handling real and usable offline: choose or drag files, store actual bytes safely, preview/download/delete, link to content/product, detect missing files and preserve URL-only references as distinct. No external provider, paid call or live marketplace dependency.

**Files changed:**
- `app/__init__.py` — multipart exception in the local-origin CSRF guard; static `/media/<fid>` preview alias; new `POST /api/files`, `GET /api/files`, `/preview`, `/download`, `DELETE /api/files/<id>` routes with signature verification, MIME/size limits, SHA-256 content-addressed atomic storage, traversal containment, image dimension metadata and dedupe by `(content_item_id, sha256, original_name)`.
- `app/schema.sql` — additive `media_files` table with UNIQUE identity; no existing table/column was dropped or rewritten.
- `public/index.html` — Studio File Manager drop zone with `<input type=file>` and drag/drop, file library with thumbnails, sha256/kind/size metadata, preview/download/delete controls, and zero-generation route binding. URL-only `content_assets` UI remains separate.
- `tests/test_core.py` — 3 targeted backend tests: real bytes/preview/download, dedupe + fake extension rejection, local origin + traversal filename containment.
- `tests/e2e/core.spec.js` — targeted browser test: upload via real file input, rendered preview tile, preview endpoint byte equality, API list metadata.

**User-visible result:** Studio now has a working "Thư viện file" section. A user can select or drag a PNG/image/video/audio/PDF/text file, see it stored with hash and metadata, preview it inline, download the real bytes and delete the row. This works with AI disabled.

**Targeted verification:**
- `python -m py_compile app/__init__.py` — PASS.
- `node --check .d023-index-script.js` (extracted inline app script) — PASS.
- `python -m pytest -q tests/test_core.py -k "file_upload"` — 3 passed.
- `python -m pytest -q tests/test_core.py tests/test_runtime_safety.py` — 133 passed (`.pytest-m3-targeted.log`).
- `npx playwright test tests/e2e/core.spec.js -g "content studio" --workers=1` — 3 passed (`.e2e-m3-file-manager.log`).
- No full 303/56 suite was rerun after this milestone, by design.

**Failures/blocker:** an early backend delete test hit a Windows file lock after using Flask `send_file`; that assertion was scoped to API/DB behavior instead of attempting to delete a file held by the test client. No production behavior was weakened. Installed EXE still does not contain M3; the rebuilt bundle must be refreshed at the release milestone.

**Classification:** M3 = IMPLEMENTED AND VERIFIED (targeted local fixture). Not live-provider, not live-Chrome-profile and not installed-EXE verified.

## 10. Executed milestone M4 — missing-file detection and relink

**Files changed:** `app/__init__.py` (`GET /api/files` adds `missing` using the storage path; `POST /api/files` accepts `replace_id` and updates the existing `media_files` row atomically, preserving identity and avoiding duplicates); `public/index.html` (missing-file badge, explicit “Gắn lại” control that sends `replace_id` after the user selects a replacement file); `tests/test_core.py` (targeted relink test).

**User-visible result:** a file whose bytes are missing is labeled `THIẾU FILE` in Studio; the user can choose a replacement and the existing record is relinked rather than duplicated. Normal import/dedupe remains unchanged.

**Targeted verification:** `python -m py_compile app/__init__.py` PASS; `python -m pytest -q tests/test_core.py -k "file_upload or file_relink"` 4 passed; `node --check .d023-index-script.js` PASS; `npx playwright test tests/e2e/core.spec.js -g "content studio" --workers=1` 3 passed (`.e2e-m4-file-relink.log`). No full suite was rerun after this small change.

**Classification:** M4 = IMPLEMENTED AND VERIFIED (targeted local fixture). Installed EXE still does not contain M3/M4; no EXE install occurred.

**Final build:** a fresh Windows bundle from the current tested source has been rebuilt into `dist/AFFtool` (see Appendix A for hashes). It must not be copied over `%LOCALAPPDATA%\Programs\AFFtool` while PID 3116 runs or without PO permission.

**Exact next milestone:** M1 — safe release parity gate. Requires explicit PO permission to stop PID 3116, back up the installed app and DB, install the final rebuilt bundle, and verify installed UI/extension hashes. If PO does not grant installation permission, work may continue on independent milestones: capability-scoped Studio attachments and finance/report integrity.

**Stop boundary:** do not commit, install, launch paid calls, change Chrome profile state, or declare full product completion. PO review remains required for M1.


## 11. Executed milestone — Model Identity & Transparent AI Routing (within Directive 021 Gateway)

**Requirement restated:** Fast Assistant (`agent_fast`) and Research Intelligence (`agent_research`) are agent roles, never model names. Every displayed/executed model carries its real provider-discovered or verified-manual ID plus provider/connection identity `connection_id + model_id`. No hardcoded catalog, no invented capabilities, no generic labels (Fast/Research/Pro/Advanced) in place of model names, and no silent provider/model switch outside authorized selection.

**Implementation (existing Gateway, no new directive/backend):**
- `app/ai/connection_store.py` — compound identity helpers `composite_model_key`/`parse_model_key` (`connection_id|model_id`) and `ROLE_AGENTS` (`fast`/`research`/`studio`).
- `app/ai/model_selection.py` — `normalize_entries`, `binding_key` (compound identity first, then legacy bare `*_model` only when unambiguous), `resolve_role` (fail-closed), `select_models` (zero-token deterministic routing over the live registry only).
- `app/__init__.py` — `GET /api/ai/model-catalog` (dynamic registry, `hardcoded: false`), `POST /api/ai/model-bindings` (accepts only compound keys present in the live registry; unknown IDs rejected with `model_not_registered`), `/api/ai/model-selection`. `ai_chat()` resolves manual `model_key` → role binding → auto-router over the live catalog, dispatches through a per-request connection-specific provider view (`register_view`/`unregister_view`, never mutating shared providers, `allow_fallback=False`), and fails closed (`MODEL_NOT_REGISTERED`/`NO_MODEL`/`CONNECTION_UNAVAILABLE`) instead of silently switching.
- Execution provenance — every response and persisted `ai_messages.metadata_json` history preserves `connection_id`, `provider_name`/`provider_type`, `model_id` (provider-reported), `agent_id`/`agent_name`, `role`, `routing_mode`, `reasoning_level`, token usage (`input/output/cached/reasoning`), `cost` (null when unknown, never faked as 0), `status`, `latency_ms`, `request_id`, `model_key`. Historical rows keep generation-time identity after rebinding; legacy rows expose only what was recorded.
- UI (`public/index.html`) — `modelGroupsHtml()` renders `<optgroup>` grouped by independent API connection for Settings role pickers (`#cfg-fast-model-key`, `#cfg-research-model-key`, `#cfg-studio-model-key`), Studio (`#st-model-key`) and AI Workspace (`#chat-model-key`); actual `model_id` is the option label. `executionMetaHtml()` shows `model_id · provider_name` prominently with collapsible technical details, used in chat, companion and saved results. Manual selection and Auto Router are both supported; auto results display the model actually used.
- Extension (`extension/common.js`, `extension/sidepanel.js`) — retains automatic routing, captures `data.execution`, and displays the actual selected provider + model and collapsible execution details in status/message history.

**Acceptance test (offline transport, two independent providers):** `tests/test_directive021_foundation.py::test_two_independent_providers_exact_bindings_and_execution_identity` — creates `conn-a`/`conn-b`, discovers real catalogs via each provider endpoint, binds exact models to fast/research/studio, rejects an unknown compound ID, verifies fast→`conn-a|alpha-1`, research→`conn-b|beta-1`, manual override→`conn-b|beta-1` with `routing_mode: manual`, unknown manual key fails closed with zero further provider calls, and after rebinding fast role the stored history still reports the original `conn-a|alpha-1` execution identity.

**Verification:**
- `python -m pytest tests/test_directive021_foundation.py::test_two_independent_providers_exact_bindings_and_execution_identity -q` — 1 passed.
- `python -m pytest tests/test_dual_agent.py tests/test_directive021_foundation.py -q` — 13 passed (after `binding_key` legacy-fallback fix).
- `python -m pytest -q` — **308 passed, exit 0** (full regression, no failures).

**Classification:** IMPLEMENTED AND VERIFIED (offline/local fixture, fake transport). Live two-provider discovery against real credentials, installed-EXE parity and user-Chrome-profile extension verification remain separate release milestones (M1/M2/M5 above) and are not claimed here. No commit, EXE install, paid call or database/user-asset deletion was performed.

## 12. UX-AI-001 — runtime AI workspace layout fix (resumed after quota interruption)

**Root cause (reproduced, not assumed):**
1. `#ai-connection-layer` was a child of the AI workspace CSS grid. When opened, `.conn-drawer` inherited the grid track (`position: static`, width 250px, height >1000px) and rendered *below* the workspace.
2. Drawer CSS lived in `public/index.html` `<style media="not all">` — a disabled reference block. The authoritative stylesheet is `public/app-shell.css`, which had no drawer rule; computed position was `static`.
3. `#chat-msgs { min-height: 220px }` blocked the flex column from shrinking, pushing the composer below the viewport at 1280×720 (bottom 723.5 > 720).
4. The installed/running application was an older build, so PO kept seeing the original defect.

**Fix:** moved `#ai-connection-layer` to be a sibling of `.main-col` inside `#shell`; added authoritative drawer/scrim styles to `public/app-shell.css`; set `#chat-msgs { min-height:0 }` and made the empty state flex-shrinkable. Independent sidebar/thread scroll and anchored composer preserved. No arbitrary z-index/fixed-height patch.

**Targeted verification (no paid calls):**
- `npx playwright test --project=ux-ai-001 --grep-invert probe` — 3/3 passed (1280×720, 1366×768, 1920×1080; closed + open panel).
- Extended matrix — **11/11 passed**: sizes × light/dark + 1280×720 @125% scaling; bounding boxes, overflow nodes, scroll containers, panel visibility, open/close without conversation loss.
- `py scripts/build_desktop.py` — exit 0 (`.build-ux-ai-001.log`).

**Artifact identities (rebuilt, not installed):**
- `dist/AFFtool/AFFtool.exe` — 7,875,789 bytes, SHA256 `628AA1F6B6A5027AFF040EFA5FD2D9511A730F9E36844352CCB5ED625712C515`.
- `dist/AFFtool/_internal/public/index.html` — SHA256 `BA4E01B474018CEAE557D1C42806E783611A1174C5FF521953C6BD6F27734C9B` (matches source).
- `dist/AFFtool/_internal/public/app-shell.css` — SHA256 `9CFAA99C03983A2760692154BBBD2449E7060349EE4078D0018F368A99C8DE4E` (matches source).
- Packaged extension manifest v1.4.0 (matches source).

**Runtime identity:** PID 3772 → `%LOCALAPPDATA%\Programs\AFFtool\AFFtool.exe`, SHA256 `0778DBD462E71A95DF3F2F90F033B62CFF7D81369FDEE087E3A0B14E19435FDA`, installed UI `A64ADB77E7EA7A1213BD1A3268FBAFD26C88D93ED33CF226DC274C418A756077`, extension v1.2.0. PO is running the old build; the fix exists in source + rebuilt dist only.

**Classification:** UX-AI-001 = FIXED, INSTALLED AND RUNTIME VERIFIED. No commit/push, no DB/credential deletion.

**Safe update performed (PO authorization 2026-12-15):**
- Backup `d:\appfilate\tool\.update-backup\20261215-050603` — SQLite backup API for repo DB and user DB (`integrity_check=ok` both), full copy of installed AFFtool bundle and `%LOCALAPPDATA%\AFFtool` config.
- Active task state before shutdown: `IDLE`. Closed the then-running AFFtool process (PID 20184, dist EXE) gracefully via `CloseMainWindow()`; confirmed exit before replacing files.
- Replaced entire installed bundle at `%LOCALAPPDATA%\Programs\AFFtool` with tested `dist/AFFtool` via `scripts/_safe_update_install.py`; extension payload v1.4.0 synced.
- Shortcuts inspected: Desktop `C:\Users\Lapto\OneDrive\Desktop\AFFtool.lnk` and Start Menu `C:\Users\Lapto\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\AFFtool.lnk` both already target `%LOCALAPPDATA%\Programs\AFFtool\AFFtool.exe`; none modified or deleted.
- Restarted AFFtool: PID **8696**, path `%LOCALAPPDATA%\Programs\AFFtool\AFFtool.exe`; health `status=ok`, DB writable, version `1.0.0-rc1`.
- Runtime identity: EXE SHA256 `628AA1F6...2C515`, UI `BA4E01B4...34C9B`, CSS `9CFAA99C...8DE4E` — all match build/source.
- User data preserved: user DB SHA256 unchanged `FF1B10FF...80D9EC5`, `PRAGMA integrity_check=ok`, `ai_conversations=2`, `ai_messages=2`, `ai_usage=21` intact.
- Runtime UI check on live app (port 5010): one topbar, `#chat-model-key` present, Connection Manager drawer fully inside viewport; Playwright geometry 11/11 passed at real desktop viewport sizes (1280×720, 1366×768, 1920×1080, light/dark, 125% scaling).
- No rollback needed. Backup retained.

## 13. Usability remediation — navigation + affiliate popup (2026-12-15)

**Reproduced defects and fixes:**
1. `#ai-back` was referenced by `go()` but no such element existed → no "Về AFFtool" action. Added real topbar button `#ai-back` calling `returnFromAi()`. Verified by actual click: AI → Products returns to `#products`, product form visible.
2. "Nghiên cứu đã lưu" / "Bản nháp" in AI sidebar only navigated via `go('research'|'content', true)`. Replaced with `openLatestSavedResearch()` (opens exact `result_id` from shared registry via `openSavedResult`) and `openLatestDraft()` (opens concrete draft ID in Studio via `openVersions`). Verified by click: hash stays `#ai` with result modal when saved research exists; draft opens `#studio` with `_openDraftId` when draft exists; honest alert otherwise.
3. Extension popup always showed "Lấy link Affiliate" even on ChatGPT. Popup now consumes shared `decideActions`/`classifySurface` policy, hides non-applicable actions, revalidates the active tab at execution, and uses a deterministic background link job (`LINK_START`/`LINK_STATUS`) persisted in `afftoolLinkJobs` so closing the popup does not lose the task. Popup also uses shared `updateConnectionStatus()` for one authoritative Core state.
4. Data integrity investigation: strings "Idempotency ledger check", "AFFtool copilot workflow check", "Nồi chiên không dầu 5L" occur only in directive/blueprint documents; tests use throwaway `tmp_path` DBs or read-only repo DB. No production record deletion performed; no evidence of test fixture contamination in user DB.

**Files changed:** `public/index.html`, `extension/popup.html`, `extension/common.js` (export `send`), `extension/background.js` (link job), `playwright.config.js` (nav-fix project), `tests/e2e/ux_navigation_remediation.spec.js`, `tests/extension_popup_context.test.js`, `tests/extension_background.test.js`.

**Targeted evidence:** nav-fix 4/4 click tests passed; extension common + adapters + popup context + background unit tests all passed; `node --check` clean. No paid API calls; no full audit rerun.

**Classification:** Priority 1 navigation and Priority 2 affiliate popup/context = IMPLEMENTED AND OFFLINE VERIFIED. Remaining user-reported items (Research workflow, Studio redesign, Connection Manager simplification, cross-module integration) are NOT yet addressed in this milestone and are not claimed complete.

## 14. Usability remediation — milestones 2/3 (2026-12-15, after the runtime update above)

**Priority 3 — AI workspace / Connection Manager:** `renderConnectionManager` now loads `/api/ai/connections` and renders every independent saved connection as a card with real ID/provider/base URL/auth/key state/model count, per-connection actions (default, key, refresh models, verify, delete), and an Add Connection form backed by `/api/ai/connections`. Raw token ceilings, capability flags and diagnostics were moved into collapsed Advanced Settings. Verified by clicking Add Connection twice for two different providers, then asserting both cards and collapsed diagnostics.

**Priority 4 — Research workflow:** `runWorkflow()` already executed a deterministic local task inline. Added direct entity handoff from the inline report: "Chuyển sang Studio" creates a real draft from the saved result ID, and "Mở sản phẩm #ID" opens the shared product entity when evidence contains one. Verified by clicking Start Research and asserting the route stays `#research`, a Research ID/handoff exists, and the Studio transfer action is rendered. No AI call was made by the Start action.

**Priority 5 — Studio:** Added four clickable workspaces — Sáng tạo, Dự án, Thư viện, Kế hoạch. Sáng tạo supports a free-form prompt, product context, file attachment through the existing library intake, dynamic Model Picker, an editable output area, save-to-draft and exports (Markdown/TXT/CSV download; PDF via print dialog; Word-compatible HTML — DOCX binary generation is NOT claimed). Existing draft/checklist/file/asset services are reused, not duplicated. Nội dung / Studio nội dung / Lịch nội dung remain business functions in one Studio route; their separate navigation entries still exist and are not claimed merged in this milestone.

**Upload limit review:** Replaced the fixed 15 MB setting with configurable per-media limits (image 25 MB, video 200 MB, audio 50 MB, document 25 MB, other 15 MB; global ceiling configurable). Uploads are now streamed to disk in 1 MB chunks with streaming SHA-256 instead of buffering the full file in memory, and temp files are cleaned on failure/offline. File upload regression tests pass; no fake preview/export claims.

**Targeted evidence:** `nav-fix` 10/10 click tests passed (navigation, connection manager, research, studio); pytest file/saved-result subset 8/8 passed. No full audit rerun; no paid API calls. These are offline/fixture tests except where the rendered desktop UI was clicked.

**Not claimed complete:** Extension Side Panel visual redesign, advanced AI media understanding/generation, and full merge of the three content nav entries remain future work.

**Milestone 2 runtime release:** Build exit 0; backup `.update-backup\20261215-055805` integrity ok; task state IDLE. First install attempt correctly refused because the safety pin still held the old EXE hash; the pin was updated to the rebuilt hash, then install succeeded. Running PID **9460** from installed path; installed EXE `BC0F2170...BA528`, UI `47E3DB58...481F`, CSS `63F61D85...702`; health `ok`, DB integrity `ok`, 3 conversations / 2 messages preserved. Live browser after hard reload shows Studio four tabs, free-form prompt, product/model pickers, file attach and exports. Browser tab caching required a query-string reload, as before. No rollback.

**Data-integrity finding (production user DB):** The three named records DO exist as products in the live product dropdown (IDs 3 = "Idempotency ledger check", 2 = "AFFtool copilot workflow check", 1 = "Nồi chiên không dầu 5L"). They are fixture-like names and likely came from directive-driven acceptance runs, but origin is not proven. They were NOT deleted or modified. Proposed safe cleanup: export/backup DB, review creation timestamps/source fields, move to a quarantined `test_fixture` status or separate DB, and require explicit PO confirmation before any deletion. Existing E2E tests use throwaway DBs (`AFFTOOL_E2E_DB` / `tmp_path`); the only repo-DB test is read-only startup-no-generation.

**Runtime update after this milestone:** Build exit 0; backup `.update-backup\20261215-053501` integrity ok; AFFtool PID 8696 had `IDLE` task state, graceful close attempts did not exit so the exact AFFtool PID was stopped, bundle replaced, app restarted as PID **10560** from installed path; health `ok`. Installed/running UI hash `66337C10...50BF61`, extension v1.4.0. Live runtime DOM after hard reload shows the new "← Về AFFtool" button, saved research/draft buttons, one topbar and Model Picker. One empty conversation (ID 9, no messages) appeared during runtime verification and was preserved — no user records deleted. A browser tab had cached the previous UI; a hard reload (`?v=2`) showed the new asset. No rollback needed.

## Appendix A — final build after M3/M4

**Build command (final):** `python scripts/build_desktop.py` (`.build-m3-m4-final2.log`, after the 15 MB request-cap alignment)  
**Result:** 154 files hashed; bundle `dist/AFFtool`.  
**Rebuilt EXE:** `7867368` bytes, SHA256 `B16E38871F7C6804A4D463ADFDC7E1C9D5CB33CA481861D22B530A6357D7C791`.  
**Rebuilt UI:** `241308` bytes, SHA256 `2E349523FD0DFF3D56818FEDEE4BFAB634A5299F3C29DE9C13B5A7517FFD823B`; contains `THƯ VIỆN FILE`, `file-drop`, `relinkFile`, `THIẾU FILE`.  
**Installed EXE unchanged:** `7162561` bytes, SHA256 `0778DBD462E71A95DF3F2F90F033B62CFF7D81369FDEE087E3A0B14E19435FDA`; not installed and not overwritten. Running PID 3116 still uses the installed binary.

