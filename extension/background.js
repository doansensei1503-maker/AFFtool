// Background service worker: side panel + local API proxy.
// SECURITY: only loopback AFFtool endpoints are reachable. The extension
// can never call arbitrary hosts/paths, and writes require the pairing token.
chrome.sidePanel?.setPanelBehavior?.({ openPanelOnActionClick: false }).catch?.(() => {});

const DEFAULT_API = "http://127.0.0.1:5000";

// --- allowlists (fail closed) ---
const ALLOWED_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]", "::1"]);
const READ_PATTERNS = [
  /^\/api\/health$/,
  /^\/api\/products(\/\d+)?$/,
  /^\/api\/extension\/pairing-status$/,
];
const WRITE_PATTERNS = [
  /^\/api\/extension\/capture$/,
  /^\/api\/extension\/pair$/,
  /^\/api\/ai\/analyze$/,
  /^\/api\/watchlist$/,
  /^\/api\/products\/\d+\/(consumer|content|decision)$/,
];

function apiUrl(apiBase, path) {
  let base, url;
  try { base = new URL(apiBase); url = new URL(path, base); } catch { return null; }
  if (!ALLOWED_HOSTS.has(base.hostname)) return null;
  if (url.origin !== base.origin) return null;
  return url;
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
  if (pathname === "/api/ai/analyze" && typeof (body.question ?? "") !== "string") return "invalid question";
  return null;
}

async function settings() {
  const s = await chrome.storage.local.get(["apiBase", "token"]);
  return { apiBase: s.apiBase || DEFAULT_API, token: s.token || "" };
}

async function callApi(path, { method = "GET", body = null, auth } = {}) {
  const { apiBase, token } = await settings();
  const url = apiUrl(apiBase, path);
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
    return { ok: false, status: 0, data: { error: String(err.name === "AbortError" ? "timeout" : err) } };
  } finally {
    clearTimeout(timer);
  }
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    switch (msg.type) {
      case "API":
        sendResponse(await callApi(msg.path, msg.opts || {}));
        break;
      case "CAPTURE": {
        const payload = { ...msg.product, source: "extension" };
        sendResponse(await callApi("/api/extension/capture",
          { method: "POST", body: payload, auth: true }));
        break;
      }
      case "PAIR": {
        // Exchange the one-time code shown in AFFtool Settings for a token.
        const code = String(msg.pairing_code || "").trim();
        if (!code) { sendResponse({ ok: false, status: 400, data: { error: "pairing_code required" } }); break; }
        const res = await callApi("/api/extension/pair",
          { method: "POST", auth: false, body: { pairing_code: code } });
        if (res.ok && res.data && res.data.token) {
          await chrome.storage.local.set({ token: res.data.token });
        }
        sendResponse(res);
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
