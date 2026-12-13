// Side panel UI. All handlers are bound with addEventListener (MV3 CSP:
// no inline scripts, no inline event handlers). Requires common.js first.
(() => {
  "use strict";

  const C = globalThis.__afftoolCommon || {};
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));

  const send = (msg) => new Promise((r) => chrome.runtime.sendMessage(msg, r));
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

  // EXT-011: recompute the signature from the SAME inputs used at capture time.
  function currentSignature(tab, capture) {
    const raw = (capture && capture.signatureRaw) || {};
    return C.buildSnapshotSignature(tab, {
      canonical: raw.canonical || "",
      sku: raw.sku || "",
      title: raw.title || (tab && tab.title) || "",
    });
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
      const page = C.classifyPage(tab.url || "");
      const actions = C.pageActions(page.type);
      const typeEl = $("#page-type");
      const actionEl = $("#page-actions");
      if (typeEl) typeEl.textContent = `Loại trang: ${page.type} · ${label}`;
      if (actionEl) actionEl.textContent = `Hành động: ${actions.join(" · ")}`;
      const isProduct = page.type === C.PAGE_TYPES.PRODUCT || page.type === C.PAGE_TYPES.AFFILIATE;
      $("#btn-opportunity") && ($("#btn-opportunity").disabled = !isProduct);
      $("#btn-content") && ($("#btn-content").disabled = !isProduct);
      if (lastCapture && (lastCapture.tabId != null && tab.id !== lastCapture.tabId ||
          lastCapture.product && lastCapture.product.snapshot_signature &&
          lastCapture.product.snapshot_signature !== currentSignature(tab, lastCapture))) {
        lastCapture = null;
        C.renderCapture(null);
        updateAiContext();
      }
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
  let captureToken = 0;
  async function doCapture() {
    const out = $("#capture-out");
    const token = ++captureToken;
    if (out) out.textContent = "Đang đọc trang…";
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const startedAt = tab && tab.url || "";
    const r = await C.extractTabProduct(tab);
    // SPA navigation / tab switch during an async read invalidates the result.
    if (token !== captureToken || !tab || tab.url !== startedAt) return null;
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
      scope: "sidepanel",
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


  async function validContext() {
    let p = lastCapture && lastCapture.product;
    if (!p) return null;
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || (lastCapture.tabId != null && tab.id !== lastCapture.tabId) ||
        (p.snapshot_signature && p.snapshot_signature !== currentSignature(tab, lastCapture))) {
      lastCapture = null; C.renderCapture(null); updateAiContext(); return null;
    }
    return p;
  }


  async function runAi({ mode = "chat", message = "", opportunity = false } = {}) {
    const p = await validContext();
    const text = message || ($("#a-q") && $("#a-q").value.trim()) || "";
    if (!text) return;
    if (out) appendLine(out, "user", text);
    await chat.sendMessage(text, {
      mode,
      agentId: mode === "deep_research" ? "agent_research" : "agent_fast",
      contexts: p && p.id ? ["product"] : [],
      productId: p && p.id ? p.id : null,
      pageSnapshot: p && !p.id ? { ...p, captured_at: lastCapture?.capturedAt || "" } : null,
    });
  }

  sendBtn?.addEventListener("click", () => runAi({ mode: "chat" }));
  $("#btn-research")?.addEventListener("click", () => runAi({ mode: "deep_research" }));
  $("#btn-generate")?.addEventListener("click", () => {
    const channel = ($("#a-channel") && $("#a-channel").value) || "tiktok";
    runAi({ mode: "chat", message: `Tạo nội dung quảng bá cho ${channel} từ ngữ cảnh sản phẩm hiện tại. Bao gồm hook, caption, CTA, kịch bản, hashtag. Chỉ dùng dữ liệu đã cung cấp; không bịa hoa hồng hay doanh số.` });
  });
  $("#btn-opportunity")?.addEventListener("click", async () => {
    const p = lastCapture && lastCapture.product;
    if (!p) { setStatus($("#capture-out"), "Đọc trang trước khi đánh giá.", "warn"); return; }
    const price = p.price;
    const rate = p.commission_rate;
    const rating = p.rating;
    const lines = [];
    if (price != null && rate != null) lines.push(`Hoa hồng ước tính: ${Math.round(price * rate / 100).toLocaleString("vi-VN")} ₫/đơn (${rate}%)`);
    else lines.push("Chưa đủ giá + hoa hồng có nguồn để tính giá trị hoa hồng.");
    if (rating != null) lines.push(`Đánh giá: ${rating}/5${p.rating_count ? ` (${p.rating_count} lượt)` : ""}`);
    if (p.missing_fields && p.missing_fields.length) lines.push(`Thiếu dữ liệu: ${p.missing_fields.join(", ")}`);
    lines.push("Không có dữ liệu doanh số đáng tin – không tự chấm điểm hay gọi AI khi số họclocal đã đủ.");
    setStatus($("#capture-out"), lines.join(" · "), "ok");
  });
    stopBtn?.addEventListener("click", () => chat.stop());
    $("#a-save")?.addEventListener("click", async () => {
      const p = lastCapture && lastCapture.product;
      const r = await chat.saveAnswer({ productId: p && p.id ? p.id : null, source: "extension_sidepanel" });
      if (saveOut) saveOut.textContent = r && r.ok && r.data
        ? `Đã lưu kết quả ${r.data.result.result_id}`
        : `Lỗi lưu: ${(r && r.data && r.data.error) || "không rõ"}`;
    });
    $("#a-copy")?.addEventListener("click", async () => {
      if (!chat.answer) { setStatus(saveOut, "Chưa có kết quả để sao chép.", "warn"); return; }
      try { await navigator.clipboard.writeText(chat.answer); setStatus(saveOut, "Đã sao chép.", "ok"); }
      catch { setStatus(saveOut, "Không thể sao chép trong side panel.", "bad"); }
    });
    $("#a-package")?.addEventListener("click", () => {
      if (!chat.answer) { setStatus(saveOut, "Chưa có kết quả để chuẩn bị bản xuất bản.", "warn"); return; }
      const channel = ($("#a-channel") && $("#a-channel").value) || "tiktok";
      const p = lastCapture && lastCapture.product;
      const pkg = { channel, content: chat.answer, source_url: p && p.product_url || "",
        affiliate_url: p && p.affiliate_url || "", task_id: chat.context && chat.context.taskId || null,
        request_id: chat.context && chat.context.requestId || null };
      try {
        const blob = new Blob([JSON.stringify(pkg, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url; a.download = `afftool-publish-${channel}.json`; a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        setStatus(saveOut, "Đã tạo publishing package; đăng trên nền tảng bởi người dùng.", "ok");
      } catch { setStatus(saveOut, "Không thể tạo file xuất bản.", "bad"); }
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
    $("#btn-capture")?.addEventListener("click", () => doCapture());
    $("#btn-save")?.addEventListener("click", async () => {
      const p = lastCapture && lastCapture.product;
      if (!p || !p.name) { setStatus($("#capture-out"), "Đọc trang trước khi lưu.", "warn"); return; }
      const r = await C.capture();
      if (r && r.ok && r.data && r.data.id != null) { p.id = r.data.id; updateAiContext(); }
      await refreshOutbox();
    });
    $("#btn-replay")?.addEventListener("click", async () => {
      setStatus($("#outbox-out"), "Đang đồng bộ Outbox…");
      const r = await send({ type: "OUTBOX_REPLAY" });
      await refreshOutbox();
      setStatus($("#outbox-out"), r && r.ok ? "Đã xử lý hàng đợi. Xem trạng thái từng bản ghi." : "Không thể đồng bộ Outbox.", r && r.ok ? "ok" : "bad");
    });
    $("#btn-pick-tabs")?.addEventListener("click", openTabPicker);
    $("#btn-compare")?.addEventListener("click", runComparison);
    $("#btn-compare-page")?.addEventListener("click", runComparison);
    $("#capture-data")?.addEventListener("submit", (e) => e.preventDefault());
    await C.loadSettings();
    await refreshOutbox();
    C.listProducts();
    updateAiContext();
  }

  async function refreshOutbox() {
    const r = await send({ type: "OUTBOX_LIST" });
    const box = $("#outbox-out");
    if (!box || !r || !r.ok) return;
    const pending = (r.rows || []).filter((x) => x.status !== "synced");
    box.textContent = pending.length
      ? `Outbox: ${pending.map((x) => `${x.status}: ${(x.product && x.product.name) || x.idempotency_key}`).join(" · ")}`
      : "Outbox: tất cả đã đồng bộ.";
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


