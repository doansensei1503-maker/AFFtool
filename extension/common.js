// Shared popup/side-panel logic. ALL page data is untrusted: it is only
// ever written with textContent / DOM value setters, never innerHTML.
const $ = (s, el = document) => el.querySelector(s);
const send = (msg) => new Promise((r) => chrome.runtime.sendMessage(msg, r));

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
  // A page may show a range ("1.299.000 - 1.499.000"): take the FIRST number only.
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

function setText(sel, value) { const el = $(sel); if (el) el.textContent = value == null ? "" : String(value); }

// ---- platform adapters (Directive 017 Phase 3) ----
// Each adapter reads ONLY public DOM/meta the user is already viewing. If a
// selector is missing we return null (unknown) - never invent a value.
const platformAdapters = {
  tiktok: {
    // TikTok Shop product pages expose JSON-LD Product schema / og meta.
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
    seller(doc) {
      return meta(doc, 'meta[property="og:site_name"]') || "";
    },
  },
  shopee: {
    productId(href) {
      // shopee.vn/<slug>-i.<shopid>.<itemid>
      const m = new URL(href).pathname.match(/-i\.(\d+)\.(\d+)/);
      return m ? `${m[1]}.${m[2]}` : "";
    },
    price(doc) {
      // Shopee renders prices with a "₫" suffix inside data attributes.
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
      // lazada.vn/products/<slug>-i<itemid>-s<sellerid>.html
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
  const el = doc.querySelector(selector);
  return el ? (el.getAttribute("content") || el.textContent || "").trim() : "";
}

function readJsonLd(doc) {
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

// Read only PUBLIC page data the user is looking at. No cookies, no tokens.
async function scrapeActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.url) return null;
  if (tab.url.startsWith("chrome-extension://") || tab.url.startsWith("chrome:")) return null;

  const platform = detectPlatform(tab.url);
  const adapter = platformAdapters[platform] || platformAdapters.other;
  let title = tab.title || "", price = "", ogTitle = "", ogDesc = "", productId = "", seller = "";
  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => {
        const g = (s) => { const e = document.querySelector(s); return e ? (e.content || e.textContent || "").trim() : ""; };
        const ldScripts = Array.from(document.querySelectorAll('script[type="application/ld+json"]'));
        let ld = null;
        for (const s of ldScripts) {
          try { const d = JSON.parse(s.textContent || "{}"); const arr = Array.isArray(d) ? d : [d];
            for (const it of arr) if (it && (it["@type"] === "Product" || it["@type"] === "product")) ld = it;
          } catch { /* skip */ }
        }
        return {
          title: g('meta[property="og:title"]') || document.title,
          price: g('[itemprop="price"]') || g('meta[property="product:price:amount"]') ||
                 g('meta[property="og:price:amount"]'),
          desc: g('meta[property="og:description"]') || g('meta[name="description"]'),
          priceLd: ld && ld.offers ? String((Array.isArray(ld.offers) ? ld.offers[0] : ld.offers)?.price ?? "") : "",
          sku: ld && ld.sku ? String(ld.sku) : "",
          seller: g('meta[property="og:site_name"]'),
        };
      },
    });
    const r = results?.[0]?.result || {};
    title = r.title || title; ogTitle = r.title || ""; ogDesc = r.desc || "";
    price = r.priceLd || r.price || "";
    seller = r.seller || "";
    if (platform === "other" || !r.sku) {
      // adapter-specific id extraction from URL (no page access needed)
      try { productId = adapter.productId(tab.url) || r.sku || ""; } catch { productId = r.sku || ""; }
    } else {
      productId = adapter.productId(tab.url) || r.sku;
    }
  } catch { /* page may block injection; user enters manually */ }

  return {
    name: (ogTitle || title || "").slice(0, 200),
    price: parsePrice(price),           // null = not readable -> user types it
    price_source: price || null,
    platform,
    product_url: tab.url,
    product_id: productId || "",
    shop_name: seller || "",
    notes: ogDesc ? ogDesc.slice(0, 500) : "",
  };
}

// Build the preview form with DOM APIs. Nothing from the page becomes HTML.
function renderCapture(p) {
  const box = $("#capture-box");
  box.textContent = "";
  if (!p) {
    const m = document.createElement("p");
    m.className = "muted";
    m.textContent = "Không đọc được tab này. Mở trang sản phẩm rồi thử lại.";
    box.appendChild(m);
    return;
  }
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
  field("Tên sản phẩm", "c-name", p.name);
  field("Giá (₫)", "c-price", p.price ?? "", { type: "number", placeholder: "chưa đọc được – nhập tay" });
  field("Hoa hồng %", "c-rate", "", { type: "number", step: "0.1" });
  field("Platform", "c-platform", p.platform, { readonly: "readonly" });
  field("Product ID", "c-pid", p.product_id || "");
  field("URL", "c-url", p.product_url || "", { readonly: "readonly" });
  if (p.price_source) {
    const hint = document.createElement("div");
    hint.className = "muted";
    hint.textContent = "Giá đọc được từ trang: " + p.price_source + " – kiểm tra trước khi lưu.";
    box.appendChild(hint);
  }
  box._raw = p;
}

async function capture() {
  const box = $("#capture-box");
  const raw = box._raw || {};
  if (!raw.product_url && !$("#c-name")?.value) return setText("#capture-out", "Chưa có dữ liệu để lưu.");
  const priceVal = $("#c-price")?.value;
  const product = {
    ...raw,
    name: $("#c-name")?.value || raw.name,
    price: priceVal === "" ? null : Number(priceVal),
    commission_rate: $("#c-rate")?.value || null,
    product_id: $("#c-pid")?.value || raw.product_id,
  };
  setText("#capture-out", "Đang lưu…");
  const res = await send({ type: "CAPTURE", product });
  // Only report success AFTER the backend confirms.
  setText("#capture-out", res.ok
    ? (res.data.created === false ? `Đã cập nhật sản phẩm #${res.data.id}` : `Đã lưu sản phẩm #${res.data.id}`)
    : `Lỗi (${res.status}): ${res.data?.error || "không rõ"}`);
}

async function quickAnalyze() {
  const id = $("#a-id")?.value;
  const q = $("#a-q")?.value || "Phân tích cơ hội sản phẩm này.";
  setText("#a-out", "Đang gọi AI…");
  const res = await send({ type: "API", path: "/api/ai/analyze",
    opts: { method: "POST", body: { product_id: id || null, question: q } } });
  setText("#a-out", res.data?.text || res.data?.error || `Lỗi ${res.status}`);
}

function renderProductList(list, el) {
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
    name.textContent = prod.name;           // untrusted product name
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

async function saveSettings() {
  await chrome.storage.local.set({ apiBase: $("#s-api").value.trim(), token: $("#s-token").value.trim() });
  setText("#s-out", "Đã lưu.");
  updateConnectionStatus();
}

async function loadSettings() {
  const s = await chrome.storage.local.get(["apiBase", "token"]);
  if ($("#s-api")) $("#s-api").value = s.apiBase || "http://127.0.0.1:5000";
  if ($("#s-token")) $("#s-token").value = s.token || "";
  updateConnectionStatus();
}

async function updateConnectionStatus() {
  const res = await send({ type: "API", path: "/api/health" });
  const ok = res.ok && res.data?.status;
  setText("#s-status", ok ? `● Đã kết nối · v${res.data.version || "?"}` : "○ Chưa kết nối – mở app AFFtool");
}

async function pairToken() {
  const code = ($("#s-pair-code")?.value || "").trim();
  if (!code) { setText("#s-out", "Nhập mã ghép nối 6 số từ AFFtool Settings trước (hạn 5 phút)."); return; }
  setText("#s-out", "Đang ghép nối…");
  const res = await send({ type: "PAIR", pairing_code: code });
  if (res.ok && res.data?.token) {
    const apiBase = $("#s-api")?.value.trim() || "http://127.0.0.1:5000";
    if ($("#s-token")) $("#s-token").value = res.data.token;
    await chrome.storage.local.set({ apiBase, token: res.data.token });
    setText("#s-out", "Đã ghép nối với AFFtool.");
  } else {
    setText("#s-out", `Ghép nối thất bại (${res.status}): ${res.data?.error || "kiểm tra mã/hạn 5 phút"}`);
  }
  updateConnectionStatus();
}

document.addEventListener("DOMContentLoaded", async () => {
  $("#btn-capture")?.addEventListener("click", async () => renderCapture(await scrapeActiveTab()));
  $("#btn-save")?.addEventListener("click", capture);
  $("#btn-analyze")?.addEventListener("click", quickAnalyze);
  $("#btn-save-settings")?.addEventListener("click", saveSettings);
  $("#btn-pair")?.addEventListener("click", pairToken);
  await loadSettings();
  listProducts();
});
