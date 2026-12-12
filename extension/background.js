// Background service worker: side panel + local API proxy.
chrome.sidePanel?.setPanelBehavior?.({ openPanelOnActionClick: false }).catch?.(() => {});

const DEFAULT_API = "http://127.0.0.1:5000";

async function settings() {
  const s = await chrome.storage.local.get(["apiBase", "token"]);
  return { apiBase: s.apiBase || DEFAULT_API, token: s.token || "" };
}

async function callApi(path, { method = "GET", body = null, auth } = {}) {
  const { apiBase, token } = await settings();
  // Writes always carry the pairing token (single place, never per-feature).
  if (auth === undefined) auth = method !== "GET";

  const headers = { "Content-Type": "application/json" };
  if (auth) headers["X-Extension-Token"] = token;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const res = await fetch(apiBase + path, {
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
