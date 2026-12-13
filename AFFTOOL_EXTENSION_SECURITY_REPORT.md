# AFFTOOL_EXTENSION_SECURITY_REPORT.md

## 1. Scope

Security audit of AFFtool Browser Copilot 1.3.0 in `extension/` and the related Core endpoints (`app/__init__.py`). Review covers MV3 CSP, permissions, host permissions, sender validation, API allowlist, pairing token, local identity, redirects, input schema, prompt injection, context isolation, sensitive-data exposure, storage privacy, and lifecycle.

## 2. Manifest and permission scope

```json
{
  "manifest_version": 3,
  "permissions": ["sidePanel", "storage", "activeTab", "scripting", "tabs"],
  "host_permissions": ["http://127.0.0.1/*", "http://localhost/*"]
}
```

- No `all_urls`, no wildcard web host permissions, no relaxed `content_security_policy`.
- `activeTab` + `scripting` are used only after an explicit user action; content is never read on install, tab navigation, or background timer.
- `tabs` is used for titles/URLs to classify pages and to let the user select tabs for comparison; no URL content is inferred.
- Host permissions are limited to loopback so pairing tokens and capture payloads cannot be sent to arbitrary hosts.

**Verified:** Playwright MV3 acceptance parses the manifest, checks no inline scripts/event handlers, and confirms zero CSP/page errors in options, popup, and side panel.

## 3. Local API identity, allowlist, and redirects

- `normalizeApiBase()` and `allowHttpUrl()` accept only `http(s)://127.0.0.1[:port]` or `http(s)://localhost[:port]`; embedded credentials, userinfo, and other schemes are rejected.
- `resolveApiBase()` probes known local ports (5010, 5000, 5177, 5200) with a 1.5 s timeout and verifies `/api/health` identifies `app: afftool`.
- All `fetch` calls use `redirect: "manual"`. A redirect is not followed, so a token cannot be forwarded to a redirected host.
- Pairing token is sent only after identity verification and only to the resolved loopback API base.
- Unknown services on a probed port yield `wrong_port`; incompatible versions yield `version_mismatch`.

## 4. Pairing token lifecycle

- Pairing code is 6 digits, short-lived (5 minutes), created in AFFtool Settings.
- Extension stores only the resulting token in `chrome.storage.local`; no AI provider key is stored.
- `connectionStatus()` verifies the token against a token-protected endpoint. 401 yields `token_rejected` and no "connected" claim.
- Revoke process: revoke in Core Settings, generate a new code, pair again from Options; stale token is replaced. `PRIVACY.md` and `README.md` document this.
- Backend uses `secrets.compare_digest` for token comparison and validates `Origin: chrome-extension://…` on capture.

## 5. Input schema and deduplication

- `POST /api/extension/capture` requires a valid token and origin; idempotency key must be 8–160 characters.
- `ai_request_ledger` stores `extension_capture|{idem}` responses; replay returns the prior product ID with `duplicate_suppressed: true`.
- Existing products are matched by platform + product ID (or exact product URL), never by name. Null fields from a later capture never erase stored non-null verified fields; verified `data_status` is not downgraded.
- AI payload validates mode, contexts, `request_id`, `task_id`, and page snapshot shape. Unsaved snapshots are explicit; the extension never invents a product ID.

## 6. CSP and code injection

- MV3 default CSP retained; no inline `<script>`, no inline event handlers, no `javascript:` URLs in shipped pages.
- `chrome.scripting.executeScript` injects the `pageSnapshot()` function only on explicit user action. It reads public DOM/meta/JSON-LD fields only.
- DOM rendering uses `textContent` and `createElement`; no `innerHTML` with page-derived data. E2E confirms a fixture `<img onerror>` payload renders as inert text and no image element is created.

## 7. Prompt injection and context isolation

- Page text is treated as untrusted data: it is sent as structured `page_snapshot` fields, not as instructions.
- Extension does not expose a tool executor; all orchestration tools live in Core with its allowed-context policy.
- AI results are bound to request/task/conversation/snapshot signature. Late or mismatched responses are ignored and are not saved to a new product/task.
- Unsaved snapshot analysis uses `product_id: null` and has no implicit write side effects.

## 8. Sensitive data exposure

| Data | Handled? |
| --- | --- |
| Cookies / passwords / session tokens | Not read, not stored, not transmitted |
| Browser history | Not read |
| Private form fields | Not read; pageSnapshot targets public product metadata |
| Pairing token | Stored locally, sent only to verified loopback Core |
| AI provider key | Never present in extension |
| Capture payloads | Stored in local outbox, then local Core SQLite |
| Affiliate links | Only user-supplied official links; no rewriting |

## 9. Storage privacy and lifecycle

- `chrome.storage.local` keys: settings (`apiBase`, `token`), `afftoolOutbox`, and scoped `chat.sidepanel.*` / `chat.popup.*`.
- Outbox rows include idempotency key, product snapshot, status, and error text; no cookies/tokens from pages.
- In-flight chat state restored after worker restart becomes UNKNOWN, never auto-resent.
- Outbox replay is manual; duplicate replay is suppressed by Core. This prevents accidental repeated writes after restart.

## 10. Security findings and disposition

| Finding | Baseline risk | Disposition |
| --- | --- | --- |
| Arbitrary API base / redirect token forwarding | High | Fixed by loopback allowlist + manual redirects + identity probe |
| Loose hostname matching | Medium | Fixed by exact suffix domain validation |
| Shared chat storage | Medium | Fixed by scoped keys |
| Unconfirmed cancellation claim | Medium | Fixed by backend-confirmation-only state |
| Stale AI result saved to new context | Medium | Fixed by explicit ID/snapshot binding |
| Name-only product merge | High | Fixed by canonical identity |
| Attribute/DOM injection via page data | Medium | Fixed by textContent rendering; E2E XSS check |
| BOM/parse fragility in manifest | Low | Fixed by BOM removal from all extension sources |
| No store icon assets | Low (release readiness) | Remaining; does not affect local MV3 runtime safety |

## 11. Residual risks / blocked checks

- Shopee/TikTok Affiliate APIs require account authorization; no official API integration was possible without credentials. The extension accepts user-pasted official links instead.
- Real marketplace script injection may be blocked by CSP/network conditions on the live sites; this is handled as missing-field/BLOCKED, not bypassed.
- Chrome Web Store review and signing are out of scope for this release; architecture is prepared for future submission.

## 12. Security conclusion

The shipped extension is least-privilege, loopback-only, explicit-action, and Core-mediated. It contains no independent AI provider path, no background data collection, no sensitive browser-data extraction, and no automatic external publishing. All known security defects from the directive are remediated or explicitly marked blocked above.
