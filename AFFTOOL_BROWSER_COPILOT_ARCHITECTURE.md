# AFFTOOL_BROWSER_COPILOT_ARCHITECTURE.md

## 1. Principles

- Chrome is the primary runtime: MV3 service worker, Side Panel API, Chrome Storage, Chrome Scripting, activeTab/tabs with least privilege.
- One source of truth for AI and orchestration: AFFtool Core. No separate AI provider calls, no API keys in the browser.
- Side Panel is the workspace; popup is a quick launcher only.
- Every action is explicit: read page, save product, send AI request, replay outbox, publish package.
- No fabricated commerce data; provenance and missing fields are first-class.
- Core SQLite (`affiliate.db`) remains authoritative for products/content/tasks.

## 2. Component map

```
Chrome tab (Shopee / TikTok Shop / Lazada / social / research)
  |  activeTab + scripting, only on user action
  v
extension/common.js
  pageSnapshot() -> readTabSnapshot()
  detectPlatform() / classifyPage() / pageActions()
  extractTabProduct() -> Smart Capture V2
  canonicalIdentity() / affiliateLinkClass() / parseCommission()
  ChatSession (scoped state, request/task/snapshot binding)
  compareProducts() (local arithmetic)
  |  chrome.runtime.sendMessage
  v
extension/background.js (MV3 service worker)
  STATUS / PAIR / API / CAPTURE / OUTBOX_LIST / OUTBOX_REPLAY
  allowHttpUrl() + resolveApiBase() + differentiated timeoutFor()
  afftoolOutbox in chrome.storage.local
  |  loopback only, redirect: manual, X-Extension-Token
  v
AFFtool Core (Flask, affiliate.db, Unified API Gateway)
  /api/health, /api/extension/pair-code, /api/extension/capture
  /api/products, /api/ai/status, /api/ai/chat
  /api/ai/tasks/{id}/cancel, /transport-cancelled
  /api/ai/conversations, /api/ai/saved-results
  Dual Agent: agent_fast / agent_research
  ai_request_ledger (idempotency + error/usage tracking)
```

## 3. Page Context Engine

`PAGE_TYPES` and `classifyPage()` classify pages into:

- `marketplace_product`
- `affiliate_marketplace`
- `product_listing`
- `video`
- `creator_dashboard`
- `social_publishing`
- `research`
- `unsupported`

`pageActions()` maps product/affiliate pages to "Đọc trang", "Đánh giá cơ hội", "Tạo nội dung quảng bá", "Lưu sản phẩm", "So sánh sản phẩm", "Hỏi AI"; listing/video/dashboard pages get context-appropriate actions; unsupported pages expose no product capture action. Only metadata (URL/title) is used until the user triggers a read; content is read via `chrome.scripting.executeScript` with `pageSnapshot()`.

SPA/tab safety: `refreshTabInfo()` listens to `tabs.onActivated` and `tabs.onUpdated`; `captureToken` invalidates async reads; tab ID, URL, and `snapshot_signature` must match before context/AI use.

## 4. Smart Capture V2

Fields: name, price, currency, price range where available, commission (only with source), rating, rating count, public image, availability when present, product URL, canonical URL, product/shop/variant ID, affiliate URL (user-supplied only), captured timestamp, missing fields, provenance, snapshot signature.

Adapter priority: platform adapter → public page meta/JSON-LD → user input. Nothing is invented. Product pages never claim a commission rate; affiliate marketplace pages label the displayed rate as account-specific. `affiliateLinkClass()` distinguishes product URL, canonical URL, official affiliate candidate, short affiliate candidate, campaign tracking, shopping anchor, and unverified links without rewriting tracking parameters.

## 5. Durable outbox and idempotency

1. User clicks Lưu sản phẩm.
2. `capture()` creates an idempotency key from request ID plus canonical identity.
3. `background.js` writes `{idempotency_key, product, status}` into `afftoolOutbox` before fetch.
4. Core verifies token/origin, checks `ai_request_ledger` for `extension_capture|{idem}`, then inserts/updates by canonical identity, preserving existing non-null verified fields.
5. Background marks row synced; on uncertainty it leaves the row pending/error and never reports success.
6. User explicitly clicks "Đồng bộ lại Outbox" to replay; duplicates return `duplicate_suppressed: true`.

## 6. Chat and Dual Agent pipeline

- `ChatSession` is instantiated per UI scope. Storage keys: `chat.sidepanel.*`, `chat.popup.*`.
- Each send creates `requestId` + `taskId`, binds `conversationId`, and includes `snapshot_signature` via `page_snapshot.data_version` when saved.
- Default mode is `agent_fast`; `agent_research` is only used when the user clicks "Nghiên cứu chuyên sâu". No two agents run concurrently by default.
- Single-flight lock prevents duplicate generation. Stop sends real task IDs to Core cancel and transport-cancelled endpoints; unknown transport state is never called success.
- Unsaved snapshots can be analyzed without saving a product; `product_id` is `null` and the snapshot is explicit.

## 7. One-click content workflow

Capture → validate → context → generate → review → save/copy → publishing package, all inside Side Panel. Channel select covers TikTok, Facebook, Instagram, YouTube Shorts. Output can include hook, caption, CTA, script, storyboard, hashtags, image prompt (only if capability exists), and the affiliate link the user supplied. Results are linked to Core via conversation/task/request IDs and can be saved to `/api/ai/saved-results`.

Publishing assistance prepares a JSON package and user guidance. It does not auto-post, bypass CAPTCHA, bulk publish, or assume TikTok Product Anchor equals an ordinary affiliate URL.

## 8. Opportunity Intelligence

Local arithmetic runs first: estimated commission = price × rate / 100; rating and rating count shown when available; data-quality gaps listed. If sales figures are absent, no score is invented and no model is called. Research Intelligence requires explicit selection or an allowed policy.

## 9. Browser-first orchestration

Common requests such as "Tạo kịch bản TikTok cho sản phẩm này", "So sánh 3 sản phẩm đang mở", "Lưu sản phẩm và chuẩn bị bài đăng Facebook", and "Phân tích sản phẩm này có đáng làm Affiliate không" are handled by Side Panel actions and Core tools. The user is not sent through Product Intelligence → Research → Content Studio → Campaign → Task screens for ordinary work. Those modules remain services/tools behind the orchestration.

## 10. Connection states

| State | Meaning |
| --- | --- |
| `ready` + `ai_ready` | AFFtool paired and AI live-usable |
| `ready` + not `ai_ready` | Paired, AI not verified |
| `online_unpaired` | Desktop online; extension not paired — not connected |
| `token_rejected` | Pairing token rejected (401) |
| `version_mismatch` | Backend incompatible |
| `wrong_port` | A service answered but is not AFFtool |
| offline | No verified local Core |

## 11. Security boundaries

- No `all_urls`; host permissions only loopback.
- API base normalized to loopback, credentials stripped, redirects manual.
- Token sent only after `/api/health` identity verification.
- No cookies, passwords, session tokens, form secrets, or background page reading.
- MV3 CSP: no inline scripts/event handlers; no relaxed `content_security_policy`.
- Sender/origin validation on backend capture; schema checks for idempotency key, mode, and page snapshot.

## 12. Chrome Web Store readiness

The architecture is MV3-compatible and follows Web Store expectations on least privilege, single-purpose disclosure, local-only data handling, and no hidden collection. Store publication still requires standard listing assets (icons, screenshots, store description) and review; this release uses unpacked loading and does not claim store approval.

## 13. Source path

Final extension source: `D:\appfilate\tool\extension` (repository path `extension/`), version `1.3.0`, entry points `background.js`, `sidepanel.html`, `popup.html`, `options.html`.
