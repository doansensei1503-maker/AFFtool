// Side panel UI. All handlers are bound with addEventListener (MV3 CSP:
// no inline scripts, no inline event handlers). Requires common.js first.
(() => {
  "use strict";

  const C = globalThis.__afftoolCommon || {};
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));

  let lastCapture = null;      // { product, platform, source, url, title, limitations }
  let selectedTabIds = new Set();

  function setStatus(el, text, kind) {
    if (!el) return;
    el.textContent = text;
    el.classList.remove("ok", "bad", "warn");
    if (kind) el.classList.add(kind);
  }

  // ---- tabs ----
  function bindTabs() {
    $$(".tabs button").forEach((b) => b.addEventListener("click", () => {
      $$(".tabs button").forEach((x) => {
        const on = x === b;
        x.classList.toggle("active", on);
        x.setAttribute("aria-selected", on ? "true" : "false");
      });
      $$("[data-panel]").forEach((p) => { p.hidden = p.dataset.panel !== b.dataset.tab; });
    }));
  }

  // ---- tab detection (metadata only; never reads page content) ----
  async function refreshTabInfo() {
    const src = $("#tab-source");
    const urlEl = $("#tab-url");
    const perm = $("#tab-permission");
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab) { if (src) src.textContent = "Không có tab đang hoạt động."; return; }
      if (lastCapture && lastCapture.tabId != null && tab.id !== lastCapture.tabId) {
        lastCapture = null;
        C.renderCapture(null);
        updateAiContext();
      }
      const platform = C.detectPlatform(tab.url);
      const label = (C.PLATFORM_LABELS && C.PLATFORM_LABELS[platform]) || platform;
      if (src) src.textContent = `Nguồn: ${label} · ${(tab.title || "").slice(0, 90)}`;
      if (urlEl) urlEl.textContent = tab.url || "";
      const readable = /^https?:/i.test(tab.url || "");
      setStatus(perm, readable ? "" : "Tab này không đọc được (chỉ http/https công khai).",
        readable ? "" : "warn");
    } catch (err) {
      if (src) src.textContent = `Không nhận diện được tab: ${(err && err.message) || err}`;
    }
  }

  // ---- capture ----
  async function doCapture({ save = false } = {}) {
    const out = $("#capture-out");
    if (out) out.textContent = "Đang đọc trang…";
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const r = await C.extractTabProduct(tab);
    if (!r.ok) {
      lastCapture = null;
      C.renderCapture(null);
      if (out) out.textContent = r.message;
      setStatus($("#tab-permission"), r.message, "warn");
      return null;
    }
    lastCapture = r;
    lastCapture.capturedAt = new Date().toISOString();
    if (!lastCapture.tabId && tab) lastCapture.tabId = tab.id;
    C.renderCapture(r);
    const notes = (r.limitations || []).join(" ");
    if (out) out.textContent = notes;
    setStatus($("#tab-permission"), "", "");
    updateAiContext();
    if (!save) return r;
    if (!r.product.name) { if (out) out.textContent = "Không nhận diện được tên sản phẩm. Nhập tên để lưu."; return r; }
    const ok = await confirmAction(`Lưu "${r.product.name}" vào AFFtool? Chỉ ghi dữ liệu bạn đang xem.`);
    if (!ok) { if (out) out.textContent = "Đã hủy."; return r; }
    const saved = await C.capture();
    if (saved && saved.ok && saved.data && saved.data.id != null) {
      lastCapture.product.id = saved.data.id;
      updateAiContext();
    }
    return r;
  }

  // Fail-closed in-panel confirmation. window.confirm is unavailable/blocked
  // in many side panels; a failed dialog must NEVER be treated as approval.
  function confirmAction(message) {
    return new Promise((resolve) => {
      try {
        let box = $("#afftool-confirm");
        if (!box) {
          box = document.createElement("div");
          box.id = "afftool-confirm";
          box.setAttribute("role", "dialog");
          box.setAttribute("aria-modal", "true");
          box.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.45);display:flex;"
            + "align-items:center;justify-content:center;z-index:99999;padding:16px";
          const card = document.createElement("div");
          card.className = "confirm-card";
          // Tokens come from the panel; the card never relies on app-only classes.
          card.style.cssText = "background:var(--paper,#fff);color:var(--ink,#111);padding:16px;"
            + "border-radius:12px;max-width:320px;border:1px solid var(--line,#ddd);"
            + "box-shadow:0 12px 40px rgba(0,0,0,.25)";
          const text = document.createElement("p");
          text.id = "afftool-confirm-text";
          text.style.cssText = "margin:0 0 12px;font-size:13px;line-height:1.5";
          const actions = document.createElement("div");
          actions.className = "actions";
          actions.style.cssText = "display:flex;gap:8px;justify-content:flex-end;margin:0";
          const yes = document.createElement("button");
          yes.id = "afftool-confirm-yes";
          yes.className = "primary";
          yes.textContent = "Xác nhận";
          const no = document.createElement("button");
          no.id = "afftool-confirm-no";
          no.className = "ghost";
          no.textContent = "Hủy";
          actions.append(yes, no);
          card.append(text, actions);
          box.appendChild(card);
          document.body.appendChild(box);
        }
        $("#afftool-confirm-text").textContent = String(message || "");
        box.hidden = false;
        box.style.display = "flex";
        const yes = $("#afftool-confirm-yes");
        const no = $("#afftool-confirm-no");
        const finish = (ok) => {
          box.hidden = true;
          box.style.display = "none";
          yes.onclick = null; no.onclick = null;
          resolve(Boolean(ok));
        };
        yes.onclick = () => finish(true);
        no.onclick = () => finish(false);
        yes.focus();
      } catch {
        resolve(false); // never auto-approve on dialog failure
      }
    });
  }

  function updateAiContext() {
    const el = $("#ai-context");
    if (!el) return;
    const p = lastCapture && lastCapture.product;
    if (p && p.id) { el.textContent = `Ngữ cảnh: sản phẩm #${p.id} · ${p.name || ""}`; return; }
    if (p) { el.textContent = `Ngữ cảnh: ${p.name || "sản phẩm chưa lưu"} (chưa có ID trong AFFtool).`; return; }
    el.textContent = "Chưa có sản phẩm trong ngữ cảnh.";
  }

  // ---- multi-tab comparison ----
  async function openTabPicker() {
    const picker = $("#tab-picker");
    if (!picker) return;
    picker.textContent = "";
    const tabs = await C.listReadableTabs();
    if (!tabs.length) {
      const p = document.createElement("div");
      p.className = "muted";
      p.textContent = "Không có tab http/https nào để chọn.";
      picker.appendChild(p);
      picker.hidden = false;
      return;
    }
    tabs.forEach((t) => {
      const label = document.createElement("label");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.value = String(t.id);
      cb.checked = selectedTabIds.has(t.id);
      cb.addEventListener("change", () => {
        if (cb.checked) selectedTabIds.add(t.id); else selectedTabIds.delete(t.id);
        const btn = $("#btn-compare");
        if (btn) btn.disabled = selectedTabIds.size < 2;
      });
      const span = document.createElement("span");
      span.textContent = `${t.title || t.url}`;
      label.append(cb, span);
      picker.appendChild(label);
    });
    picker.hidden = false;
  }

  function renderComparison(cmp) {
    const table = $("#compare-table");
    const out = $("#compare-out");
    if (!table) return;
    table.textContent = "";
    if (!cmp || !cmp.rows.length) return;
    const t = document.createElement("table");
    const head = document.createElement("tr");
    ["Sản phẩm", "Giá", "Hoa hồng", "Đánh giá", "Nguồn"].forEach((h) => {
      const th = document.createElement("th");
      th.textContent = h;
      head.appendChild(th);
    });
    t.appendChild(head);
    cmp.rows.forEach((r) => {
      const tr = document.createElement("tr");
      [r.name,
       r.price == null ? "—" : r.price.toLocaleString("vi-VN") + "₫",
       r.commission_rate == null ? "—" : `${r.commission_rate}%` + (r.commission_value != null ? ` (${r.commission_value.toLocaleString("vi-VN")}₫)` : ""),
       r.rating == null ? "—" : String(r.rating),
       r.source].forEach((v) => {
        const td = document.createElement("td");
        td.textContent = v;
        tr.appendChild(td);
      });
      t.appendChild(tr);
    });
    table.appendChild(t);
    if (out) {
      const s = cmp.summary;
      out.textContent = `${cmp.report.complete ? "So sánh đầy đủ" : "So sánh một phần"}: ` +
        `đã chọn ${cmp.report.selected} · đọc ${cmp.report.read} · lỗi ${cmp.report.failed} · ` +
        `có giá ${s.priced}` +
        (s.min_price != null ? ` · thấp nhất ${s.min_price.toLocaleString("vi-VN")}₫` : "") +
        (s.price_spread != null ? ` · chênh lệch ${s.price_spread.toLocaleString("vi-VN")}₫` : "") +
        " · số học local, không gọi AI.";
    }
  }

  async function runComparison() {
    const out = $("#compare-out");
    if (selectedTabIds.size < 2) { if (out) out.textContent = "Chọn ít nhất 2 tab."; return; }
    if (out) out.textContent = "Đang đọc các tab đã chọn…";
    const tabs = await chrome.tabs.query({ currentWindow: true });
    const byId = new Map((tabs || []).map((t) => [t.id, t]));
    const items = [];
    const failures = [];
    const collectedAt = new Date().toISOString();
    const FIELDS = ["name", "price", "commission_rate", "rating"];
    for (const id of selectedTabIds) {
      const tab = byId.get(id);
      if (!tab) { failures.push(`${id}: tab đã đóng`); continue; }
      const r = await C.extractTabProduct(tab);
      if (!r.ok) { failures.push(`${tab.title || tab.url}: ${r.message || r.reason || "không đọc được"}`); continue; }
      const missing = FIELDS.filter((k) => r.product[k] == null || r.product[k] === "");
      items.push({ ...r.product, source: r.source, rating: r.product.rating,
                   collectedAt: r.capturedAt || collectedAt, missingFields: missing });
    }
    const cmp = C.compareProducts(items);
    cmp.report = {
      selected: selectedTabIds.size, read: items.length, failed: failures.length,
      failures, collectedAt,
      sources: items.map((i) => i.source || "local"),
      missingFields: items.flatMap((i) => i.missingFields.map((f) => `${i.name || i.url}: ${f}`)),
      complete: failures.length === 0 && items.every((i) => i.missingFields.length === 0),
    };
    renderComparison(cmp);
    const box = document.createElement("div");
    box.className = cmp.report.complete ? "pill" : "warn-box";
    box.textContent = `Đã chọn ${cmp.report.selected} tab · đọc thành công ${cmp.report.read} · thất bại ${cmp.report.failed}` +
      ` · nguồn: ${cmp.report.sources.join(", ") || "—"} · thiếu: ${cmp.report.missingFields.join(", ") || "không"}` +
      ` · thời điểm ${collectedAt}`;
    if (failures.length) box.textContent += "\n" + failures.join("\n");
    const table = $("#compare-table");
    if (table) table.prepend(box);
  }

  // ---- Core chat ----
  function bindChat() {
    const out = $("#a-out");
    const stateEl = $("#chat-state");
    const sendBtn = $("#btn-analyze");
    const stopBtn = $("#btn-analyze-stop");
    const saveOut = $("#a-save-out");
    const chat = new C.ChatSession({
      storage: chrome.storage.local,
      onChange: ({ state, text }) => {
        if (stateEl) stateEl.textContent = `[${state}] ${text}`;
        const busy = C.isBusyState(state);
        if (sendBtn) sendBtn.disabled = busy;
        if (stopBtn) stopBtn.disabled = !busy;
        if (state === "COMPLETED" && out) appendLine(out, "assistant", chat.answer);
        if ((state === "FAILED" || state === "UNKNOWN") && out) appendLine(out, "error", text);
      },
    });
    globalThis.__afftoolChat = chat;
    void chat.restore().then((restored) => {
      if (!restored || !out || chat.state === "IDLE") return;
      if (chat.answer) appendLine(out, "assistant", chat.answer);
      appendLine(out, "error", "Đã khôi phục trạng thái trước đó. Không gửi lại request chưa xác định kết quả.");
    });

    sendBtn?.addEventListener("click", async () => {
      const message = ($("#a-q") && $("#a-q").value.trim()) || "";
      if (!message) return;
      let p = lastCapture && lastCapture.product;
      if (p) {
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        if (!tab || (lastCapture.tabId != null && tab.id !== lastCapture.tabId)) {
          lastCapture = null; p = null; C.renderCapture(null); updateAiContext();
        }
      }
      if (out) appendLine(out, "user", message);
      await chat.sendMessage(message, {
        // Saved products use their Product ID; unsaved page snapshots are sent
        // explicitly as evidence, with no manual ID required.
        contexts: p && p.id ? ["product"] : [],
        productId: p && p.id ? p.id : null,
        pageSnapshot: p && !p.id ? { ...p, captured_at: lastCapture?.capturedAt || "" } : null,
      });
    });
    stopBtn?.addEventListener("click", () => chat.stop());
    $("#a-save")?.addEventListener("click", async () => {
      const p = lastCapture && lastCapture.product;
      const r = await chat.saveAnswer({ productId: p && p.id ? p.id : null, source: "extension_sidepanel" });
      if (saveOut) saveOut.textContent = r && r.ok && r.data
        ? `Đã lưu kết quả ${r.data.result.result_id}`
        : `Lỗi lưu: ${(r && r.data && r.data.error) || "không rõ"}`;
    });
  }

  function appendLine(el, role, text) {
    const row = document.createElement("div");
    row.className = `chat-line ${role}`;
    const b = document.createElement("b");
    b.textContent = role === "user" ? "Bạn" : role === "error" ? "Lỗi" : "AI";
    const body = document.createElement("div");
    body.textContent = text;
    row.append(b, body);
    el.appendChild(row);
    el.scrollTop = el.scrollHeight;
  }

  // ---- settings ----
  function bindSettings() {
    $("#btn-save-settings")?.addEventListener("click", () => C.saveSettings());
    $("#btn-pair")?.addEventListener("click", () => C.pairToken());
  }

  async function init() {
    bindTabs();
    bindChat();
    bindSettings();
    await refreshTabInfo();
    tabWatchers();
    $("#btn-capture")?.addEventListener("click", () => doCapture({ save: false }));
    $("#btn-capture-save")?.addEventListener("click", () => doCapture({ save: true }));
    $("#btn-save")?.addEventListener("click", () => C.capture());
    $("#btn-open-full")?.addEventListener("click", async () => {
      const win = await chrome.windows.getCurrent();
      await chrome.sidePanel.open({ windowId: win.id });
      const status = await new Promise((r) => chrome.runtime.sendMessage({ type: "STATUS" }, r));
      const base = (status && status.apiBase) || "http://127.0.0.1:5010";
      await chrome.tabs.create({ url: `${base}/#ai` });
    });
    $("#btn-pick-tabs")?.addEventListener("click", openTabPicker);
    $("#btn-compare")?.addEventListener("click", runComparison);
    $("#capture-data")?.addEventListener("submit", (e) => e.preventDefault());
    await C.loadSettings();
    C.listProducts();
    updateAiContext();
  }

  // Re-detect on tab activation/update WITHOUT reading page content.
  function tabWatchers() {
    if (!chrome.tabs || !chrome.tabs.onActivated) return;
    chrome.tabs.onActivated.addListener(() => refreshTabInfo());
    chrome.tabs.onUpdated.addListener((_id, info, tab) => {
      if (info && (info.url || info.title) && tab && tab.active) refreshTabInfo();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
