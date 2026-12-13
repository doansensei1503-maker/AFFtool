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
const PLATFORM_LABELS = Object.freeze({ tiktok: "TikTok Shop", shopee: "Shopee", lazada: "Lazada", other: "Trang khác" });
const AFFILIATE_HOSTS = Object.freeze({
  shopee: ["shopee.vn", "shopee.com", "shopee.com.my", "shopee.co.th", "shopee.ph", "shopee.sg", "shopee.co.id"],
  tiktok: ["tiktok.com", "tiktokshop.com", "tiktok-shop.com", "tiktok.com.vn"],
  lazada: ["lazada.vn", "lazada.com.my", "lazada.co.th", "lazada.com.ph", "lazada.sg", "lazada.co.id"],
});
function domainMatches(host, domain) {
  const h = String(host || "").toLowerCase().replace(/\.$/, "");
  return h === domain || h.endsWith("." + domain);
}
function detectPlatform(url) {
  try {
    const host = new URL(url).hostname;
    for (const [platform, domains] of Object.entries(AFFILIATE_HOSTS)) {
      if (domains.some((d) => domainMatches(host, d))) return platform;
    }
    return "other";
  } catch { return "other"; }
}
// Page Context Engine (Chrome-first): classify the page BEFORE offering actions.
const PAGE_TYPES = Object.freeze({
  PRODUCT: "marketplace_product",
  AFFILIATE: "affiliate_marketplace",
  LISTING: "product_listing",
  VIDEO: "video",
  CREATOR: "creator_dashboard",
  SOCIAL: "social_publishing",
  RESEARCH: "research",
  UNSUPPORTED: "unsupported",
});
const SOCIAL_HOSTS = ["facebook.com", "instagram.com", "youtube.com", "youtu.be"];
const isHostedOn = (host, domains) => domains.some((d) => domainMatches(host, d));
function classifyPage(url, doc = null) {
  let u;
  try { u = new URL(String(url || "")); } catch { return { type: PAGE_TYPES.UNSUPPORTED, platform: "other" }; }
  const host = u.hostname.toLowerCase();
  const platform = detectPlatform(u.href);
  const path = u.pathname.toLowerCase();
  if (platform !== "other") {
    const affiliate = /(affiliate|aff|marketplace|creator|portal|tracker)/.test(path) ||
      /(?:^|\.)affiliate\./.test(host);
    if (affiliate) return { type: PAGE_TYPES.AFFILIATE, platform };
    if (/(product|goods|item|p\/)/.test(path) || (doc && doc.querySelector &&
        doc.querySelector('script[type="application/ld+json"]'))) {
      return { type: PAGE_TYPES.PRODUCT, platform };
    }
    return { type: PAGE_TYPES.LISTING, platform };
  }
  if (isHostedOn(host, SOCIAL_HOSTS)) {
    if (/(studio|creator|dashboard|analytics|insights)/.test(path)) return { type: PAGE_TYPES.CREATOR, platform: "other" };
    if (/(watch|shorts|reel|video)/.test(path)) return { type: PAGE_TYPES.VIDEO, platform: "other" };
    return { type: PAGE_TYPES.SOCIAL, platform: "other" };
  }
  if (/(research|report|market|insight|article|blog)/.test(path)) return { type: PAGE_TYPES.RESEARCH, platform: "other" };
  return { type: PAGE_TYPES.UNSUPPORTED, platform: "other" };
}
const PAGE_ACTIONS = Object.freeze({
  marketplace_product: ["capture", "opportunity", "content", "ask"],
  affiliate_marketplace: ["link", "commission", "capture", "ask"],
  product_listing: ["compare", "opportunity", "capture"],
  video: ["content", "ask"],
  creator_dashboard: ["content", "publish_package", "ask"],
  social_publishing: ["publish_package", "content", "ask"],
  research: ["research", "ask"],
  unsupported: ["ask"],
});
function pageActions(type) { return PAGE_ACTIONS[type] || PAGE_ACTIONS.unsupported.slice(); }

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
  const text = (s) => { const e = document.querySelector(s); return e ? (e.textContent || "").trim() : ""; };
  const metaContent = (s) => { const e = document.querySelector(s); return e ? (e.content || "").trim() : ""; };
  const currency = metaContent('meta[property="product:price:currency"]') ||
    metaContent('meta[itemprop="priceCurrency"]') ||
    (ld && ld.offers && (Array.isArray(ld.offers) ? ld.offers[0] : ld.offers)?.priceCurrency) || "";
  const publicImage = metaContent('meta[property="og:image"]') || (Array.isArray(ld?.image) ? ld.image[0] : ld?.image) || "";
  const shopeeShop = text('[data-testid="shop-name"], .shop-name') || metaContent('meta[property="shopee:shop_id"]');
  const shopeeRatingCount = text('[data-testid="shop-rating"], .shop-rating') ||
    metaContent('meta[itemprop="reviewCount"]');
  return {
    title: g('meta[property="og:title"]') || document.title,
    price: g('[data-testid="product-price"], .pdp-product-price') ||
           g('[itemprop="price"]') || g('meta[property="product:price:amount"]') ||
           g('meta[property="og:price:amount"]'),
    desc: g('meta[property="og:description"]') || g('meta[name="description"]'),
    priceLd: ld && ld.offers ? String((Array.isArray(ld.offers) ? ld.offers[0] : ld.offers)?.price ?? "") : "",
    sku: ld && ld.sku ? String(ld.sku) : "",
    seller: shopeeShop || g('meta[property="og:site_name"]'),
    rating: (rating && (rating.ratingValue ?? rating.ratingValue)) ||
            g('[itemprop="ratingValue"]') || g('meta[itemprop="ratingValue"]'),
    ratingCount: (rating && rating.reviewCount) || shopeeRatingCount || g('[itemprop="reviewCount"]'),
    canonical: canonical ? canonical.href : "",
    url: location.href,
    currency: String(currency).slice(0, 12),
    image_url: String(publicImage).slice(0, 500),
    seller_id: metaContent('meta[property="shopee:shop_id"]') ||
      (ld && ld.brand && ld.brand.name) || "",
    affiliate_disclosure: text('[data-testid="affiliate-disclosure"], [class*="affiliate-label"]') ||
      metaContent('meta[name="affiliate-disclosure"]'),
    commission_text: text('[data-testid="affiliate-commission"], [class*="commission-rate"]') ||
      metaContent('meta[name="affiliate-commission"]'),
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

function parseCommission(text) {
  const m = String(text || "").match(/(\d+(?:[.,]\d+)?)\s*%/);
  if (!m) return null;
  const n = Number(m[1].replace(",", "."));
  return Number.isFinite(n) && n >= 0 && n <= 100 ? n : null;
}

function canonicalIdentity(product) {
  const p = product || {};
  const parts = [p.platform || "other", p.shop_id || "", p.product_id || ""];
  const variant = String(p.variant_id || "").trim();
  if (variant) parts.push(variant);
  // Name alone is never identity (EXT-008). If no canonical product/shop ID
  // exists, record an explicit incomplete identity, never a guessed match.
  return { key: parts.join("|"), complete: Boolean(p.product_id && (p.shop_id || p.platform !== "shopee")) };
}

function affiliateLinkClass(url, pageUrl = "") {
  try {
    const u = new URL(String(url || ""));
    const h = u.hostname.toLowerCase();
    if (new URL(String(pageUrl || u.href)).hostname.toLowerCase() === h &&
        /(affiliate|aff|ref|refcode|utm_source=aff)/i.test(u.search)) return "campaign_tracking";
    if (/(dupell|go\.shop|s\.shop|bit\.ly|tinyurl|t\.co|linktr\.ee)/i.test(h)) return "short_affiliate_candidate";
    if (/(shopee\.vn|tiktok\.com|lazada\.vn)/i.test(h) && /(aff|affiliate|ref|utm_source)/i.test(u.search)) {
      return "official_affiliate_candidate";
    }
    return "unverified_link";
  } catch { return "invalid"; }
}

function buildSnapshotSignature(tab, raw) {
  const source = [String(tab && tab.url || ""), String(raw && raw.canonical || ""),
    String(raw && raw.sku || ""), String(raw && raw.title || "")].join("|");
  let h = 2166136261;
  for (let i = 0; i < source.length; i++) { h ^= source.charCodeAt(i); h = Math.imul(h, 16777619); }
  return (h >>> 0).toString(36);
}

async function extractTabProduct(tab, options = {}) {
  const snap = await readTabSnapshot(tab);
  const metaTab = { id: tab ? tab.id : null, title: (tab && tab.title) || "", url: (tab && tab.url) || "" };
  if (!snap.ok) return { ok: false, ...snap, tab: metaTab };
  const raw = snap.raw || {};
  const url = String(raw.url || (tab && tab.url) || "");
  const page = classifyPage(url, null);
  const platform = page.platform;
  const adapter = platformAdapters[platform] || platformAdapters.other;
  const isProductPage = page.type === PAGE_TYPES.PRODUCT || page.type === PAGE_TYPES.AFFILIATE;
  const limitations = [];
  if (!isProductPage) limitations.push("Trang này không phải trang sản phẩm marketplace – chỉ trích xuất những gì hiển thị.");

  let productId = "";
  try { productId = adapter.productId(url) || ""; } catch { productId = ""; }
  if (!productId && raw.sku) productId = String(raw.sku);
  let adapterPrice = "";
  try { adapterPrice = adapter.price(null) || ""; } catch { adapterPrice = ""; }
  let adapterSeller = "";
  try { adapterSeller = adapter.seller(null) || ""; } catch { adapterSeller = ""; }
  const priceSource = String(adapterPrice || raw.priceLd || raw.price || "");
  const commissionText = String(raw.commission_text || "");
  const commissionRate = parseCommission(commissionText);
  const commissionSource = isProductPage
    ? "Trang sản phẩm – không có tỷ lệ affiliate công khai"
    : "Trang Affiliate Marketplace – tỷ lệ hiển thị cho tài khoản của bạn";
  const affiliateUrl = String(options.affiliateUrl || raw.affiliate_url || "");
  const product = {
    name: String(raw.title || (tab && tab.title) || "").slice(0, 200),
    price: parsePrice(priceSource),
    price_source: priceSource || null,
    currency: String(raw.currency || "").slice(0, 12),
    commission_rate: commissionRate,
    commission_source: commissionRate != null ? commissionSource : null,
    rating: parseRating(raw.rating),
    rating_count: Number(raw.ratingCount) || null,
    platform,
    page_type: page.type,
    product_url: url,
    canonical_url: String(raw.canonical || url).slice(0, 500),
    product_id: productId,
    shop_id: String(raw.seller_id || (platform === "shopee" && productId.includes(".")
      ? productId.split(".")[0] : "")).slice(0, 80),
    shop_name: String(adapterSeller || raw.seller || "").slice(0, 200),
    image_url: String(raw.image_url || "").slice(0, 500),
    affiliate_url: affiliateUrl,
    affiliate_link_class: affiliateUrl ? affiliateLinkClass(affiliateUrl, url) : null,
    notes: raw.desc ? String(raw.desc).slice(0, 500) : "",
    captured_at: options.capturedAt || new Date().toISOString(),
    snapshot_signature: buildSnapshotSignature(tab, raw),
    provenance: { price: priceSource ? "page_public" : null, seller: adapterSeller ? "adapter" :
      raw.seller ? "page_public" : null, commission: commissionRate != null ?
      (isProductPage ? "product_page_public" : "affiliate_marketplace") : null },
    missing_fields: [],
  };
  for (const k of ["price", "commission_rate", "rating", "rating_count", "product_id", "shop_id", "image_url"]) {
    if (product[k] == null || product[k] === "") product.missing_fields.push(k);
  }
  if (product.price == null) limitations.push("Không đọc được giá công khai – nhập tay trước khi lưu.");
  if (commissionRate == null) limitations.push("Không đọc được hoa hồng có nguồn – không tự tạo tỷ lệ.");
  if (product.affiliate_url && product.affiliate_link_class !== "official_affiliate_candidate") {
    limitations.push("Link không được xác minh là Affiliate link chính thức – hãy dán link từ nền tảng.");
  }
  return {
    ok: true, platform, source: PLATFORM_LABELS[platform] || platform,
    page_type: page.type, actions: pageActions(page.type), url, title: (tab && tab.title) || product.name,
    tabId: tab ? tab.id : null, product, limitations,
    // EXT-011: keep the exact snapshot inputs so later context checks can
    // recompute the SAME signature instead of inventing a different one.
    signatureRaw: { canonical: String(raw.canonical || ""), sku: String(raw.sku || ""), title: String(raw.title || (tab && tab.title) || "") },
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
const COMMON_TIMEOUTS = Object.freeze({ probe: 1500, read: 8000, write: 15000, ai: 300000 });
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

function buildChatPayload({ message, conversationId = null, contexts = [], productId = null, requestId, taskId, pageSnapshot = null, mode = "chat", agentId = null }) {
  const snapshot = pageSnapshot && typeof pageSnapshot === "object" ? pageSnapshot : null;
  return {
    message,
    mode: mode === "deep_research" ? "deep_research" : "chat",
    agent_id: agentId == null ? null : String(agentId).slice(0, 60),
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
      snapshot_signature: String(snapshot.snapshot_signature || "").slice(0, 40),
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
function prefixKey(scope, key) { return `chat.${scope}.${key}`; }

class ChatSession {
  constructor({ send: transport, storage = null, scope = "default", onChange = () => {}, now = Date.now, random = Math.random } = {}) {
    this.send = transport || send;
    this.storage = storage;
    this.scope = String(scope || "default").slice(0, 40);
    this.conversationKey = prefixKey(this.scope, "conversationId");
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
      const s = await this.storage.get([this.conversationKey, prefixKey(this.scope, "taskId"),
                                        prefixKey(this.scope, "requestId"), prefixKey(this.scope, "answer"),
                                        prefixKey(this.scope, "state"), prefixKey(this.scope, "message")]);
      if (!s) return null;
      this.conversationId = s[this.conversationKey] || null;
      this.taskId = s[prefixKey(this.scope, "taskId")] || null;
      this.requestId = s[prefixKey(this.scope, "requestId")] || null;
      this.answer = s[prefixKey(this.scope, "answer")] || "";
      this.message = s[prefixKey(this.scope, "message")] || "";
      const state = s[prefixKey(this.scope, "state")];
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
      const patch = {
        [this.conversationKey]: this.conversationId,
        [prefixKey(this.scope, "taskId")]: this.taskId,
        [prefixKey(this.scope, "requestId")]: this.requestId,
        [prefixKey(this.scope, "answer")]: this.answer,
        [prefixKey(this.scope, "state")]: this.state,
        [prefixKey(this.scope, "message")]: this.message,
      };
      await this.storage.set(patch);
    } catch { /* storage may be unavailable */ }
  }

  async ensureConversation() {
    if (this.conversationId) return this.conversationId;
    if (this.storage) {
      try {
        const s = await this.storage.get([this.conversationKey]);
        if (s && s[this.conversationKey]) { this.conversationId = s[this.conversationKey]; return this.conversationId; }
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
      try { await this.storage.set({ [this.conversationKey]: this.conversationId }); } catch { /* ignore */ }
    }
    return this.conversationId;
  }

  async sendMessage(message, { contexts = [], productId = null, pageSnapshot = null,
    mode = "chat", agentId = null } = {}) {
    // Single-flight: set the lock BEFORE the first await.
    if (this.lock || isBusyState(this.state)) return { ok: false, locked: true };
    this.lock = true;
    this.cancelled = false;
    this.message = message;
    this.error = null;
    this.context = { conversationId: null, taskId: null, requestId: null,
      snapshotSignature: pageSnapshot && pageSnapshot.snapshot_signature || "" };
    const requestId = makeRequestId(this.now(), this.random);
    const taskId = makeTaskId(this.now(), this.random);
    this.requestId = requestId;
    this.taskId = taskId;
    this.context.requestId = requestId;
    this.context.taskId = taskId;
    this.emit("PREPARING", CHAT_STATE_TEXT.PREPARING, { requestId, taskId });
    try {
      const conversationId = await this.ensureConversation();
      if (this.cancelled || this.requestId !== requestId) return { ok: false, cancelled: true };
      this.context.conversationId = conversationId;
      const payload = buildChatPayload({ message, conversationId, contexts, productId, requestId, taskId,
        pageSnapshot, mode, agentId });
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
      // Bind the answer to the exact request/task/conversation/snapshot context.
      this.context = { conversationId: data.conversation_id || conversationId,
        taskId: data.task_id || taskId, requestId: data.request_id || requestId,
        snapshotSignature: pageSnapshot && pageSnapshot.snapshot_signature || "" };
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
    const taskId = this.context && this.context.taskId || this.taskId;
    const requestId = this.context && this.context.requestId || this.requestId;
    this.requestId = null; // invalidate a late callback immediately
    this.cancelled = true;
    this.lock = false;
    if (!taskId) { this.emit("CANCELLED", "Yêu cầu huỷ đã gửi; không có Task ID để xác nhận transport."); return { ok: false, error: "no_task_id", transport_cancelled: false }; }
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
        conversation_id: this.context && this.context.conversationId || this.conversationId,
        task_id: this.context && this.context.taskId || this.taskId,
        request_id: this.context && this.context.requestId || this.requestId,
        data_version: this.context && this.context.snapshotSignature || "",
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
  field("Giá", "c-price", data.price ?? "", { type: "number", placeholder: "chưa đọc được – nhập tay" });
  field("Hoa hồng % (có nguồn)", "c-rate", data.commission_rate ?? "", { type: "number", step: "0.1" });
  field("Affiliate link (do bạn dán)", "c-affiliate", data.affiliate_url || "");
  const details = document.createElement("details");
  details.className = "capture-details";
  const summary = document.createElement("summary");
  summary.textContent = "Chi tiết & nguồn dữ liệu";
  details.appendChild(summary);
  const t = document.createElement("div");
  t.className = "muted";
  t.textContent = (data.missing_fields && data.missing_fields.length
    ? "Thiếu: " + data.missing_fields.join(", ") + " · " : "") +
    (data.page_type ? "Loại trang: " + data.page_type + " · " : "") +
    (data.product_id ? "Product ID: " + data.product_id + " · " : "") +
    (data.shop_id ? "Shop ID: " + data.shop_id + " · " : "") +
    (data.currency ? "Tiền tệ: " + data.currency : "");
  details.appendChild(t);
  box.appendChild(details);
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
    affiliate_url: ($("#c-affiliate") && $("#c-affiliate").value.trim()) || base.affiliate_url || null,
    product_id: ($("#c-pid") && $("#c-pid").value) || base.product_id,
  };
  if (!product.product_url && !product.name) { setText("#capture-out", "Chưa có dữ liệu để lưu."); return null; }
  const identity = canonicalIdentity(product);
  product.shop_id = product.shop_id || (identity.key.split("|")[1] || "");
  const idemKey = "cap-" + makeRequestId(Date.now(), Math.random).replace(/[^A-Za-z0-9-]/g, "") +
    "-" + (identity.key || "no-id").replace(/[^A-Za-z0-9]/g, "").slice(0, 40);
  setText("#capture-out", "Đang lưu…");
  const res = await send({ type: "CAPTURE", product, opts: { headers: { "Idempotency-Key": idemKey } } });
  // Only report success AFTER the backend confirms. Outbox state is explicit:
  // an uncertain transport never becomes a fake success.
  setText("#capture-out", res.ok
    ? (res.data.created === false ? `Đã cập nhật sản phẩm #${res.data.id}` : `Đã lưu sản phẩm #${res.data.id}`)
    : `Chưa đồng bộ (${res.status}): ${(res.data && res.data.error) || "không rõ"} · xem Outbox để xử lý.`);
  return res;
}

async function findProductInAFFtool(product) {
  const res = await send({ type: "API", path: "/api/products" });
  if (!res.ok) return { ok: false, status: res.status, product: null };
  const list = Array.isArray(res.data) ? res.data : [];
  const wanted = canonicalIdentity(product);
  const sameIdentity = (p) => {
    const got = canonicalIdentity(p);
    // Canonical identity only. Name alone is NEVER a match (EXT-008).
    return got.complete && wanted.complete && got.key === wanted.key;
  };
  const match = list.find(sameIdentity) ||
    (product.product_url && list.find((p) => p.product_url === product.product_url)) || null;
  return { ok: true, product: match || null, identity: wanted };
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
  const endpoint = res.apiBase || "";
  if (state === "ready") text = res.ai_ready
    ? `● Sẵn sàng AI · ${endpoint} · v${res.version || "?"}`
    : `● Đã ghép nối · AI chưa xác minh · ${endpoint} · v${res.version || "?"}`;
  else if (state === "online_unpaired") text = `○ Desktop sẵn sàng · chưa ghép nối · ${endpoint} · v${res.version || "?"}`;
  else if (state === "token_rejected") text = "◑ Desktop phản hồi nhưng token bị từ chối (401) – ghép nối lại.";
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
  if (page === "popup") $("#btn-pair")?.addEventListener("click", pairToken);
  $("#btn-open-panel")?.addEventListener("click", async () => {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab && tab.id) await send({ type: "OPEN_SIDE_PANEL", tabId: tab.id });
  });

  // settings (options)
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

  // Core chat (popup): quick mode only. Full AI workspace lives in side panel.
  const chatOut = $("#a-out");
  if ($("#a-q")) $("#a-q").value = "Câu hỏi nhanh về trang hiện tại…";
  const chat = new ChatSession({ storage: null, scope: "popup",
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
    parsePrice, parseRating, detectPlatform, classifyPage, pageActions, PAGE_TYPES,
    platformAdapters, readJsonLd, parseCommission, canonicalIdentity, affiliateLinkClass,
    buildSnapshotSignature,
    compareProducts, buildChatPayload, makeRequestId, makeTaskId, isBusyState,
    ChatSession, PLATFORM_LABELS, CHAT_STATE_TEXT, CHAT_ERROR_TEXT, CHAT_BUSY_STATES,
    // UI helpers shared with sidepanel.js
    extractTabProduct, scrapeActiveTab, listReadableTabs, isReadableTabUrl,
    renderCapture, capture, findProductInAFFtool, listProducts,
    loadSettings, saveSettings, updateConnectionStatus, pairToken, setText,
  };
}




