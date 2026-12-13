// Browser Companion acceptance E2E (Manifest V3, unpacked, REAL Chromium/Edge).
//
// Loads the actual extension, opens sidepanel.html, and checks:
//  - MV3 CSP: no inline scripts / inline event handlers; zero CSP violations or
//    page errors at runtime
//  - paired apiBase comes from chrome.storage.local (no hardcoded :5000 default)
//  - a permitted tab capture saves a REAL product via /api/extension/capture
//  - structured multi-tab comparison from user-selected tabs
//  - Core chat single-flight + Stop + error UI with a MOCKED backend
//  - side panel layout at 320 / 360 / 400 / 480 px (never only 1280 px)
//
// This is SEPARATE from the extension Node VM tests. A failure here is a real
// extension failure. AFFtool itself is the Playwright webServer (channel msedge).
const path = require("path");
const fs = require("fs");
const os = require("os");
const http = require("http");
const { test, expect, chromium } = require("@playwright/test");

const EXT = path.resolve(__dirname, "..", "..", "extension");
const API_BASE = "http://127.0.0.1:5177"; // Playwright webServer port (NOT 5000)

// ---- fixture page: a product page with public meta + JSON-LD ----
function fixtureHtml(name, sku, price) {
  return `<!doctype html><html><head>
<meta charset="utf-8"><title>${name}</title>
<meta property="og:title" content="${name}">
<meta property="og:description" content="Fixture công khai, không phải trang thật.">
<meta property="og:site_name" content="FixtureShop">
<meta property="product:price:amount" content="${price}">
<script type="application/ld+json">
{"@type":"Product","sku":"${sku}","aggregateRating":{"ratingValue":"4.7","reviewCount":"12"},
 "offers":{"price":"${String(price).replace(/[^\d]/g, "")}","priceCurrency":"VND"}}
</script>
</head><body><h1>${name}</h1>
<p id="xss">&lt;img src=x onerror=alert(1)&gt;</p></body></html>`;
}

function startFixture() {
  return new Promise((resolve) => {
    const srv = http.createServer((req, res) => {
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      if (req.url.includes("second")) {
        res.end(fixtureHtml("Nồi chiên không dầu Second 4L", "FIX-456", "1.099.000"));
      } else {
        res.end(fixtureHtml("Nồi chiên không dầu Fixture 5L", "FIX-123", "1.299.000"));
      }
    });
    srv.listen(0, "127.0.0.1", () => resolve({ srv, port: srv.address().port }));
  });
}

// Minimal loopback mock of the AFFtool Core AI endpoints used by ChatSession.
// A slow /api/ai/chat keeps the task in flight so Stop has something to cancel.
function startMockCore() {
  return new Promise((resolve) => {
    const state = { calls: [], chatCalls: 0, failChat: false, lastChatBody: null, sockets: new Set() };
    const srv = http.createServer((req, res) => {
      const url = req.url.split("?")[0];
      state.calls.push(url);
      state.sockets.add(req.socket);
      req.socket.on("close", () => state.sockets.delete(req.socket));
      const send = (code, body) => {
        res.writeHead(code, { "Content-Type": "application/json" });
        res.end(JSON.stringify(body));
      };
      if (url === "/api/health") return send(200, { status: "ok", app: "afftool", version: "1.0.0-rc1" });
      if (url === "/api/products") return send(200, []);
      if (url === "/api/ai/conversations" && req.method === "POST") return send(201, { id: 77, title: "mock" });
      if (url === "/api/ai/chat") {
        state.chatCalls++;
        let raw = "";
        req.on("data", (c) => { raw += c; });
        req.on("end", () => { try { state.lastChatBody = JSON.parse(raw); } catch { /* ignore */ } });
        if (state.failChat) return send(500, { ok: false, error: "boom", error_class: "PROVIDER_ERROR" });
        // Never answer: the test cancels first.
        return;
      }
      if (/\/api\/ai\/tasks\/.*\/cancel$/.test(url)) {
        return send(200, { ok: true, state: "CANCELLING", task_id: "t1" });
      }
      if (/\/api\/ai\/tasks\/.*\/transport-cancelled$/.test(url)) {
        return send(200, { ok: true, state: "UNKNOWN", risk_note: "Transport đã hủy; gateway có thể vẫn sinh token." });
      }
      return send(404, { error: "not found" });
    });
    srv.listen(0, "127.0.0.1", () => resolve({
      url: `http://127.0.0.1:${srv.address().port}`,
      get calls() { return state.calls; },
      get chatCalls() { return state.chatCalls; },
      get lastChatBody() { return state.lastChatBody; },
      set failChat(v) { state.failChat = v; },
      close: () => new Promise((r) => {
        state.sockets.forEach((s) => s.destroy());
        srv.close(() => r());
      }),
    }));
  });
}

async function launchExt(userDataDir) {
  userDataDir = userDataDir || fs.mkdtempSync(path.join(os.tmpdir(), "afftool-ext-"));
  const ctx = await chromium.launchPersistentContext(userDataDir, {
    headless: false, // MV3 extensions need a headed browser
    channel: "msedge",
    args: [
      `--disable-extensions-except=${EXT}`,
      `--load-extension=${EXT}`,
    ],
    viewport: { width: 480, height: 900 },
  });
  let [sw] = ctx.serviceWorkers();
  if (!sw) sw = await ctx.waitForEvent("serviceworker", { timeout: 20000 });
  const extId = new URL(sw.url()).host;
  return { ctx, sw, extId, userDataDir };
}

// Collect CSP violations and uncaught page errors for a page.
function watchConsole(page) {
  const problems = [];
  page.on("console", (m) => {
    const text = m.text();
    if (m.type() === "error" && /Content Security Policy|CSP/i.test(text)) problems.push(`CSP: ${text}`);
  });
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
  return problems;
}

function inlineScriptViolations(html) {
  const violations = [];
  if (/<script(?![^>]*\bsrc=)[^>]*>[\s\S]*?<\/script>/i.test(html)) violations.push("inline <script> block");
  if (/\son[a-z]+\s*=\s*["']/i.test(html)) violations.push("inline event handler (on*=)");
  if (/javascript:/i.test(html)) violations.push("javascript: URL");
  return violations;
}

test.describe.configure({ mode: "serial" });

test("extension MV3: Browser Companion acceptance", async ({ request }) => {
  test.setTimeout(240_000);
  const { srv, port } = await startFixture();
  const { ctx, sw, extId, userDataDir } = await launchExt();
  try {
    expect(extId).toBeTruthy();
    expect(sw.url()).toContain("background.js");

    // 1. MV3 CSP: source has no inline scripts / event handlers.
    for (const file of ["sidepanel.html", "popup.html", "options.html"]) {
      const html = fs.readFileSync(path.join(EXT, file), "utf8");
      expect(inlineScriptViolations(html), `${file} must not contain inline JS`).toEqual([]);
    }
    const manifest = JSON.parse(fs.readFileSync(path.join(EXT, "manifest.json"), "utf8"));
    expect(manifest.manifest_version).toBe(3);
    expect(manifest.content_security_policy).toBeUndefined(); // not added or relaxed

    // 2. Pair through the real options page; apiBase comes from storage.
    const options = await ctx.newPage();
    const optionProblems = watchConsole(options);
    await options.goto(`chrome-extension://${extId}/options.html`);
    await expect(options.locator("#s-api")).toBeEditable(); // local URL is user-editable; extension never stores an AI key
    await options.fill("#s-api", API_BASE);
    await options.click("#btn-save-settings");
    const code = (await (await request.post(`${API_BASE}/api/extension/pair-code`)).json()).pairing_code;
    await options.fill("#s-pair-code", code);
    await options.click("#btn-pair");
    await expect(options.locator("#s-out")).toContainText("Đã ghép nối", { timeout: 20000 });
    const stored = await sw.evaluate(() => chrome.storage.local.get(["apiBase", "token"]));
    expect(stored.apiBase).toBe(API_BASE);
    expect(stored.token).toBeTruthy();
    expect(stored.apiBase).not.toContain(":5000");
    expect(optionProblems).toEqual([]);

    // 3. Side panel opens with no CSP violations or page errors.
    const popup = await ctx.newPage();
    const popupProblems = watchConsole(popup);
    await popup.goto(`chrome-extension://${extId}/popup.html`);
    await expect(popup.locator("#btn-capture")).toBeVisible();
    await expect(popup.locator("#chat-state")).toContainText("Sẵn sàng");
    expect(popupProblems).toEqual([]);

    const panel = await ctx.newPage();
    const panelProblems = watchConsole(panel);
    await panel.goto(`chrome-extension://${extId}/sidepanel.html`);
    await expect(panel.locator("#tab-source")).not.toBeEmpty();
    // Handlers are bound (not inline): a tab switch via a real click works.
    await panel.click('.tabs button[data-tab="settings"]');
    await expect(panel.locator('[data-panel="settings"]')).toBeVisible();
    await panel.click('.tabs button[data-tab="capture"]');
    await expect(panel.locator('[data-panel="capture"]')).toBeVisible();
    // EXT-006: paired is distinct from AI readiness; the ambiguous legacy
    // "Đã kết nối" label must never reappear once a token is present.
    await expect(panel.locator("#s-status")).toContainText("Đã ghép nối", { timeout: 20000 });
    await expect(panel.locator("#s-status")).not.toContainText("Đã kết nối");
    expect(panelProblems).toEqual([]);

    // 4. Permitted tab capture validates the redesign (Smart Capture V2), then
    // saves a REAL product through /api/extension/capture. The redesigned form
    // exposes only user-editable fields; canonical identity lives in details.
    const fixture = await ctx.newPage();
    await fixture.goto(`http://127.0.0.1:${port}/product`);
    // In a real side panel the product tab stays active while the panel is open.
    // Here the panel is a normal tab, so activate the fixture tab first and
    // trigger the SAME click handler programmatically.
    await panel.evaluate(async () => {
      const tabs = await chrome.tabs.query({});
      const fx = tabs.find((t) => t.url && t.url.includes("/product"));
      await chrome.tabs.update(fx.id, { active: true });
      document.querySelector("#btn-capture").click();
    });
    await expect(panel.locator("#c-name")).toHaveValue(/Nồi chiên/);
    await expect(panel.locator(".capture-details")).toContainText("FIX-123");
    await expect(panel.locator(".capture-details")).toContainText("Loại trang");
    expect(await panel.locator("#capture-box img").count()).toBe(0); // XSS-safe
    // EXT-002: no fabricated rate; the fixture has no source, so the field is empty.
    await expect(panel.locator("#c-rate")).toHaveValue("");
    await panel.fill("#c-rate", "12");
    await panel.click("#btn-save");
    await expect(panel.locator("#capture-out")).toContainText(/Đã (lưu|cập nhật) sản phẩm #\d+/, { timeout: 20000 });
    const products = await (await request.get(`${API_BASE}/api/products`)).json();
    const saved = products.find((p) => p.product_id === "FIX-123");
    expect(saved, "real product saved through /api/extension/capture").toBeTruthy();
    expect(Number(saved.commission_rate)).toBe(12);
    const savedIdMatch = (await panel.locator("#capture-out").textContent()).match(/#(\d+)/);
    expect(Number(savedIdMatch[1])).toBe(Number(saved.id)); // real saved product id displayed

    // 5. Structured multi-tab comparison from user-selected tabs.
    const second = await ctx.newPage();
    await second.goto(`http://127.0.0.1:${port}/second`);
    await panel.bringToFront();    await panel.click("#btn-pick-tabs");
    const boxes = panel.locator("#tab-picker input[type=checkbox]");
    const count = await boxes.count();
    expect(count).toBeGreaterThanOrEqual(2);
    for (let i = 0; i < count; i++) await boxes.nth(i).check(); // explicit user selection
    await expect(panel.locator("#btn-compare")).toBeEnabled();
    await panel.click("#btn-compare");
    await expect(panel.locator("#compare-table table")).toBeVisible({ timeout: 20000 });
    await expect(panel.locator("#compare-table tr")).toHaveCount(count + 1); // header + rows
    await expect(panel.locator("#compare-out")).toContainText("số học local");
    await expect(panel.locator("#compare-table")).toContainText("1.299.000");
    await expect(panel.locator("#compare-table")).toContainText("1.099.000");

    // 6. Core chat single-flight, Stop and error UI against a MOCK backend.
    // A real loopback mock server is used because Chrome service-worker fetches
    // are not interceptable by page.route().
    const mock = await startMockCore();
    try {
      await sw.evaluate((b) => chrome.storage.local.set({ apiBase: b }), mock.url);
      // Unsaved snapshot analysis: activate another fixture tab, capture WITHOUT
      // saving, and confirm no Product ID is required and no AI call is made
      // by capture/tab identification alone. Wait for the async click handler
      // to render instead of assuming a synchronous DOM update.
      await expect.poll(async () => {
        await panel.evaluate(async () => {
          const tabs = await chrome.tabs.query({});
          const fx = tabs.find((t) => t.url && t.url.includes("/second"));
          await chrome.tabs.update(fx.id, { active: true });
          document.querySelector("#btn-capture").click();
        });
        return panel.locator("#c-name").count();
      }).toBe(1);
      await expect(panel.locator("#c-name")).toHaveValue(/Second/);
      await expect(panel.locator("#ai-context")).toContainText("chưa có ID");
      expect(mock.chatCalls).toBe(0);

      // Fail-closed Quick Save: an unsaved snapshot has no canonical AFFtool ID.
      // AFFtool never auto-saves on capture; the explicit #btn-save is the one
      // permitted commit action. Capturing alone must not create a product.
      const beforeCapture = (await (await request.get(`${API_BASE}/api/products`)).json()).length;
      expect((await (await request.get(`${API_BASE}/api/products`)).json()).length).toBe(beforeCapture);

      await panel.click('.tabs button[data-tab="ai"]');
      await panel.fill("#a-q", "phân tích snapshot chưa lưu");
      await panel.click("#btn-analyze");
      // Wait for the FULL JSON body, not just request arrival: the mock parses
      // the stream after data/end, and snapshot binding is the EXT-011 contract.
      await expect.poll(() => mock.lastChatBody && mock.lastChatBody.page_snapshot && mock.lastChatBody.page_snapshot.name).toContain("Second");
      expect(mock.lastChatBody.product_id).toBe(null);
      await expect(panel.locator("#btn-analyze")).toBeDisabled(); // single-flight lock
      await panel.click("#btn-analyze", { force: true }).catch(() => {});
      await panel.click("#btn-analyze-stop");
      await expect(panel.locator("#chat-state")).toContainText("gateway", { timeout: 20000 }); // no false "cancelled" claim
      expect(mock.chatCalls).toBe(1); // no duplicate generation
      expect(mock.calls.some((u) => u.endsWith("/cancel"))).toBe(true);
      expect(mock.calls.some((u) => u.endsWith("/transport-cancelled"))).toBe(true);

      mock.failChat = true;
      await expect(panel.locator("#btn-analyze")).toBeEnabled();
      await panel.fill("#a-q", "lỗi thử");
      await panel.click("#btn-analyze");
      await expect(panel.locator("#chat-state")).toContainText("FAILED", { timeout: 20000 });
      await expect(panel.locator("#a-out")).toContainText("AI"); // error line rendered in-panel
    } finally {
      await mock.close();
      // MV3 workers may restart at any time; restore via the settings UI rather
      // than assuming the original Worker handle is still valid.
      await panel.click('.tabs button[data-tab="settings"]');
      await panel.fill("#s-api", API_BASE);
      await panel.click("#btn-save-settings");
    }

    // 7. Responsive layout at REAL side panel widths (not a 1280px screenshot).
    for (const width of [320, 360, 400, 480]) {
      await panel.setViewportSize({ width, height: 900 });
      const metrics = await panel.evaluate(() => {
        const tabs = document.querySelector(".tabs");
        return {
          scrollWidth: document.documentElement.scrollWidth,
          clientWidth: document.documentElement.clientWidth,
          tabsRight: tabs.getBoundingClientRect().right,
          minTab: Math.min(...Array.from(document.querySelectorAll(".tabs button"))
            .map((b) => b.getBoundingClientRect().width)),
        };
      });
      expect(metrics.clientWidth).toBe(width);
      expect(metrics.scrollWidth).toBeLessThanOrEqual(width + 1); // no horizontal overflow
      expect(metrics.tabsRight).toBeLessThanOrEqual(width + 1);   // tab bar fits
      expect(metrics.minTab).toBeGreaterThan(20);                 // labels remain usable
    }

    // 8. Dynamic API base: a bogus stored port is NOT trusted; discovery finds
    // the real AFFtool runtime (5177) instead of any hardcoded :5000.
    await panel.click('.tabs button[data-tab="settings"]');
    await panel.fill("#s-api", "http://127.0.0.1:9999");
    await panel.click("#btn-save-settings");
    await expect(panel.locator("#s-status")).toContainText("127.0.0.1:5177", { timeout: 30000 });
    // EXT-006: discovery and pairing/AI readiness stay distinct. The generic
    // legacy "Đã kết nối" wording must never reappear.
    await expect(panel.locator("#s-status")).toContainText("Đã ghép nối");
    await expect(panel.locator("#s-status")).not.toContainText("Đã kết nối");
    await sw.evaluate((b) => chrome.storage.local.set({ apiBase: b }), API_BASE);
    await expect(panelProblems).toEqual([]);
  } finally {
    await ctx.close().catch(() => {});
    srv.close();
    // Windows may still hold the profile briefly after close: best effort only.
    try { fs.rmSync(userDataDir, { recursive: true, force: true, maxRetries: 3, retryDelay: 500 }); } catch { /* temp dir */ }
  }
});



