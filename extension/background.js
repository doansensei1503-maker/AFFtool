// Background service worker: side panel + local API proxy (Browser Copilot).
// SECURITY: only loopback AFFtool endpoints are reachable. The extension can
// never call arbitrary hosts/paths, and writes require the pairing token.
// No AI provider or API key ever lives here - only the short-lived pairing token.
chrome.sidePanel?.setPanelBehavior?.({ openPanelOnActionClick: false }).catch?.(() => {});

// --- API base discovery (loopback only) ---
// 5010 = packaged EXE, 5000 = default dev runtime, 5177 = Playwright E2E, 5200 = alt dev.
const DISCOVERY_PORTS = [5010, 5000, 5177, 5200];
const FALLBACK_API = "http://127.0.0.1:5010";
const ALLOWED_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]", "::1"]);
// Long AI tasks must NEVER share the health-check timeout (EXT-004).
const TIMEOUTS = Object.freeze({ probe: 1500, read: 8000, write: 15000, ai: 300000 });
// Minimum AFFtool backend this extension speaks to (Core chat endpoints).
const MIN_BACKEND_MAJOR = 1;
const AUTH_PATHS = new Set([
  "/api/extension/capture", "/api/extension/outbox/replay", "/api/ai/chat",
  "/api/ai/saved-results", "/api/ai/conversations", "/api/affiliate-links", "/api/affiliate-links/generate",
]);

// --- allowlists (fail closed) ---
const READ_PATTERNS = [
  /^\/api\/health$/,
  /^\/api\/products(\/\d+)?$/,
  /^\/api\/affiliate-links$/,
  /^\/api\/affiliate-links\/generate$/,
  /^\/api\/extension\/pairing-status$/,
  /^\/api\/ai\/conversations$/,
  /^\/api\/ai\/conversations\/\d+\/messages$/,
  /^\/api\/ai\/tasks\/[A-Za-z0-9._:-]{1,120}$/,
  /^\/api\/ai\/tasks\/active$/,
  /^\/api\/ai\/saved-results$/,
  /^\/api\/ai\/status$/,
  /^\/api\/ai\/models$/,
  /^\/api\/ai\/model-selection$/,
  /^\/api\/ai\/capabilities$/,
  /^\/api\/ai\/connections\/providers\/capabilities$/,
];
const WRITE_PATTERNS = [
  /^\/api\/extension\/capture$/,
  /^\/api\/extension\/pair$/,
  /^\/api\/affiliate-links$/,
  /^\/api\/affiliate-links\/generate$/,
  /^\/api\/products\/\d+\/(consumer|content)$/,
  /^\/api\/products\/\d+\/content-drafts$/,
  /^\/api\/ai\/chat$/,
  /^\/api\/ai\/conversations$/,
  /^\/api\/ai\/tasks\/[A-Za-z0-9._:-]{1,120}\/(cancel|transport-cancelled)$/,
  /^\/api\/ai\/saved-results$/,
  /^\/api\/ai\/saved-results\/[A-Za-z0-9._:-]{1,120}\/to-draft$/,
];
// Forwarded request headers (allowlist: never cookies, never API keys).
const ALLOWED_HEADERS = new Set(["x-request-id", "idempotency-key"]);

function apiUrl(apiBase, path) {
  let base, url;
  try { base = new URL(apiBase); url = new URL(path, base); } catch { return null; }
  if (!ALLOWED_HOSTS.has(base.hostname)) return null;
  if (url.origin !== base.origin) return null;
  return url;
}

function normalizeBase(value) {
  try {
    const u = new URL(String(value || ""));
    if (u.protocol !== "http:" && u.protocol !== "https:") return null;
    if (!ALLOWED_HOSTS.has(u.hostname)) return null;
    if (u.username || u.password) return null;
    if (u.pathname && u.pathname !== "/") return null;
    if (u.search || u.hash) return null;
    return u.origin;
  } catch { return null; }
}

// Product/affiliate URLs may have paths and tracking parameters; only the
// origin is restricted. They are never sent to arbitrary hosts by the proxy.
function allowHttpUrl(value) {
  try {
    const u = new URL(String(value || ""));
    if (u.protocol !== "http:" && u.protocol !== "https:") return false;
    if (u.username || u.password) return false;
    if (!u.hostname) return false;
    // Reject embedded credentials and javascript/data style values; tracking
    // parameters are preserved untouched so we never rewrite platform rules.
    return /^https?:\/\//i.test(String(value || "").trim());
  } catch { return false; }
}

function patternAllowed(pathname, method) {
  const table = (method === "GET" || method === "HEAD") ? READ_PATTERNS : WRITE_PATTERNS;
  return table.some((re) => re.test(pathname));
}

// Strict host + product-path validation for the one-click Shopee link engine.
function detectShopeeProduct(value) {
  try {
    const u = new URL(String(value || ""));
    const host = u.hostname.toLowerCase().replace(/\.$/, "");
    if (!(host === "shopee.vn" || host.endsWith(".shopee.vn"))) return false;
    return /-i\.\d+\.\d+/.test(u.pathname);
  } catch { return false; }
}
// Minimal schema validation: never forward unknown fields to the desktop app.
function validateBody(pathname, body) {
  if (body == null) return null;
  if (typeof body !== "object" || Array.isArray(body)) return "body must be an object";
  if (pathname === "/api/extension/capture") {
    if (typeof body.name !== "string" || !body.name.trim() || body.name.length > 300) return "invalid product name";
    if (body.price != null && (typeof body.price !== "number" || !Number.isFinite(body.price))) return "invalid price";
    if (body.commission_rate != null && typeof body.commission_rate !== "number" &&
        !(typeof body.commission_rate === "string" && /^\d+(\.\d+)?$/.test(body.commission_rate))) return "invalid commission rate";
    if (body.product_url && !allowHttpUrl(body.product_url)) return "invalid product URL";
    if (body.source_url && !allowHttpUrl(body.source_url)) return "invalid source URL";
    if (typeof body.idempotency_key !== "string" || body.idempotency_key.length < 8 ||
        body.idempotency_key.length > 160) return "invalid idempotency key";
  }
  if (pathname === "/api/affiliate-links") {
    if (!allowHttpUrl(body.url)) return "invalid affiliate URL";
    if (body.product_id != null && !/^\d+$/.test(String(body.product_id))) return "invalid product_id";
  }
  if (pathname === "/api/affiliate-links/generate") {
    const p = body.product || {};
    if (!p || typeof p !== "object" || Array.isArray(p)) return "invalid product object";
    if (String(p.platform || "shopee") !== "shopee") return "unsupported platform";
    if (!detectShopeeProduct(p.product_url || p.canonical_url || "")) return "invalid product URL for link generation";
    if (p.id != null && !/^\d+$/.test(String(p.id))) return "invalid product_id";
    if (p.canonical_identity != null && (typeof p.canonical_identity !== "string" || p.canonical_identity.length > 160)) return "invalid canonical identity";
    if (body.sub_id != null && typeof body.sub_id !== "string") return "invalid sub_id";
    if (body.channel != null && typeof body.channel !== "string") return "invalid channel";
  }
  if (pathname === "/api/extension/pair" && !/^\d{6}$/.test(String(body.pairing_code || ""))) return "invalid pairing code";
  if (pathname === "/api/ai/chat") {
    if (typeof body.message !== "string" || !body.message.trim() || body.message.length > 4000) return "invalid message";
    if (body.mode != null && !["chat", "deep_research"].includes(body.mode)) return "invalid mode";
    if (body.conversation_id != null && typeof body.conversation_id !== "number" &&
        !/^\d+$/.test(String(body.conversation_id))) return "invalid conversation_id";
    if (body.contexts != null && (!Array.isArray(body.contexts) ||
        body.contexts.some((c) => typeof c !== "string"))) return "invalid contexts";
    if (body.product_id != null && typeof body.product_id !== "number" &&
        !/^\d+$/.test(String(body.product_id))) return "invalid product_id";
    if (body.task_id != null && (typeof body.task_id !== "string" || body.task_id.length > 120)) return "invalid task_id";
    if (body.request_id != null && (typeof body.request_id !== "string" || body.request_id.length > 120)) return "invalid request_id";
    if (body.page_snapshot != null) {
      if (typeof body.page_snapshot !== "object" || Array.isArray(body.page_snapshot)) return "invalid page_snapshot";
      const s = body.page_snapshot;
      if (s.name != null && (typeof s.name !== "string" || s.name.length > 200)) return "invalid page_snapshot name";
      if (s.price != null && (typeof s.price !== "number" || !Number.isFinite(s.price))) return "invalid page_snapshot price";
      if (s.source_url != null && !allowHttpUrl(s.source_url)) return "invalid page_snapshot URL";
    }
  }
  if (pathname === "/api/ai/saved-results" && !String(body.content || "").trim()) return "invalid saved result content";
  if (pathname === "/api/ai/conversations" && body.title != null &&
      (typeof body.title !== "string" || body.title.length > 120)) return "invalid conversation title";
  return null;
}

async function settings() {
  const s = await chrome.storage.local.get(["apiBase", "token"]);
  const raw = String(s.apiBase || "").trim();
  // A stored but invalid base fails closed: never silently ignore it.
  return { apiBase: normalizeBase(raw), rawBase: raw, invalidBase: Boolean(raw) && !normalizeBase(raw),
           token: s.token || "" };
}

function candidates(preferred) {
  const out = [];
  if (preferred) out.push(preferred);
  for (const port of DISCOVERY_PORTS) {
    const base = `http://127.0.0.1:${port}`;
    if (!out.includes(base)) out.push(base);
  }
  return out;
}

async function probe(base, path = "/api/health") {
  const url = apiUrl(base, path);
  if (!url) return { state: "blocked" };
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUTS.probe);
  try {
    const res = await fetch(url.toString(), { signal: controller.signal, redirect: "error" });
    if (res.status >= 300 && res.status < 400) return { state: "blocked", status: res.status };
    const ct = res.headers.get("content-type") || "";
    const data = ct.includes("json") ? await res.json() : await res.text();
    return { state: "reachable", status: res.status, data };
  } catch {
    return { state: "offline" };
  } finally {
    clearTimeout(timer);
  }
}

function majorOf(version) {
  const m = String(version || "").match(/(\d+)\./);
  return m ? Number(m[1]) : 0;
}

// Resolve the AFFtool base: stored base first, then well-known loopback ports.
// Identity is checked via /api/health (app === "afftool"), never "something answers".
async function resolveApiBase(preferred) {
  let sawForeign = false;
  for (const base of candidates(preferred)) {
    const r = await probe(base);
    if (r.state !== "reachable") continue;
    if (!(r.status === 200 && r.data && r.data.app === "afftool")) { sawForeign = true; continue; }
    const version = r.data.version || "";
    if (majorOf(version) < MIN_BACKEND_MAJOR) {
      return { state: "version_mismatch", apiBase: base, version };
    }
    return { state: "online", apiBase: base, version, health: r.data };
  }
  return { state: sawForeign ? "wrong_port" : "offline", apiBase: null };
}

// Desktop readiness, pairing validity and AI readiness are three different facts.
async function connectionStatus() {
  const { apiBase, token } = await settings();
  const found = await resolveApiBase(apiBase);
  if (found.state !== "online") return { ...found, state: found.state, paired: false, ai_ready: false };
  if (!token) return { ...found, state: "online_unpaired", token: false, paired: false, ai_ready: false };
  const url = apiUrl(found.apiBase, "/api/products");
  try {
    const res = await fetch(url.toString(), { headers: { "X-Extension-Token": token }, redirect: "error" });
    if (res.status === 401) return { ...found, state: "token_rejected", token: true, paired: false, ai_ready: false };
  } catch { /* health already answered; product probe is advisory */ }
  const ai = await callApi("/api/ai/status", { method: "GET", auth: false }).catch(() => null);
  const aiReady = Boolean(ai && ai.ok && ai.data && ai.data.live_usable === true);
  return { ...found, state: "ready", token: true, paired: true, ai_ready: aiReady,
           label: aiReady ? "Sẵn sàng AI" : "Đã ghép nối · AI chưa xác minh" };
}

function timeoutFor(pathname, method) {
  if (pathname === "/api/ai/chat") return TIMEOUTS.ai;
  if (pathname === "/api/ai/tasks/active" || pathname.startsWith("/api/ai/tasks/")) return TIMEOUTS.read;
  return (method === "GET" || method === "HEAD") ? TIMEOUTS.read : TIMEOUTS.write;
}

async function callApi(path, { method = "GET", body = null, auth, headers: extraHeaders = null } = {}) {
  const { apiBase, token, invalidBase } = await settings();
  if (invalidBase) return { ok: false, status: 0, data: { error: "blocked: non-loopback or malformed API base" } };
  const base = apiBase || (await resolveApiBase(null)).apiBase;
  if (!base) return { ok: false, status: 0, data: { error: "offline: AFFtool không phản hồi trên cổng đã dò" } };
  const url = apiUrl(base, path);
  if (!url) return { ok: false, status: 0, data: { error: "blocked: non-loopback or malformed API base" } };
  if (!patternAllowed(url.pathname, method)) {
    return { ok: false, status: 403, data: { error: `blocked: ${method} ${url.pathname} not in extension allowlist` } };
  }
  const schemaError = validateBody(url.pathname, body);
  if (schemaError) return { ok: false, status: 400, data: { error: schemaError } };
  // Writes always carry the pairing token (single place, never per-feature).
  if (auth === undefined) auth = method !== "GET" && AUTH_PATHS.has(url.pathname);

  const headers = { "Content-Type": "application/json" };
  if (auth) headers["X-Extension-Token"] = token;
  if (extraHeaders && typeof extraHeaders === "object") {
    for (const [k, v] of Object.entries(extraHeaders)) {
      const key = String(k).toLowerCase();
      if (ALLOWED_HEADERS.has(key) && typeof v === "string" && v.length <= 200) headers[k] = v;
    }
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutFor(url.pathname, method));
  try {
    const res = await fetch(url.toString(), { method, headers, signal: controller.signal, redirect: "error",
      body: body ? JSON.stringify(body) : undefined });
    if (res.status >= 300 && res.status < 400) {
      return { ok: false, status: res.status, data: { error: "blocked: redirect refused" } };
    }
    const ct = res.headers.get("content-type") || "";
    const data = ct.includes("json") ? await res.json() : await res.text();
    return { ok: res.ok, status: res.status, data };
  } catch (err) {
    return { ok: false, status: 0, data: { error: String(err && err.name === "AbortError" ? "timeout" : err) } };
  } finally {
    clearTimeout(timer);
  }
}

// MV3 restart-safe helpers: workers are ephemeral, so correctness lives in
// chrome.storage and the Core task ledger. Deduplicate in-flight writes by
// stable identity (request/task/capture) to prevent duplicate paid requests
// after a side-panel reopen or worker restart.
const inflight = new Map();
function inflightKey(msg) {
  const opts = msg.opts || {};
  const headers = opts.headers || {};
  const rid = String(headers['x-request-id'] || headers['X-Request-Id'] || '');
  if (rid) return `req:${rid}`;
  if (msg.type === 'API' && msg.path === '/api/ai/chat' && opts.body && opts.body.task_id) return `task:${opts.body.task_id}`;
  if (msg.type === 'CAPTURE' && msg.product) return `capture:${msg.product.idempotency_key || msg.product.product_url || msg.product.name}`;
  return null;
}
function withDedupe(msg, run) {
  const key = inflightKey(msg);
  if (!key) return run();
  if (inflight.has(key)) return inflight.get(key);
  const p = Promise.resolve().then(run).finally(() => inflight.delete(key));
  inflight.set(key, p);
  return p;
}

// Durable outbox (EXT-009): captures are stored BEFORE the write. Only a
// confirmed 2xx or a confirmed dedupe response marks a record synced; an
// uncertain result stays 'error'/'needs_review' and is never auto-retried.
async function outboxAdd(record) {
  const s = await chrome.storage.local.get(["afftoolOutbox"]);
  const rows = Array.isArray(s.afftoolOutbox) ? s.afftoolOutbox : [];
  if (rows.some((r) => r.idempotency_key === record.idempotency_key)) return rows;
  rows.push({ ...record, status: "pending", created_at: new Date().toISOString(), attempts: 0 });
  await chrome.storage.local.set({ afftoolOutbox: rows.slice(-100) });
  return rows;
}
async function outboxMark(key, patch) {
  const s = await chrome.storage.local.get(["afftoolOutbox"]);
  const rows = Array.isArray(s.afftoolOutbox) ? s.afftoolOutbox : [];
  const next = rows.map((r) => r.idempotency_key === key ? { ...r, ...patch } : r);
  await chrome.storage.local.set({ afftoolOutbox: next });
  return next;
}
async function outboxReplay() {
  const s = await chrome.storage.local.get(["afftoolOutbox"]);
  const rows = Array.isArray(s.afftoolOutbox) ? s.afftoolOutbox : [];
  const pending = rows.filter((r) => r.status === "pending" || r.status === "needs_review");
  const results = [];
  for (const item of pending) {
    // Explicit user-triggered replay only; no timer, no background retry.
    const res = await callApi("/api/extension/capture", { method: "POST", auth: true,
      body: { ...item.product, idempotency_key: item.idempotency_key } });
    if (res.ok) {
      await outboxMark(item.idempotency_key, { status: "synced", result: res.data });
      results.push({ idempotency_key: item.idempotency_key, ok: true });
    } else if (res.status === 401 || res.status === 403 || res.status === 400) {
      await outboxMark(item.idempotency_key, { status: "needs_review", error: res.data });
      results.push({ idempotency_key: item.idempotency_key, ok: false, status: res.status });
    } else {
      await outboxMark(item.idempotency_key, { status: "error", error: res.data,
        attempts: Number(item.attempts || 0) + 1 });
      results.push({ idempotency_key: item.idempotency_key, ok: false, status: res.status });
    }
  }
  return { ok: true, results };
}

chrome.runtime.onInstalled?.addListener?.(() => {
  resolveApiBase(null).then(r => { if (r.state === 'online') chrome.storage.local.set({ apiBase: r.apiBase }); }).catch(() => {});
});
chrome.runtime.onStartup?.addListener?.(() => { resolveApiBase(null).catch(() => {}); });
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    switch (msg.type) {
    case "API":
      sendResponse(await withDedupe(msg, () => callApi(msg.path, msg.opts || {})));
      break;
    case "STATUS":
      sendResponse(await connectionStatus());
      break;
    case "LINK_STATUS": {
      const { afftoolLinkJobs = {} } = await chrome.storage.local.get(["afftoolLinkJobs"]);
      sendResponse({ ok: true, job: afftoolLinkJobs[String(msg.id || "")] || null });
      break;
    }
    case "LINK_START": {
      const id = String(msg.id || "").slice(0, 120);
      const product = msg.product || {};
      if (!id || !product.name) { sendResponse({ ok: false, error: "invalid_link_job" }); break; }
      const { afftoolLinkJobs = {} } = await chrome.storage.local.get(["afftoolLinkJobs"]);
      const save = async patch => {
        afftoolLinkJobs[id] = { ...(afftoolLinkJobs[id] || {}), ...patch, id, updated_at: Date.now() };
        await chrome.storage.local.set({ afftoolLinkJobs });
      };
      await save({ status: "queued", message: "Đang xử lý link…", url: "" });
      sendResponse({ ok: true, id });
      // Service-worker task: survives popup close. No AI request, no fabricated link.
      (async () => {
        try {
          await save({ status: "running" });
          const list = await callApi("/api/affiliate-links");
          const origin = String(product.product_url || product.canonical_url || "");
          const same = Array.isArray(list.data) ? list.data.find(l =>
            String(l.source_url || l.origin_url || "").replace(/[?#].*$/, "") === origin.replace(/[?#].*$/, "")) : null;
          if (same && same.url) { await save({ status: "completed", url: same.url, message: "Đã dùng link có sẵn." }); return; }
          const create = await callApi("/api/affiliate-links/generate", { method: "POST", body: { product, channel: "popup" } });
          const d = create.data && create.data.data ? create.data.data : create.data;
          const url = d && String(d.shortLink || d.short_link || d.url || d.affiliate_url || "");
          if (create.ok && /^https?:\/\//i.test(url || "")) {
            await save({ status: "completed", url, message: "Đã tạo link qua API chính thức." });
          } else {
            await save({ status: "needs_review", url: "",
              message: "Chưa có link hợp lệ. Hãy lấy link từ công cụ chính thức và dán vào AFFtool." });
          }
        } catch (e) {
          await save({ status: "error", url: "", message: String(e && e.message || "link job failed") });
        }
      })();
      break;
    }
    case "OUTBOX_LIST": {
      const s = await chrome.storage.local.get(["afftoolOutbox"]);
      sendResponse({ ok: true, rows: Array.isArray(s.afftoolOutbox) ? s.afftoolOutbox : [] });
      break;
    }
    case "OUTBOX_REPLAY":
      sendResponse(await outboxReplay());
      break;
    case "CAPTURE": {
      const headers = (msg.opts && msg.opts.headers) || {};
      const idem = String(headers["Idempotency-Key"] || headers["idempotency-key"] || "");
      const product = { ...msg.product, source: "extension", idempotency_key: idem };
      if (!idem) { sendResponse({ ok: false, status: 400, data: { error: "idempotency_key required" } }); break; }
      const run = async () => {
        await outboxAdd({ idempotency_key: idem, product });
        const res = await callApi("/api/extension/capture",
          { method: "POST", body: product, auth: true, headers: { "Idempotency-Key": idem } });
        if (res.ok) await outboxMark(idem, { status: "synced", result: res.data });
        else if (res.status === 401 || res.status === 403 || res.status === 400) {
          await outboxMark(idem, { status: "needs_review", error: res.data });
        } else {
          await outboxMark(idem, { status: "error", error: res.data, attempts: 1 });
        }
        return res;
      };
      sendResponse(await withDedupe(msg, run));
      break;
    }
    case "PAIR": {
      // Exchange the one-time code shown in AFFtool Settings for a token.
      const code = String(msg.pairing_code || "").trim();
      if (!code) { sendResponse({ ok: false, status: 400, data: { error: "pairing_code required" } }); break; }
      const { apiBase } = await settings();
      const base = apiBase || (await resolveApiBase(null)).apiBase;
      if (!base) { sendResponse({ ok: false, status: 0, data: { error: "offline: AFFtool chưa chạy" } }); break; }
      const res = await callApi("/api/extension/pair",
        { method: "POST", auth: false, body: { pairing_code: code } });
      if (res.ok && res.data && res.data.token) {
        await chrome.storage.local.set({ token: res.data.token, apiBase: base });
      }
      sendResponse({ ...res, apiBase: base });
      break;
    }
    case "OPEN_SIDE_PANEL":
      if (msg.tabId) await chrome.sidePanel.open({ tabId: msg.tabId });
      sendResponse({ ok: true });
      break;
    default:
      sendResponse({ ok: false, error: "unknown message" });
    }
  })();
  return true; // async response
});

// ---- Chrome Context Menu (Phase B1): three actions maximum, explicit user click only ----
const MENU = Object.freeze({ LINK: "afftool-link", SAVE: "afftool-save", ANALYZE: "afftool-analyze" });
function installContextMenus() {
  if (!chrome.contextMenus || !chrome.contextMenus.create) return;
  try {
    chrome.contextMenus.removeAll(() => {
      const common = { contexts: ["link"], documentUrlPatterns: [
        "http://shopee.vn/*", "https://shopee.vn/*", "http://*.shopee.vn/*", "https://*.shopee.vn/*"] };
      chrome.contextMenus.create({ ...common, id: MENU.LINK, title: "AFFtool: Tạo & sao chép link Affiliate" });
      chrome.contextMenus.create({ ...common, id: MENU.SAVE, title: "AFFtool: Lưu sản phẩm" });
      chrome.contextMenus.create({ ...common, id: MENU.ANALYZE, title: "AFFtool: Mở phân tích trong Side Panel" });
    });
  } catch { /* context menus are optional where the API is unavailable */ }
}
installContextMenus();
chrome.runtime.onInstalled?.addListener?.(installContextMenus);

async function menuCapture(tab, linkUrl) {
  const helpers = globalThis.__afftoolLinkHelpers || {};
  if (!helpers.extractTabProduct) return { ok: false, message: "Pipeline trích xuất chưa sẵn sàng." };
  const r = await helpers.extractTabProduct(tab);
  if (!r.ok) return r;
  // A right-click on a product LINK binds that exact product, never another
  // product visible on the same page.
  if (detectShopeeProduct(linkUrl)) {
    const m = linkUrl.match(/-i\.(\d+)\.(\d+)/);
    r.url = linkUrl;
    r.product.product_url = linkUrl;
    r.product.canonical_url = linkUrl;
    r.product.product_id = `${m[1]}.${m[2]}`;
    r.product.shop_id = m[1];
    if (helpers.buildSnapshotSignature) {
      const raw = { canonical: linkUrl, sku: r.product.product_id, title: r.title || "" };
      r.product.snapshot_signature = helpers.buildSnapshotSignature(tab, raw);
      r.signatureRaw = raw;
    }
  }
  return r;
}

async function menuLink(tab, linkUrl) {
  const capture = await menuCapture(tab, linkUrl);
  if (!capture || !capture.ok) return { ok: false, message: (capture && capture.message) || "Không đọc được sản phẩm." };
  const productUrl = capture.url || capture.product.product_url || "";
  if (!detectShopeeProduct(productUrl)) return { ok: false, message: "Menu này chỉ hỗ trợ link sản phẩm Shopee Việt Nam." };
  const list = await callApi("/api/affiliate-links");
  if (!list.ok) return { ok: false, message: "Chưa đọc được thư viện link." };
  const identity = `shopee|${capture.product.shop_id}|${capture.product.product_id}`;
  const existing = (Array.isArray(list.data) ? list.data : []).find((l) => l && l.url &&
    (l.source_url === productUrl || l.canonical_identity === identity) && !l.disabled);
  if (existing) {
    let copied = false;
    try { await navigator.clipboard.writeText(existing.url); copied = true; } catch {}
    return { ok: true, status: "reused", url: existing.url,
      message: copied ? "Đã sao chép link có sẵn." : "Đã tìm thấy link có sẵn." };
  }
  const idem = "link-menu-" + capture.product.product_id + "-" +
    String(capture.product.snapshot_signature || "");
  const created = await callApi("/api/affiliate-links/generate", { method: "POST", body: {
    product: capture.product, channel: "context_menu", sub_id: "ctxmenu-" + capture.product.product_id },
    headers: { "Idempotency-Key": idem } });
  const d = created.data || {};
  const url = String(d.shortLink || d.short_link || d.url || d.affiliate_url || "");
  if (created.ok && url) {
    let copied = false;
    try { await navigator.clipboard.writeText(url); copied = true; } catch {}
    return { ok: true, status: "generated", url, message: copied ? "Đã tạo và sao chép link chính thức." : "Đã tạo link chính thức." };
  }
  return { ok: false, status: "needs_official_tool",
    message: "Chưa có quyền API. Mở công cụ lấy link chính thức trong Side Panel." };
}

if (chrome.contextMenus && chrome.contextMenus.onClicked) {
  chrome.contextMenus.onClicked.addListener(async (info, tab) => {
    if (!tab || !tab.id || ![MENU.LINK, MENU.SAVE, MENU.ANALYZE].includes(info.menuItemId)) return;
    const linkUrl = info.linkUrl || "";
    if (info.menuItemId === MENU.ANALYZE) {
      try { await chrome.sidePanel.open({ tabId: tab.id }); } catch {}
      return;
    }
    const notify = (message) => {
      try { chrome.notifications?.create?.("afftool", { type: "basic", iconUrl: "", title: "AFFtool", message }); } catch {}
    };
    if (info.menuItemId === MENU.LINK) { notify((await menuLink(tab, linkUrl)).message); return; }
    const capture = await menuCapture(tab, linkUrl);
    if (!capture || !capture.ok) { notify("Không đọc được sản phẩm."); return; }
    const idem = "menu-" + makeRequestId() + "-" + String(capture.product.product_id || "");
    await outboxAdd({ idempotency_key: idem, product: capture.product });
    const res = await callApi("/api/extension/capture", { method: "POST", auth: true,
      body: { ...capture.product, idempotency_key: idem }, headers: { "Idempotency-Key": idem } });
    await outboxMark(idem, { status: res.ok ? "synced" : "needs_review", result: res.data });
    notify(res.ok ? "Đã lưu sản phẩm." : "Chưa đồng bộ – xem Outbox.");
  });
}

function makeRequestId() {
  return "req-" + Date.now().toString(36) + "-" + Math.floor(Math.random() * 1e9).toString(36);
}
// Exports for Node VM tests (harmless in a service worker).
if (typeof globalThis !== "undefined") {
  globalThis.__afftoolBackground = { normalizeBase, allowHttpUrl, validateBody, timeoutFor,
    resolveApiBase, connectionStatus, callApi, TIMEOUTS, outboxAdd, outboxMark, outboxReplay, MENU, menuLink };
  globalThis.__afftoolLinkHelpers = globalThis.__afftoolLinkHelpers || {};

}
