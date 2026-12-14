// Node test for extension/background.js proxy allowlist + base discovery.
// Run: node tests/extension_background.test.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");

let listener = null;
let storage = { apiBase: "http://127.0.0.1:5000", token: "tok", afftoolOutbox: [] };
let fetchCalls = [];
// Ports that answer like a real AFFtool backend (identity checked via /api/health).
let healthyPorts = new Set(["5000"]);
const sandbox = {
  console, setTimeout, clearTimeout, AbortController, URL, JSON, Promise, Set, Number, String,
  Object, Array, Math,
  chrome: {
    sidePanel: { setPanelBehavior: async () => {}, open: async () => {} },
    storage: { local: { get: async (k) => { const o = {}; for (const key of [].concat(k)) o[key] = storage[key]; return o; },
                        set: async (o) => { storage = { ...storage, ...o }; } } },
    runtime: { onMessage: { addListener: (fn) => { listener = fn; } } },
  },
  fetch: async (url, opts) => {
    fetchCalls.push({ url: String(url), opts });
    const u = new URL(String(url));
    if (u.pathname === "/api/health") {
      if (!healthyPorts.has(u.port)) throw new Error("ECONNREFUSED");
      return { ok: true, status: 200, headers: { get: () => "application/json" },
               json: async () => ({ status: "ok", app: "afftool", version: "1.0.0-rc1" }) };
    }
    if (u.pathname === "/api/products" && opts && opts.headers && opts.headers["X-Extension-Token"] === "bad") {
      return { ok: false, status: 401, headers: { get: () => "application/json" }, json: async () => ({ error: "unauthorized" }) };
    }
    return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true }) };
  },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "extension", "background.js"), "utf8"), sandbox);

let failures = 0;
function check(cond, label) { if (!cond) failures++; console.log(`${cond ? "ok  " : "FAIL"} ${label}`); }
async function send(msg) { return new Promise((res) => { listener(msg, {}, res); }); }

(async () => {
  check(typeof listener === "function", "listener registered");
  fetchCalls = []; let r = await send({ type: "API", path: "/api/health" });
  check(r.ok && fetchCalls.length === 1, "GET /api/health allowed");

  // --- existing restrictions stay ---
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/settings", opts: { method: "POST", body: {} } });
  check(r.status === 403 && fetchCalls.length === 0, "POST /api/ai/settings blocked (not allowlisted), no fetch");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/analyze", opts: { method: "POST", body: {} } });
  check(r.status === 403 && fetchCalls.length === 0, "POST /api/ai/analyze blocked (Core chat only)");
  fetchCalls = []; r = await send({ type: "API", path: "/api/products/1/costs", opts: { method: "POST", body: {} } });
  check(r.status === 403 && fetchCalls.length === 0, "POST arbitrary product subroute blocked");
  fetchCalls = []; r = await send({ type: "CAPTURE", product: { name: "x", product_url: "https://example.com/p/1" },
    opts: { headers: { "Idempotency-Key": "idem-test-0001" } } });
  check(r.ok && fetchCalls[0].opts.headers["X-Extension-Token"] === "tok", "POST capture allowed with token header");
  storage.apiBase = "https://evil.example.com"; fetchCalls = [];
  r = await send({ type: "API", path: "/api/health" });
  check(!r.ok && fetchCalls.length === 0, "non-loopback apiBase blocked");
  storage.apiBase = "http://127.0.0.1:5000";
  fetchCalls = []; r = await send({ type: "API", path: "https://evil.example.com/api/health" });
  check(fetchCalls.length === 0, "absolute evil URL path blocked by URL resolution");

  // --- AI Core endpoints ---
  const chatBody = { message: "hi", conversation_id: 1, contexts: ["product"], product_id: 2,
                     request_id: "req-1", task_id: "task-1" };
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/chat", opts: { method: "POST", body: chatBody,
    headers: { "X-Request-ID": "req-1", Cookie: "secret=1", Authorization: "Bearer key" } } });
  check(r.ok && fetchCalls.length === 1, "POST /api/ai/chat allowed");
  check(fetchCalls[0].opts.headers["X-Request-ID"] === "req-1", "X-Request-ID forwarded");
  check(!("Cookie" in fetchCalls[0].opts.headers) && !("Authorization" in fetchCalls[0].opts.headers),
    "cookie/authorization headers never forwarded");
  check(fetchCalls[0].opts.headers["X-Extension-Token"] === "tok", "chat write carries pairing token");

  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/chat", opts: { method: "POST", body: { message: "" } } });
  check(r.status === 400 && fetchCalls.length === 0, "empty chat message rejected before fetch");

  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/conversations" });
  check(r.ok, "GET /api/ai/conversations allowed");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/conversations", opts: { method: "POST", body: { title: "x" } } });
  check(r.ok, "POST /api/ai/conversations allowed");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/conversations/1/messages" });
  check(r.ok, "GET /api/ai/conversations/<id>/messages allowed");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/tasks/active" });
  check(r.ok, "GET /api/ai/tasks/active allowed");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/tasks/task-1" });
  check(r.ok, "GET /api/ai/tasks/<id> allowed");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/tasks/task-1/cancel", opts: { method: "POST", body: {} } });
  check(r.ok, "POST /api/ai/tasks/<id>/cancel allowed");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/tasks/task-1/transport-cancelled", opts: { method: "POST", body: {} } });
  check(r.ok, "POST /api/ai/tasks/<id>/transport-cancelled allowed");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/tasks/task-1/reconcile", opts: { method: "POST", body: {} } });
  check(r.status === 403 && fetchCalls.length === 0, "unlisted task subroute blocked");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/saved-results", opts: { method: "POST", body: { content: "full text" } } });
  check(r.ok, "POST /api/ai/saved-results allowed");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/saved-results", opts: { method: "POST", body: { content: " " } } });
  check(r.status === 400 && fetchCalls.length === 0, "empty saved result rejected");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/saved-results/result-1/to-draft", opts: { method: "POST", body: {} } });
  check(r.ok, "POST /api/ai/saved-results/<id>/to-draft allowed");
  fetchCalls = []; r = await send({ type: "API", path: "/api/ai/saved-results/result-1", opts: { method: "POST", body: {} } });
  check(r.status === 403 && fetchCalls.length === 0, "arbitrary saved-result write path blocked");

  // --- dynamic API base discovery ---
  storage.apiBase = ""; healthyPorts = new Set(["5010"]); fetchCalls = [];
  r = await send({ type: "STATUS" });
  check((r.state === "online" || r.state === "online_unpaired" || r.state === "ready" || r.state === "token_rejected") && r.apiBase === "http://127.0.0.1:5010", "discovers EXE port 5010 when no stored base");
  storage.apiBase = ""; healthyPorts = new Set(["5200"]); fetchCalls = [];
  r = await send({ type: "STATUS" });
  check((r.state === "online" || r.state === "online_unpaired" || r.state === "ready" || r.state === "token_rejected") && r.apiBase === "http://127.0.0.1:5200", "discovers dev port 5200");
  storage.apiBase = ""; healthyPorts = new Set(); fetchCalls = [];
  r = await send({ type: "STATUS" });
  check(r.state === "offline", "offline when nothing answers");
  fetchCalls = []; r = await send({ type: "API", path: "/api/health" });
  check(!r.ok && r.status === 0 && !fetchCalls.some((c) => !String(c.url).startsWith("http://127.0.0.1")),
    "no fetch outside loopback when offline");
  storage.apiBase = "http://127.0.0.1:5000"; healthyPorts = new Set(["5000"]); storage.token = "bad";
  r = await send({ type: "STATUS" });
  check(r.state === "token_rejected", "401 token rejection detected");
  storage.token = "tok";

  // --- Browser Copilot: timeouts, outbox and strict identity ---
  const B = sandbox.__afftoolBackground;
  check(B && B.TIMEOUTS.ai > B.TIMEOUTS.read && B.TIMEOUTS.probe < B.TIMEOUTS.read,
    "AI timeout is distinct from read/probe timeout (EXT-004)");
  check(B.timeoutFor("/api/ai/chat", "POST") === B.TIMEOUTS.ai, "chat uses long AI timeout");
  check(B.timeoutFor("/api/health", "GET") === B.TIMEOUTS.read, "health uses read timeout");
  check(B.allowHttpUrl("https://shopee.vn/product?aff=1"), "product URL with tracking params allowed");
  check(!B.allowHttpUrl("javascript:alert(1)"), "javascript URL rejected");
  check(B.validateBody("/api/extension/capture", { name: "x" }).includes("idempotency"), "capture requires idempotency key");
  check(B.validateBody("/api/affiliate-links/generate", { product: { platform: "shopee", product_url: "https://shopee.vn/x-i.1.2" } }) === null,
    "valid Shopee product accepted by link engine");
  check(B.validateBody("/api/affiliate-links/generate", { product: { platform: "shopee", product_url: "https://evil.test/x-i.1.2" } }) !== null,
    "foreign fake Shopee URL rejected by link engine");
  check(B.validateBody("/api/affiliate-links/generate", { product: { platform: "tiktok", product_url: "https://shopee.vn/x-i.1.2" } }) !== null,
    "unsupported platform rejected by link engine");
  fetchCalls = []; r = await send({ type: "OUTBOX_LIST" });
  check(r.ok && Array.isArray(r.rows), "outbox list available");
  const outboxItem = { idempotency_key: "outbox-test-0001", product: { name: "x" } };
  await B.outboxAdd(outboxItem);
  r = await send({ type: "OUTBOX_LIST" });
  check(r.rows.some((x) => x.idempotency_key === outboxItem.idempotency_key && x.status === "pending"),
    "capture stored in durable outbox before confirmation");
  await B.outboxMark(outboxItem.idempotency_key, { status: "needs_review" });
  r = await send({ type: "OUTBOX_LIST" });
  check(r.rows.some((x) => x.status === "needs_review"), "uncertain outbox item needs review, not fake success");

  // Popup-close-safe affiliate link job: status persists in service-worker storage.
  const linkId = "link-vm-test-0001";
  r = await send({ type: "LINK_START", id: linkId, product: {
    name: "Nồi chiên 5L", platform: "shopee", product_url: "https://shopee.vn/p-i.1.2" } });
  check(r.ok && r.id === linkId, "affiliate link job starts in background");
  let job = null;
  for (let i = 0; i < 20; i++) {
    const s = await send({ type: "LINK_STATUS", id: linkId });
    job = s.job;
    if (job && ["completed", "needs_review", "error"].includes(job.status)) break;
    await new Promise(res => setTimeout(res, 10));
  }
  check(job && ["completed", "needs_review"].includes(job.status), "link job reaches persisted terminal status");
  check(!job || !job.url || /^https?:\/\//i.test(job.url), "no fabricated affiliate URL");

  if (failures) { console.error(`${failures} failure(s)`); process.exit(1); }
  console.log("all extension background tests passed");
})();
