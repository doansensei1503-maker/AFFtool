// Shared popup / side panel / options logic.
// ALL page data is untrusted: it is only ever written with textContent or DOM
// value setters, never innerHTML. No AI provider or API key ever lives here:
// the extension only talks to the local AFFtool Core through background.js.
const $ = (s, el = document) => el.querySelector(s);
const send = (msg) => new Promise((r) => chrome.runtime.sendMessage(msg, r));

// ---- API base (loopback only, discovered) ----
const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]", "::1"]);
// 5010 = packaged EXE, 5000 = default dev, 5177 = Playwright E2E, 5200 = alt dev.
const API_DISCOVERY_PORTS = [5010, 5000, 5177, 5200];

// Validate a user/discovered API base. Only http(s) loopback origins without a
// path, credentials or query are accepted.
function normalizeApiBase(value) {
  const raw = String(value == null ? "" : value).trim();
  if (!raw) return { ok: false, error: "empty" };
  let u;
  try { u = new URL(raw); } catch { return { ok: false, error: "invalid" }; }
  if (u.protocol !== "http:" && u.protocol !== "https:") return { ok: false, error: "scheme" };
  if (!LOOPBACK_HOSTS.has(u.hostname)) return { ok: false, error: "host" };
  if (u.username || u.password) return { ok: false, error: "credentials" };
  if (u.pathname && u.pathname !== "/") return { ok: false, error: "path" };
  if (u.search || u.hash) return { ok: false, error: "query" };
  return { ok: true, base: u.origin };
}

function discoveryCandidateBases(preferred) {
  const out = [];
  const norm = normalizeApiBase(preferred);
  if (norm.ok) out.push(norm.base);
  for (const port of API_DISCOVERY_PORTS) {
    const base = `http://127.0.0.1:${port}`;
    if (!out.includes(base)) out.push(base);
  }
  return out;
}

// ---- platform detection + adapters ----
const PLATFORM_LABELS = { tiktok: "TikTok Shop", shopee: "Shopee", lazada: "Lazada", other: "Trang khác" };

function detectPlatform(url) {
  try {
    const host = new URL(url).hostname;
    if (host.includes("tiktok")) return "tiktok";
    if (host.includes("shopee")) return "shopee";
    if (host.includes("lazada")) return "lazada";
    return "other";
  } catch { return "other"; }
}

// Parse a Vietnamese-style price: "1.299.000₫", "1,299,000", "129.9", "1.299.000 - 1.499.000".
// Rule: the right-most separator is a decimal separator ONLY if the digits after it
// are not a 3-digit group. Thousands separators are removed.
function parsePrice(text) {
  if (text == null) return null;
  const first = String(text).match(/\d[\d.,]*/);
  if (!first) return null;
  let s = first[0].replace(/[^\d.,]/g, "").replace(/[.,]+$/, "");
  if (!s) return null;
  const lastDot = s.lastIndexOf("."), lastComma = s.lastIndexOf(",");
  const last = Math.max(lastDot, lastComma);
  let decimals = "";
  if (last >= 0) {
    const tail = s.slice(last + 1);
    if (tail.length !== 3 && /^\d{1,2}$/.test(tail)) {
      decimals = "." + tail;
      s = s.slice(0, last);
    }
  }
  s = s.replace(/[.,]/g, "");
  const n = Number((s || "0") + decimals);
  return Number.isFinite(n) && n > 0 ? n : null;
}

function parseRating(value) {
  const n = Number(String(value == null ? "" : value).replace(",", "."));
  return Number.isFinite(n) && n > 0 && n <= 5 ? n : null;
}

function setText(sel, value) {
  const el = typeof sel === "string" ? $(sel) : sel;
  if (el) el.textContent = value == null ? "" : String(value);
}

// ---- platform adapters ----
// Each adapter reads ONLY public DOM/meta the user is already viewing. If a
// selector is missing we return empty (unknown) - never invent a value.
const platformAdapters = {
  tiktok: {
    productId(href, doc) {
      const m = new URL(href).pathname.match(/\/(?:product|p)\/(\d{6,})/) ||
                new URL(href).pathname.match(/(\d{15,})/);
      if (m) return m[1];
      const ld = readJsonLd(doc);
      return ld && ld.sku ? String(ld.sku) : "";
    },
    price(doc) {
      const ld = readJsonLd(doc);
      if (ld && ld.offers) {
        const o = Array.isArray(ld.offers) ? ld.offers[0] : ld.offers;
        if (o && o.price != null) return String(o.price);
      }
      return meta(doc, 'meta[property="product:price:amount"]') || "";
    },
    seller(doc) { return meta(doc, 'meta[property="og:site_name"]') || ""; },
  },
  shopee: {
    productId(href) {
      const m = new URL(href).pathname.match(/-i\.(\d+)\.(\d+)/);
      return m ? `${m[1]}.${m[2]}` : "";
    },
    price(doc) {
      const el = doc.querySelector('[data-testid="product-price"], .pdp-product-price, .price');
      return el ? (el.getAttribute("data-price") || el.textContent || "") : "";
    },
    seller(doc) {
      const el = doc.querySelector('[data-testid="shop-name"], .shop-name');
      return el ? (el.textContent || "").trim() : "";
    },
  },
  lazada: {
    productId(href) {
      const m = new URL(href).pathname.match(/-i(\d+)-s(\d+)/) || new URL(href).pathname.match(/\/products\/[^/]*?-i(\d+)/);
      return m ? m[1] : "";
    },
    price(doc) {
      const ld = readJsonLd(doc);
      if (ld && ld.offers) {
        const o = Array.isArray(ld.offers) ? ld.offers[0] : ld.offers;
        if (o && o.price != null) return String(o.price);
      }
      const el = doc.querySelector('[class*="price"], .pdp-price');
      return el ? (el.textContent || "") : "";
    },
    seller(doc) {
      const el = doc.querySelector('[class*="seller"], .seller-name');
      return el ? (el.textContent || "").trim() : "";
    },
  },
  other: {
    productId() { return ""; },
    price(doc) {
      return meta(doc, '[itemprop="price"]') || meta(doc, 'meta[property="product:price:amount"]') || "";
    },
    seller(doc) { return meta(doc, 'meta[property="og:site_name"]') || ""; },
  },
};

function meta(doc, selector) {
  if (!doc || !doc.querySelector) return "";
  const el = doc.querySelector(selector);
  return el ? (el.getAttribute("content") || el.textContent || "").trim() : "";
}

function readJsonLd(doc) {
  if (!doc || !doc.querySelectorAll) return null;
  const scripts = Array.from(doc.querySelectorAll('script[type="application/ld+json"]'));
  for (const s of scripts) {
    try {
      const data = JSON.parse(s.textContent || "{}");
      const items = Array.isArray(data) ? data : [data];
      for (const item of items) {
        if (item && (item["@type"] === "Product" || item["@type"] === "product")) return item;
      }
    } catch { /* malformed JSON-LD: skip, never throw */ }
  }
  return null;
}

// ---- permitted-tab extraction (user action only) ----
function isReadableTabUrl(url) {
  try { const u = new URL(url); return u.protocol === "http:" || u.protocol === "https:"; }
  catch { return false; }
}

// Runs INSIDE the page. Must be fully self-contained (serialized by Chrome).
function pageSnapshot() {
  const g = (s) => { const e = document.querySelector(s); return e ? (e.content || e.textContent || "").trim() : ""; };
  const ldScripts = Array.from(document.querySelectorAll('script[type="application/ld+json"]'));
  let ld = null;
  for (const s of ldScripts) {
    try {
      const d = JSON.parse(s.textContent || "{}");
      const arr = Array.isArray(d) ? d : [d];
      for (const it of arr) if (it && (it["@type"] === "Product" || it["@type"] === "product")) ld = it;
    } catch { /* skip */ }
  }
  const canonical = document.querySelector('link[rel="canonical"]');
  const rating = (ld && ld.aggregateRating) || null;
  return {
    title: g('meta[property="og:title"]') || document.title,
    price: g('[itemprop="price"]') || g('meta[property="product:price:amount"]') ||
           g('meta[property="og:price:amount"]'),
    desc: g('meta[property="og:description"]') || g('meta[name="description"]'),
    priceLd: ld && ld.offers ? String((Array.isArray(ld.offers) ? ld.offers[0] : ld.offers)?.price ?? "") : "",
    sku: ld && ld.sku ? String(ld.sku) : "",
    seller: g('meta[property="og:site_name"]'),
    rating: (rating && (rating.ratingValue ?? rating.ratingValue)) ||
            g('[itemprop="ratingValue"]') || g('meta[itemprop="ratingValue"]'),
    ratingCount: (rating && rating.reviewCount) || g('[itemprop="reviewCount"]'),
    canonical: canonical ? canonical.href : "",
  };
}

async function readTabSnapshot(tab) {
  if (!tab || tab.id == null) {
    return { ok: false, reason: "no_tab", message: "Không có tab đang hoạt động." };
  }
  if (!isReadableTabUrl(tab.url)) {
    return { ok: false, reason: "unsupported", message: "Chỉ đọc được trang http/https công khai." };
  }
  try {
    const results = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: pageSnapshot });
    const raw = results && results[0] ? results[0].result : null;
    if (!raw) return { ok: false, reason: "empty", message: "Trang không trả về dữ liệu đọc được." };
    return { ok: true, raw };
  } catch (err) {
    return {
      ok: false, reason: "permission",
      message: "Chưa được phép đọc tab này. Bấm biểu tượng AFFtool Companion trên tab để cấp quyền rồi thử lại.",
      detail: String((err && err.message) || err).slice(0, 200),
    };
  }
}

async function extractTabProduct(tab) {
  const snap = await readTabSnapshot(tab);
  const metaTab = { id: tab ? tab.id : null, title: (tab && tab.title) || "", url: (tab && tab.url) || "" };
  if (!snap.ok) return { ok: false, ...snap, tab: metaTab };
  const raw = snap.raw || {};
  const platform = detectPlatform(tab.url);
  const adapter = platformAdapters[platform] || platformAdapters.other;
  let productId = "";
  try { productId = adapter.productId(tab.url) || ""; } catch { productId = ""; }
  if (!productId && raw.sku) productId = String(raw.sku);
  const priceSource = raw.priceLd || raw.price || "";
  const product = {
    name: String(raw.title || tab.title || "").slice(0, 200),
    price: parsePrice(priceSource),
    price_source: priceSource || null,
    commission_rate: null,
    rating: parseRating(raw.rating),
    rating_count: Number(raw.ratingCount) || null,
    platform,
    product_url: tab.url,
    product_id: productId,
    shop_name: raw.seller || "",
    notes: raw.desc ? String(raw.desc).slice(0, 500) : "",
  };
  const limitations = [];
  if (product.price == null) limitations.push("Không đọc được giá công khai – nhập tay trước khi lưu.");
  limitations.push("Hoa hồng không công khai trên trang sản phẩm – nhập từ dữ liệu affiliate của bạn.");
  return {
    ok: true, platform, source: PLATFORM_LABELS[platform] || platform,
    url: tab.url, title: tab.title || product.name, tabId: tab ? tab.id : null, product, limitations,
  };
}

async function scrapeActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const r = await extractTabProduct(tab);
  return r.ok ? r.product : null;
}

// Tab list for the comparison picker. Only called from an explicit user action;
// page CONTENT is never read here.
async function listReadableTabs() {
  const tabs = await chrome.tabs.query({ currentWindow: true });
  return (tabs || [])
    .filter((t) => isReadableTabUrl(t.url) && t.id != null)
    .map((t) => ({ id: t.id, title: t.title || t.url || "", url: t.url, active: !!t.active }));
}

// ---- multi-tab comparison (structured, local arithmetic only) ----
function compareProducts(items) {
  const rows = (items || []).map((it) => {
    const price = Number.isFinite(it.price) ? it.price : null;
    const rate = Number.isFinite(it.commission_rate) ? it.commission_rate : null;
    return {
      name: it.name || "(không tên)",
      source: it.source || PLATFORM_LABELS[it.platform] || it.platform || "—",
      platform: it.platform || "other",
      price,
      commission_rate: rate,
      commission_value: price != null && rate != null ? Math.round(price * rate / 100) : null,
      rating: Number.isFinite(it.rating) ? it.rating : null,
      url: it.product_url || it.url || "",
      product_id: it.product_id || "",
    };
  });
  const priced = rows.filter((r) => r.price != null);
  const prices = priced.map((r) => r.price);
  const min = prices.length ? Math.min(...prices) : null;
  const max = prices.length ? Math.max(...prices) : null;
  const cheapest = min == null ? null : rows.findIndex((r) => r.price === min);
  return {
    rows,
    structured: rows.length,
    summary: {
      count: rows.length,
      priced: prices.length,
      min_price: min,
      max_price: max,
      price_spread: min == null ? null : max - min,
      cheapest_index: cheapest,
      rated: rows.filter((r) => r.rating != null).length,
    },
  };
}

// ---- Core conversational AI (single shared flow) ----
const CHAT_BUSY_STATES = ["VALIDATING", "PREPARING", "QUEUED", "CONNECTING", "GENERATING", "CANCELLING", "RECONCILING"];
const CHAT_STATE_TEXT = {
  VALIDATING: "Đang kiểm tra yêu cầu...", PREPARING: "Đang chuẩn bị dữ liệu...",
  QUEUED: "Đang chờ xử lý...", CONNECTING: "Đang kết nối AI...", GENERATING: "Đang nhận phản hồi...",
  COMPLETED: "Hoàn tất", FAILED: "Thất bại", TIMED_OUT: "Hết thời gian chờ",
  CANCELLED: "Đã hủy", UNKNOWN: "Không xác định kết quả gateway", IDLE: "Sẵn sàng",
};
const CHAT_ERROR_TEXT = {
  INVALID_REQUEST: "Yêu cầu không hợp lệ.", INVALID_API_KEY: "API Key không còn hợp lệ.",
  PERMISSION_DENIED: "Không có quyền truy cập nhà cung cấp.",
  NETWORK_ERROR: "Không thể hoàn thành yêu cầu vì máy chủ AI chưa phản hồi.",
  RATE_LIMIT: "Nhà cung cấp đang giới hạn request. Vui lòng đợi.",
  TOKEN_LIMIT: "Yêu cầu bị từ chối vì đã vượt ngân sách token.",
  BUDGET_EXCEEDED: "Đã vượt ngân sách chi phí hằng ngày.", PROVIDER_ERROR: "Máy chủ AI báo lỗi.",
  INVALID_RESPONSE: "Phản hồi từ nhà cung cấp không đúng định dạng.",
  TIMEOUT: "Không thể hoàn thành yêu cầu vì máy chủ AI chưa phản hồi.",
  CANCELLED: "Đã hủy yêu cầu; gateway có thể đã tiêu thụ token.",
  USAGE_MISMATCH: "Usage bất thường. Đã tạm dừng generation để đối soát.",
  BUSY: "Một tác vụ AI đang xử lý. Vui lòng đợi tác vụ hiện tại kết thúc.",
  UNAUTHORIZED: "Pairing token bị từ chối (401). Ghép nối lại trong tab Kết nối.",
  OFFLINE: "AFFtool chưa chạy hoặc không phản hồi trên cổng đã dò.",
};

function isBusyState(state) { return CHAT_BUSY_STATES.includes(state); }

function makeRequestId(now = Date.now(), rand = Math.random) {
  return `chat-${now}-${rand().toString(36).slice(2, 8)}`;
}
function makeTaskId(now = Date.now(), rand = Math.random) {
  return `task-${now}-${rand().toString(36).slice(2, 6)}`;
}

function buildChatPayload({ message, conversationId = null, contexts = [], productId = null, requestId, taskId, pageSnapshot = null }) {
  const snapshot = pageSnapshot && typeof pageSnapshot === "object" ? pageSnapshot : null;
  return {
    message,
    conversation_id: conversationId || null,
    contexts: Array.isArray(contexts) ? contexts.filter((c) => ["product", "finance"].includes(c)) : [],
    product_id: productId == null ? null : productId,
    request_id: requestId,
    task_id: taskId,
    // Unsaved page snapshot: explicit, user-initiated context. Never generated
    // automatically by capture or tab identification.
    ...(snapshot ? { page_snapshot: {
      name: String(snapshot.name || "").slice(0, 200),
      price: snapshot.price == null ? null : Number(snapshot.price),
      currency: String(snapshot.currency || "").slice(0, 12),
      rating: snapshot.rating == null ? null : Number(snapshot.rating),
      platform: String(snapshot.platform || "").slice(0, 40),
      source_url: String(snapshot.source_url || snapshot.product_url || "").slice(0, 500),
      captured_at: String(snapshot.captured_at || "").slice(0, 40),
      saved_product_id: snapshot.id == null ? null : snapshot.id
    } } : {})
  };
}

function chatErrorMessage(result) {
  const data = (result && result.data) || {};
  const eclass = String(data.error_class || "").toUpperCase();
  if (result && result.status === 401) return { eclass: "UNAUTHORIZED", text: CHAT_ERROR_TEXT.UNAUTHORIZED };
  if (!result || result.status === 0) {
    return { eclass: eclass || "OFFLINE", text: CHAT_ERROR_TEXT[eclass] || CHAT_ERROR_TEXT.OFFLINE };
  }
  return { eclass: eclass || "PROVIDER_ERROR", text: CHAT_ERROR_TEXT[eclass] || data.error || "Không thể hoàn thành yêu cầu." };
}

// A single-flight Core chat session shared by popup and side panel.
// - one outbound generation at a time (lock set synchronously)
// - conversation id created/reused through /api/ai/conversations
// - request/task ids generated by the extension
// - Stop calls the real cancel + transport-cancelled endpoints
// - no automatic resend, ever
class ChatSession {
  constructor({ send: transport, storage = null, onChange = () => {}, now = Date.now, random = Math.random } = {}) {
    this.send = transport || send;
    this.storage = storage;
    this.onChange = onChange;
    this.now = now;
    this.random = random;
    this.state = "IDLE";
    this.message = "";
    this.conversationId = null;
    this.requestId = null;
    this.taskId = null;
    this.answer = "";
    this.error = null;
    this.lock = false;
    this.cancelled = false;
  }

  emit(state, text, extra = {}) {
    this.state = state;
    this.onChange({ state, text: text || CHAT_STATE_TEXT[state] || "", ...extra });
    if (this.storage && state !== "PREPARING") { void this.remember(); }
  }

  async restore() {
    if (!this.storage) return null;
    try {
      const s = await this.storage.get(["chatConversationId", "afftoolChatTaskId",
                                        "afftoolChatRequestId", "afftoolChatAnswer",
                                        "afftoolChatState", "afftoolChatMessage"]);
      if (!s) return null;
      this.conversationId = s.chatConversationId || null;
      this.taskId = s.afftoolChatTaskId || null;
      this.requestId = s.afftoolChatRequestId || null;
      this.answer = s.afftoolChatAnswer || "";
      this.message = s.afftoolChatMessage || "";
      const state = s.afftoolChatState;
      // A task that was in-flight when the panel closed is UNKNOWN, never
      // resent automatically.
      this.emit(isBusyState(state) ? "UNKNOWN" : (state || "IDLE"),
                "Đã khôi phục hội thoại/tác vụ. Không gửi lại request chưa xác định kết quả.");
      return { conversationId: this.conversationId, taskId: this.taskId, state };
    } catch {
      return null;
    }
  }

  async remember() {
    if (!this.storage) return;
    try {
      await this.storage.set({ chatConversationId: this.conversationId,
        afftoolChatTaskId: this.taskId, afftoolChatRequestId: this.requestId,
        afftoolChatAnswer: this.answer, afftoolChatState: this.state,
        afftoolChatMessage: this.message });
    } catch { /* storage may be unavailable */ }
  }

  async ensureConversation() {
    if (this.conversationId) return this.conversationId;
    if (this.storage) {
      try {
        const s = await this.storage.get(["chatConversationId"]);
        if (s && s.chatConversationId) { this.conversationId = s.chatConversationId; return this.conversationId; }
      } catch { /* storage may be unavailable */ }
    }
    const res = await this.send({ type: "API", path: "/api/ai/conversations",
      opts: { method: "POST", body: { title: "Cuộc trò chuyện Companion" } } });
    if (!res || !res.ok || !res.data || res.data.id == null) {
      const e = chatErrorMessage(res);
      throw Object.assign(new Error(e.text), { eclass: e.eclass, result: res });
    }
    this.conversationId = res.data.id;
    if (this.storage) {
      try { await this.storage.set({ chatConversationId: this.conversationId }); } catch { /* ignore */ }
    }
    return this.conversationId;
  }

  async sendMessage(message, { contexts = [], productId = null, pageSnapshot = null } = {}) {
    // Single-flight: set the lock BEFORE the first await.
    if (this.lock || isBusyState(this.state)) return { ok: false, locked: true };
    this.lock = true;
    this.cancelled = false;
    this.message = message;
    this.error = null;
    const requestId = makeRequestId(this.now(), this.random);
    const taskId = makeTaskId(this.now(), this.random);
    this.requestId = requestId;
    this.taskId = taskId;
    this.emit("PREPARING", CHAT_STATE_TEXT.PREPARING, { requestId, taskId });
    try {
      const conversationId = await this.ensureConversation();
      if (this.cancelled || this.requestId !== requestId) return { ok: false, cancelled: true };
      const payload = buildChatPayload({ message, conversationId, contexts, productId, requestId, taskId, pageSnapshot });
      this.emit("GENERATING", CHAT_STATE_TEXT.GENERATING, { requestId, taskId });
      const res = await this.send({ type: "API", path: "/api/ai/chat",
        opts: { method: "POST", headers: { "X-Request-ID": requestId }, body: payload } });
      if (this.requestId !== requestId) return { ok: false, stale: true };
      if (!res || !res.ok) {
        const e = chatErrorMessage(res);
        this.error = { eclass: e.eclass, text: e.text, result: res };
        const state = ["TIMEOUT", "UNKNOWN", "NETWORK_ERROR", "OFFLINE"].includes(e.eclass) ? "UNKNOWN" : "FAILED";
        this.emit(state, e.text);
        return { ok: false, error: this.error };
      }
      const data = res.data || {};
      this.answer = String(data.text || "");
      this.emit("COMPLETED", `Hoàn tất · ${data.model || "AI"} · ${(data.input_tokens || 0) + (data.output_tokens || 0)} tokens`, { data });
      return { ok: true, data };
    } catch (err) {
      if (this.requestId !== requestId) return { ok: false, stale: true };
      this.error = { eclass: err.eclass || "NETWORK_ERROR", text: err.message || String(err) };
      this.emit("FAILED", this.error.text);
      return { ok: false, error: this.error };
    } finally {
      this.lock = false;
    }
  }

  async stop() {
    const taskId = this.taskId;
    this.requestId = null; // invalidate a late callback immediately
    this.cancelled = true;
    this.lock = false;
    if (!taskId) { this.emit("CANCELLED", CHAT_ERROR_TEXT.CANCELLED); return { ok: true, cancelled: true }; }
    this.emit("CANCELLING", "Đang yêu cầu hủy tác vụ...");
    const cancel = await this.send({ type: "API", path: `/api/ai/tasks/${taskId}/cancel`,
      opts: { method: "POST", body: {} } });
    if (!cancel || !cancel.ok) {
      const e = chatErrorMessage(cancel);
      this.error = { eclass: e.eclass, text: e.text };
      this.emit("CANCELLING", `Hủy chưa được xác nhận: ${e.text}`);
      return { ok: false, error: this.error };
    }
    // Tell the backend only after the transport is genuinely aborted.
    const done = await this.send({ type: "API", path: `/api/ai/tasks/${taskId}/transport-cancelled`,
      opts: { method: "POST", body: {} } });
    const confirmed = Boolean(done && done.ok && done.data && (done.data.state === "RECONCILING" ||
      done.data.transport_cancelled === true || done.data.ok === true));
    const risk = confirmed
      ? ((done.data && done.data.risk_note) || "Transport đã hủy; gateway có thể vẫn sinh token. Không tự gửi lại.")
      : "Backend chưa xác nhận hủy transport. Không tự gửi lại; kiểm tra trạng thái tác vụ.";
    this.emit("UNKNOWN", risk);
    this.error = { eclass: "UNKNOWN", text: risk, backend_confirmed: confirmed };
    return { ok: confirmed, cancelled: confirmed, taskId, backend_confirmed: confirmed };
  }

  async saveAnswer({ title, productId = null, source = "extension_chat" } = {}) {
    if (!this.answer) return { ok: false, error: "Chưa có câu trả lời để lưu." };
    const res = await this.send({ type: "API", path: "/api/ai/saved-results",
      opts: { method: "POST", body: {
        content: this.answer, // full, untruncated text
        title: title || (this.answer.slice(0, 80) + (this.answer.length > 80 ? "…" : "")),
        conversation_id: this.conversationId, task_id: this.taskId, request_id: this.requestId,
        product_id: productId, source,
      } } });
    return res;
  }
}

// ---- products ----
function renderCapture(p) {
  const box = $("#capture-box");
  if (!box) return;
  box.textContent = "";
  if (!p) {
    const m = document.createElement("p");
    m.className = "muted";
    m.textContent = "Không đọc được tab này. Mở trang sản phẩm rồi thử lại.";
    box.appendChild(m);
    return;
  }
  const data = p.product || p;
  const field = (label, id, value, attrs = {}) => {
    const l = document.createElement("label");
    l.textContent = label;
    const i = document.createElement("input");
    i.id = id;
    Object.entries(attrs).forEach(([k, v]) => i.setAttribute(k, v));
    i.value = value == null ? "" : String(value);
    l.appendChild(i);
    box.appendChild(l);
  };
  field("Tên sản phẩm", "c-name", data.name);
  field("Giá (₫)", "c-price", data.price ?? "", { type: "number", placeholder: "chưa đọc được – nhập tay" });
  field("Hoa hồng %", "c-rate", data.commission_rate ?? "", { type: "number", step: "0.1" });
  field("Điểm đánh giá", "c-rating", data.rating ?? "", { type: "number", step: "0.1", readonly: "readonly" });
  field("Platform", "c-platform", data.platform || "other", { readonly: "readonly" });
  field("Product ID", "c-pid", data.product_id || "");
  field("URL", "c-url", data.product_url || "", { readonly: "readonly" });
  if (data.price_source) {
    const hint = document.createElement("div");
    hint.className = "muted";
    hint.textContent = "Giá đọc được từ trang: " + data.price_source + " – kiểm tra trước khi lưu.";
    box.appendChild(hint);
  }
  box._raw = p;
  box._product = data;
}

async function capture() {
  const box = $("#capture-box");
  if (!box) return null;
  const source = box._raw || {};
  const base = box._product || source.product || source;
  const priceVal = $("#c-price") ? $("#c-price").value : "";
  const product = {
    ...base,
    name: ($("#c-name") && $("#c-name").value) || base.name,
    price: priceVal === "" ? null : Number(priceVal),
    commission_rate: ($("#c-rate") && $("#c-rate").value) || null,
    product_id: ($("#c-pid") && $("#c-pid").value) || base.product_id,
  };
  if (!product.product_url && !product.name) { setText("#capture-out", "Chưa có dữ liệu để lưu."); return null; }
  setText("#capture-out", "Đang lưu…");
  const res = await send({ type: "CAPTURE", product });
  // Only report success AFTER the backend confirms.
  setText("#capture-out", res.ok
    ? (res.data.created === false ? `Đã cập nhật sản phẩm #${res.data.id}` : `Đã lưu sản phẩm #${res.data.id}`)
    : `Lỗi (${res.status}): ${(res.data && res.data.error) || "không rõ"}`);
  return res;
}

async function findProductInAFFtool(product) {
  const res = await send({ type: "API", path: "/api/products" });
  if (!res.ok) return { ok: false, status: res.status, product: null };
  const list = Array.isArray(res.data) ? res.data : [];
  const match = list.find((p) =>
    (product.product_id && p.product_id === product.product_id) ||
    (product.product_url && p.product_url === product.product_url) ||
    (product.name && p.name && String(p.name).toLowerCase() === String(product.name).toLowerCase()));
  return { ok: true, product: match || null };
}

function renderProductList(list, el) {
  if (!el) return;
  el.textContent = "";
  if (!list.length) {
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = "Chưa có sản phẩm.";
    el.appendChild(p);
    return;
  }
  list.slice(0, 50).forEach((prod) => {
    const row = document.createElement("div");
    row.className = "item";
    const left = document.createElement("div");
    const name = document.createElement("b");
    name.textContent = prod.name;
    const sub = document.createElement("div");
    sub.className = "muted";
    sub.textContent = `${prod.platform || ""} · ${prod.opportunity_score ?? "–"} điểm · ${prod.classification || ""}`;
    left.append(name, sub);
    const btn = document.createElement("button");
    btn.className = "watch";
    btn.textContent = "⭑";
    btn.dataset.id = prod.id;
    btn.addEventListener("click", async () => {
      const r = await send({ type: "API", path: "/api/watchlist",
        opts: { method: "POST", body: { product_id: Number(btn.dataset.id) } } });
      btn.textContent = r.ok ? "✓" : "✕";
    });
    row.append(left, btn);
    el.appendChild(row);
  });
}

async function listProducts() {
  const el = $("#product-list");
  if (!el) return;
  const res = await send({ type: "API", path: "/api/products" });
  if (!res.ok) {
    el.textContent = "";
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = `Không kết nối được ứng dụng local (${res.status}). Kiểm tra app đang chạy.`;
    el.appendChild(p);
    return;
  }
  renderProductList(Array.isArray(res.data) ? res.data : [], el);
}

// ---- settings / connection ----
async function saveSettings() {
  const raw = ($("#s-api") && $("#s-api").value.trim()) || "";
  const norm = normalizeApiBase(raw);
  if (raw && !norm.ok) {
    setText("#s-out", "Địa chỉ API không hợp lệ: chỉ chấp nhận http(s) loopback (127.0.0.1 / localhost).");
    return;
  }
  const patch = { token: ($("#s-token") && $("#s-token").value.trim()) || "" };
  if (norm.ok) patch.apiBase = norm.base;
  await chrome.storage.local.set(patch);
  setText("#s-out", norm.ok ? `Đã lưu ${norm.base}.` : "Đã lưu. API base sẽ được tự dò khi kết nối.");
  await updateConnectionStatus();
}

async function loadSettings() {
  const s = await chrome.storage.local.get(["apiBase", "token"]);
  if ($("#s-api")) $("#s-api").value = s.apiBase || "";
  if ($("#s-token")) $("#s-token").value = s.token || "";
  await updateConnectionStatus();
}

async function updateConnectionStatus() {
  const res = await send({ type: "STATUS" });
  const state = res && res.state;
  let text;
  if (state === "online") text = `● Đã kết nối · v${res.version || "?"} · ${res.apiBase || ""}`;
  else if (state === "token_rejected") text = "◑ Đã kết nối nhưng token bị từ chối (401) – ghép nối lại.";
  else if (state === "version_mismatch") text = `◑ Backend không tương thích (${res.version || "?"}) – cập nhật AFFtool.`;
  else if (state === "wrong_port") text = "○ Có dịch vụ lạ trên cổng đã dò – không phải AFFtool.";
  else text = "○ Chưa kết nối – mở app AFFtool (tự dò 5010 · 5000 · 5177 · 5200).";
  setText("#s-status", text);
}

async function pairToken() {
  const code = (($("#s-pair-code") && $("#s-pair-code").value) || "").trim();
  if (!code) { setText("#s-out", "Nhập mã ghép nối 6 số từ AFFtool Settings trước (hạn 5 phút)."); return; }
  setText("#s-out", "Đang ghép nối…");
  const res = await send({ type: "PAIR", pairing_code: code });
  if (res.ok && res.data && res.data.token) {
    const apiBase = res.apiBase || ($("#s-api") && $("#s-api").value.trim()) || "";
    if ($("#s-token")) $("#s-token").value = res.data.token;
    if ($("#s-api") && apiBase) $("#s-api").value = apiBase;
    await chrome.storage.local.set({ apiBase, token: res.data.token });
    setText("#s-out", "Đã ghép nối với AFFtool.");
  } else {
    setText("#s-out", `Ghép nối thất bại (${res.status}): ${(res.data && res.data.error) || "kiểm tra mã/hạn 5 phút"}`);
  }
  await updateConnectionStatus();
}

// ---- popup / options UI (sidepanel.js owns the side panel page) ----
function appendChatLine(el, role, text, cls) {
  if (!el) return;
  const row = document.createElement("div");
  row.className = `chat-line ${cls || role}`;
  const who = document.createElement("b");
  who.textContent = role === "user" ? "Bạn" : role === "error" ? "Lỗi" : "AI";
  const body = document.createElement("div");
  body.textContent = text; // untrusted model/page text is never HTML
  row.append(who, body);
  el.appendChild(row);
  el.scrollTop = el.scrollHeight;
}

async function initCommonPage() {
  const page = (document.body && document.body.dataset && document.body.dataset.page) || "";
  if (page === "sidepanel") return; // sidepanel.js binds its own UI

  // settings (popup + options)
  $("#btn-save-settings")?.addEventListener("click", saveSettings);
  $("#btn-pair")?.addEventListener("click", pairToken);

  // capture (popup)
  $("#btn-capture")?.addEventListener("click", async () => {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const r = await extractTabProduct(tab);
    if (!r.ok) { setText("#capture-out", r.message); return; }
    renderCapture(r);
    setText("#capture-out", r.limitations.join(" "));
  });
  $("#btn-save")?.addEventListener("click", capture);

  // Core chat (popup)
  const chatOut = $("#a-out");
  const chat = new ChatSession({ storage: chrome.storage.local,
    onChange: ({ state, text }) => {
      setText("#chat-state", `[${state}] ${text}`);
      if (state === "COMPLETED") appendChatLine(chatOut, "assistant", chat.answer);
      if (state === "FAILED" || state === "UNKNOWN") appendChatLine(chatOut, "error", text);
    } });
  window.__afftoolChat = chat;
  $("#btn-analyze")?.addEventListener("click", async () => {
    const message = ($("#a-q") && $("#a-q").value.trim()) || "";
    if (!message) return;
    const captured = $("#capture-box") && $("#capture-box")._product;
    appendChatLine(chatOut, "user", message);
    await chat.sendMessage(message, { contexts: captured && captured.id ? ["product"] : [],
      productId: captured && captured.id ? captured.id : null,
      pageSnapshot: captured && !captured.id ? captured : null });
  });
  $("#btn-analyze-stop")?.addEventListener("click", () => chat.stop());
  $("#a-save")?.addEventListener("click", async () => {
    const r = await chat.saveAnswer({ source: "extension_popup" });
    setText("#a-save-out", r && r.ok ? `Đã lưu kết quả ${r.data.result.result_id}` : `Lỗi lưu: ${(r && r.data && r.data.error) || "không rõ"}`);
  });

  await loadSettings();
  listProducts();
}

if (typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", () => { initCommonPage(); });
}

// Exports for Node VM tests (harmless in the browser).
if (typeof globalThis !== "undefined") {
  globalThis.__afftoolCommon = {
    normalizeApiBase, discoveryCandidateBases, LOOPBACK_HOSTS, API_DISCOVERY_PORTS,
    parsePrice, parseRating, detectPlatform, platformAdapters, readJsonLd,
    compareProducts, buildChatPayload, makeRequestId, makeTaskId, isBusyState,
    ChatSession, PLATFORM_LABELS, CHAT_STATE_TEXT, CHAT_ERROR_TEXT, CHAT_BUSY_STATES,
    // UI helpers shared with sidepanel.js
    extractTabProduct, scrapeActiveTab, listReadableTabs, isReadableTabUrl,
    renderCapture, capture, findProductInAFFtool, listProducts,
    loadSettings, saveSettings, updateConnectionStatus, pairToken, setText,
  };
}
