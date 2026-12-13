// Directive 017 Phase 10/11 — real-browser E2E acceptance (Chromium).
// Drives the actual SPA + API against a throwaway database.
const { test, expect } = require("@playwright/test");

async function gotoView(page, name) {
  await page.goto(`/#${name}`);
  await page.waitForSelector("#view .card, #view .grid, #view .row, #view .surface", { timeout: 20000 });
}

async function seedProduct(request, name, extra = {}) {
  const r = await request.post("/api/products", {
    data: { name, price: 1_000_000, commission_rate: 10, data_status: "real",
            permission_status: "granted", ...extra },
  });
  expect(r.ok()).toBeTruthy();
  const body = await r.json();
  expect(body.id).toBeTruthy();
  return body;
}

test("health endpoint reports writable DB and version", async ({ request }) => {
  const r = await request.get("/api/health");
  expect(r.ok()).toBeTruthy();
  const body = await r.json();
  expect(body.status).toBe("ok");
  expect(body.database.writable).toBe(true);
  expect(body.version).toBeTruthy();
  expect(body.runtime.platform).toBeTruthy();
});

test("full business flow: product -> campaign -> content -> commission -> finance", async ({ page, request }) => {
  const p = await seedProduct(request, "Nồi chiên E2E");
  const link = await (await request.post("/api/affiliate-links", {
    data: { url: "https://shopee.vn/x-i.1.2", product_id: p.id, platform: "shopee" } })).json();
  const camp = await (await request.post("/api/campaigns", {
    data: { name: "Camp E2E", product_id: p.id, affiliate_link_id: link.id } })).json();
  await request.post("/api/content-items", {
    data: { product_id: p.id, title: "Video E2E", platform: "tiktok", campaign_id: camp.id } });
  const exp = await (await request.post("/api/experiments", {
    data: { product_id: p.id, name: "Exp E2E", campaign_id: camp.id } })).json();
  expect(exp.id).toBeTruthy();
  await request.post(`/api/experiments/${exp.id}/commissions`, {
    data: { commission_id: "E2E-COMM-1", state: "confirmed", amount: 250_000 } });
  await request.post(`/api/products/${p.id}/costs`, {
    data: { bucket: "content_production", amount: 50_000, campaign_id: camp.id } });

  const fin = await (await request.get(`/api/products/${p.id}/profit`)).json();
  expect(fin.commission.net_confirmed).toBeCloseTo(250_000, 0);
  expect(fin.costs.total).toBeCloseTo(50_000, 0);
  expect(fin.profit_before_tax).toBeCloseTo(200_000, 0);

  // UI: product visible; finance renders real numbers.
  await gotoView(page, "products");
  await expect(page.locator("#view")).toContainText("Nồi chiên E2E");
  // Product Analyze carries the Product ID into the Companion context.
  await page.locator("tr", { hasText: "Nồi chiên E2E" }).locator("button:has-text('Phân tích')").click();
  await expect(page.locator("#ai-companion")).toBeVisible();
  await expect(page.locator("#comp-context")).toContainText(`Sản phẩm #${p.id}`);

  await gotoView(page, "operations");
  await page.selectOption("#fin-prod", String(p.id));
  await page.click("text=Xem lợi nhuận");
  await expect(page.locator("#fin-out")).toContainText("200", { timeout: 20000 });
});

test("position vs accrual separation survives confirmed -> paid", async ({ request }) => {
  const p = await seedProduct(request, "P-Flow");
  const exp = await (await request.post("/api/experiments", {
    data: { product_id: p.id, name: "Exp Flow" } })).json();
  await request.post(`/api/experiments/${exp.id}/commissions`, {
    data: { commission_id: "FLOW-1", state: "pending", amount: 100_000 } });
  await request.post(`/api/experiments/${exp.id}/commissions`, {
    data: { commission_id: "FLOW-1", state: "confirmed", amount: 100_000 } });
  await request.post(`/api/experiments/${exp.id}/commissions`, {
    data: { commission_id: "FLOW-1", state: "paid", amount: 100_000 } });
  const fin = await (await request.get(`/api/products/${p.id}/profit`)).json();
  // Money counted once: confirmed+paid is the same 100k, never 200k.
  expect(fin.commission.net_confirmed).toBeCloseTo(100_000, 0);
  expect(fin.commission.paid).toBeCloseTo(100_000, 0);
});

test("work log UI records a session and shows hours", async ({ page, request }) => {
  const p = await seedProduct(request, "P-WorkLog");
  await gotoView(page, "worklog");
  await expect(page.locator("#ws-act")).toBeVisible();
  await page.selectOption("#ws-prod", String(p.id));
  const now = new Date();
  const start = new Date(now.getTime() - 60 * 60 * 1000);
  const local = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString().slice(0, 16);
  await page.fill("#ws-start", local(start));
  await page.fill("#ws-end", local(now));
  await page.click("text=Lưu phiên");
  await expect(page.locator("#ws-out")).toContainText("Đã lưu", { timeout: 20000 });
  await expect(page.locator("#view")).toContainText("PHIÊN ĐÃ GHI");
});

test("content studio: checklist toggles and assets persist", async ({ page, request }) => {
  const p = await seedProduct(request, "P-Studio");
  const item = await (await request.post("/api/content-items", {
    data: { product_id: p.id, title: "Video Studio" } })).json();
  page.on("dialog", (d) => d.dismiss());
  await gotoView(page, "studio");
  await page.selectOption("#st-item", String(item.id));
  await page.click("text=Tải checklist");
  await expect(page.locator("#st-checklist")).toContainText("bước hoàn thành");
  await page.locator("#st-checklist input[type=checkbox]").first().check();
  await expect(page.locator("#st-checklist")).toContainText("1/", { timeout: 20000 });
  await page.fill("#st-asset-label", "Hook ref E2E");
  await page.click("text=+ Asset");
  await expect(page.locator("#st-assets")).toContainText("Hook ref E2E", { timeout: 20000 });
});

test("product Create Content prefills Content Studio with the product", async ({ page, request }) => {
  const p = await seedProduct(request, "P-Prefill");
  await gotoView(page, "products");
  await page.locator("tr", { hasText: "P-Prefill" }).locator("button:has-text('Tạo nội dung')").click();
  await expect(page.locator("#st-prod")).toHaveValue(String(p.id), { timeout: 20000 });
  await expect(page.locator("#st-title")).toHaveValue(/P-Prefill/);
});

test("operator decisions: done-without-measurement is flagged", async ({ page, request }) => {
  await gotoView(page, "operator");
  await expect(page.locator("#view")).toContainText("NHẬT KÝ QUYẾT ĐỊNH");
  const d = await (await request.post("/api/operator/decisions", {
    data: { action: "E2E decision", reason: "test" } })).json();
  await request.patch(`/api/operator/decisions/${d.id}`, { data: { status: "done" } });
  await page.reload();                       // same-hash goto does not re-render
  await expect(page.locator("#view")).toContainText("chưa đo kết quả", { timeout: 20000 });
  await request.patch(`/api/operator/decisions/${d.id}`, {
    data: { measured_result: "clicks +10%" } });
  await page.reload();
  await expect(page.locator("#view")).toContainText("clicks +10%", { timeout: 20000 });
});

test("profit scenario computes from explicit assumptions", async ({ page, request }) => {
  const p = await seedProduct(request, "P-Scenario");
  await gotoView(page, "products");
  await page.selectOption("#sc-prod", String(p.id));
  await page.fill("#sc-clicks", "1000");
  await page.fill("#sc-cvr", "2");
  await page.fill("#sc-refund", "10");
  await page.click("text=Tính");
  await expect(page.locator("#sc-out")).toContainText("ĐƠN DỰ KIẾN", { timeout: 20000 });
  await expect(page.locator("#sc-out")).toContainText("20");
});

test("security: non-JSON body on a state-changing endpoint is rejected", async ({ request }) => {
  const r = await request.post("/api/products", {
    headers: { "Content-Type": "text/plain" },
    data: '{"name":"evil"}',
  });
  expect(r.status()).toBe(415);
});

test("security: foreign Origin is rejected", async ({ request }) => {
  const r = await request.post("/api/products", {
    headers: { "Origin": "https://evil.example" },
    data: { name: "x" },
  });
  expect(r.status()).toBe(403);
});

test("product workspace: search, filter and detail tabs use existing APIs only", async ({ page, request }) => {
  await seedProduct(request, "P-Catalog Alpha", { platform: "shopee" });
  await seedProduct(request, "P-Catalog Beta", { platform: "tiktok" });
  await gotoView(page, "catalog");
  await expect(page.locator("#cat-body tr")).not.toHaveCount(0);
  const before = await page.locator("#cat-body tr").count();
  await page.fill("#cat-q", "P-Catalog Alpha");
  await expect(page.locator("#cat-body")).toContainText("P-Catalog Alpha");
  await expect(page.locator("#cat-body")).not.toContainText("P-Catalog Beta");
  await expect(page.locator("#cat-count")).toContainText("/ " + before);
  await page.fill("#cat-q", "");
  await page.selectOption("#cat-plat", "shopee");
  await expect(page.locator("#cat-body")).not.toContainText("P-Catalog Beta");
  await page.selectOption("#cat-plat", "");
  await page.locator("#cat-body tr", { hasText: "P-Catalog Alpha" }).locator("button:has-text('Xem')").click();
  await expect(page.locator("#detail-body")).toContainText("Nguồn dữ liệu");
  await page.click("#product-detail button:has-text('Tài chính')");
  await expect(page.locator("#detail-body")).toContainText("Lợi nhuận trước thuế");
  await page.click("#product-detail button:has-text('Review')");
  await expect(page.locator("#detail-body")).toContainText("TỔNG REVIEW");
});
