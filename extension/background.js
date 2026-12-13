// Background service worker: side panel + local API proxy.
// SECURITY: only loopback AFFtool endpoints are reachable. The extension can
// never call arbitrary hosts/paths, and writes require the pairing token.
// No AI provider or API key ever lives here - only the short-lived pairing token.
chrome.sidePanel?.setPanelBehavior?.({ openPanelOnActionClick: false }).catch?.(() => {});

// --- API base discovery (loopback only) ---
// 5010 = packaged EXE, 5000 = default dev runtime, 5177 = Playwright E2E, 5200 = alt dev.
const DISCOVERY_PORTS = [5010, 5000, 5177, 5200];
const FALLBACK_API = "http://127.0.0.1:5010";
const ALLOWED_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]", "::1"]);
// Minimum AFFtool backend this extension speaks to (Core chat endpoints).
const MIN_BACKEND_MAJOR = 1;

// --- allowlists (fail closed) ---
const READ_PATTERNS = [
  /^\/api\/health$/,
  /^\/api\/products(\/\d+)?$/,
  /^\/api\/extension\/pairing-status$/,
  /^\/api\/ai\/conversations$/,
  /^\/api\/ai\/conversations\/\d+\/messages$/,
  /^\/api\/ai\/tasks\/[A-Za-z0-9._:-]{1,120}$/,
  /^\/api\/ai\/tasks\/active$/,
  /^\/api\/ai\/saved-results$/,
];
const WRITE_PATTERNS = [
  /^\/api\/extension\/capture$/,
  /^\/api\/extension\/pair$/,
  /^\/api\/watchlist$/,
  /^\/api\/products\/\d+\/(consumer|content|decision)$/,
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

function patternAllowed(pathname, method) {
  const table = (method === "GET" || method === "HEAD") ? READ_PATTERNS : WRITE_PATTERNS;
  return table.some((re) => re.test(pathname));
}

// Minimal schema validation: never forward unknown fields to the desktop app.
function validateBody(pathname, body) {
  if (body == null) return null;
  if (typeof body !== "object" || Array.isArray(body)) return "body must be an object";
  if (pathname === "/api/extension/capture") {
    if (typeof body.name !== "string" || body.name.length > 300) return "invalid product name";
    if (body.price != null && (typeof body.price !== "number" || !Number.isFinite(body.price))) return "invalid price";
    if (body.commission_rate != null && typeof body.commission_rate !== "number" &&
        !(typeof body.commission_rate === "string" && /^\d+(\.\d+)?$/.test(body.commission_rate))) return "invalid commission rate";
    if (body.product_url && !/^https?:\/\//i.test(body.product_url)) return "invalid product URL";
  }
  if (pathname === "/api/extension/pair" && !/^\d{6}$/.test(String(body.pairing_code || ""))) return "invalid pairing code";
  if (pathname === "/api/ai/chat") {
    if (typeof body.message !== "string" || !body.message.trim() || body.message.length > 4000) return "invalid message";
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
      if (s.source_url != null && !/^https?:\/\//i.test(String(s.source_url))) return "invalid page_snapshot URL";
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
  const timer = setTimeout(() => controller.abort(), 1500);
  try {
    const res = await fetch(url.toString(), { signal: controller.signal });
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

async function connectionStatus() {
  const { apiBase, token } = await settings();
  const found = await resolveApiBase(apiBase);
  if (found.state !== "online") return found;
  if (!token) return { ...found, state: "online", token: false };
  const url = apiUrl(found.apiBase, "/api/products");
  try {
    const res = await fetch(url.toString(), { headers: { "X-Extension-Token": token } });
    if (res.status === 401) return { ...found, state: "token_rejected", token: true };
  } catch { /* health already answered; product probe is advisory */ }
  return { ...found, token: true };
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
  if (auth === undefined) auth = method !== "GET" && url.pathname !== "/api/extension/pair";

  const headers = { "Content-Type": "application/json" };
  if (auth) headers["X-Extension-Token"] = token;
  if (extraHeaders && typeof extraHeaders === "object") {
    for (const [k, v] of Object.entries(extraHeaders)) {
      const key = String(k).toLowerCase();
      if (ALLOWED_HEADERS.has(key) && typeof v === "string" && v.length <= 200) headers[k] = v;
    }
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const res = await fetch(url.toString(), {
      method, headers, signal: controller.signal,
      body: body ? JSON.stringify(body) : undefined,
    });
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
  if (msg.type === 'CAPTURE' && msg.product) return `capture:${msg.product.product_url || msg.product.name}:${msg.product.platform || ''}`;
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
chrome.runtime.onInstalled?.addListener?.(() => {
  resolveApiBase(null).then(r => { if (r.state === 'online') chrome.storage.local.set({ apiBase: r.apiBase }); }).catch(() => {});
});
chrome.runtime.onStartup?.addListener?.(() => { resolveApiBase(null).catch(() => {}); });
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    switch (msg.type) {
      case "API":
        sendResponse(await withDedupe(msg, () => callApi(msg.path, msg.opts || {})));
        break;
      case "STATUS":
        sendResponse(await connectionStatus());
        break;
      case "CAPTURE": {
        const payload = { ...msg.product, source: "extension" };
        sendResponse(await withDedupe(msg, () => callApi("/api/extension/capture",
          { method: "POST", body: payload, auth: true })));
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


