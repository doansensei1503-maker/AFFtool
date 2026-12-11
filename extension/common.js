// Shared popup/side-panel logic.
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

function meta(sel) {
  const el = document.querySelector(sel);
  return el ? (el.content || el.textContent || "").trim() : "";
}

// Read only PUBLIC page data the user is looking at. No cookies, no tokens.
async function scrapeActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.url) return null;
  if (tab.url.startsWith("chrome-extension://") || tab.url.startsWith("chrome:")) return null;

  let title = tab.title || "", price = "", ogTitle = "", ogDesc = "", productId = "";
  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => {
        const g = (s) => { const e = document.querySelector(s); return e ? (e.content || e.textContent || "").trim() : ""; };
        return {
          title: g('meta[property="og:title"]') || document.title,
          price: g('[itemprop="price"]') || g('meta[property="product:price:amount"]') ||
                 g('meta[property="og:price:amount"]') || g('[class*="price"]'),
          desc: g('meta[property="og:description"]') || g('meta[name="description"]'),
          productId: (location.pathname.match(/(\d{6,})/) || [])[1] || "",
        };
      },
    });
    const r = results?.[0]?.result || {};
    title = r.title || title; price = r.price || ""; ogTitle = r.title || ""; ogDesc = r.desc || "";
    productId = r.productId || "";
  } catch { /* page may block injection; user enters manually */ }

  const priceNum = (String(price).replace(/[^\d]/g, "") || "");
  return {
    name: (ogTitle || title || "").slice(0, 200),
    price: priceNum ? Number(priceNum) : null,
    platform: detectPlatform(tab.url),
    product_url: tab.url,
    product_id: productId || "",
    notes: ogDesc ? ogDesc.slice(0, 500) : "",
  };
}

function renderCapture(p) {
  if (!p) { $("#capture-box").innerHTML = `<p class="muted">Không đọc được tab này. Mở trang sản phẩm rồi thử lại.</p>`; return; }
  $("#capture-box").innerHTML = `
    <label>Tên sản phẩm<input id="c-name" value="${(p.name || "").replace(/"/g, "&quot;")}"></label>
    <label>Giá (₫)<input id="c-price" type="number" value="${p.price ?? ""}"></label>
    <label>Hoa hồng %<input id="c-rate" type="number" step="0.1"></label>
    <label>Platform<input id="c-platform" value="${p.platform}" readonly></label>
    <label>Product ID<input id="c-pid" value="${p.product_id || ""}"></label>
    <label>URL<input id="c-url" value="${(p.product_url || "").replace(/"/g, "&quot;")}" readonly></label>`;
  $("#capture-data")._raw = p;
}

async function capture() {
  const raw = $("#capture-data")._raw || {};
  const product = {
    ...raw,
    name: $("#c-name")?.value || raw.name,
    price: $("#c-price")?.value || raw.price,
    commission_rate: $("#c-rate")?.value || null,
    product_id: $("#c-pid")?.value || raw.product_id,
  };
  const res = await send({ type: "CAPTURE", product });
  $("#capture-out").textContent = res.ok
    ? `Đã lưu sản phẩm #${res.data.id}`
    : `Lỗi (${res.status}): ${res.data?.error || "không rõ"}`;
}

async function quickAnalyze() {
  const id = $("#a-id")?.value;
  const q = $("#a-q")?.value || "Phân tích cơ hội sản phẩm này.";
  const res = await send({ type: "API", path: "/api/ai/analyze", opts: { method: "POST", body: { product_id: id || null, question: q } } });
  const out = $("#a-out");
  out.textContent = res.data?.text || res.data?.error || `Lỗi ${res.status}`;
}

async function listProducts() {
  const res = await send({ type: "API", path: "/api/products" });
  const el = $("#product-list");
  if (!el) return;
  if (!res.ok) { el.innerHTML = `<p class="muted">Không kết nối được ứng dụng local (${res.status}). Kiểm tra app đang chạy.</p>`; return; }
  el.innerHTML = res.data.slice(0, 50).map((p) => `
    <div class="item">
      <div><b>${p.name}</b><div class="muted">${p.platform || ""} · ${p.opportunity_score ?? "–"} điểm · ${p.classification}</div></div>
      <button data-id="${p.id}" class="watch">⭑</button>
    </div>`).join("") || `<p class="muted">Chưa có sản phẩm.</p>`;
  el.querySelectorAll(".watch").forEach((b) =>
    b.addEventListener("click", async () => {
      const r = await send({ type: "API", path: "/api/watchlist", opts: { method: "POST", body: { product_id: Number(b.dataset.id) } } });
      b.textContent = r.ok ? "✓" : "✕";
    }));
}

async function saveSettings() {
  await chrome.storage.local.set({ apiBase: $("#s-api").value.trim(), token: $("#s-token").value.trim() });
  $("#s-out").textContent = "Đã lưu.";
}

async function loadSettings() {
  const s = await chrome.storage.local.get(["apiBase", "token"]);
  if ($("#s-api")) $("#s-api").value = s.apiBase || "http://127.0.0.1:5000";
  if ($("#s-token")) $("#s-token").value = s.token || "";
}

async function pairToken() {
  const res = await send({ type: "API", path: "/api/extension/pair", opts: { method: "POST" } });
  if (res.ok && res.data.token) { $("#s-token").value = res.data.token; await saveSettings(); }
  else $("#s-out").textContent = `Không lấy được token (${res.status}).`;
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
