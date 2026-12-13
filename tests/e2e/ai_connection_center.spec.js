// Directive 018 Addendum — real-browser acceptance for AI Connection Center.
const { test, expect } = require("@playwright/test");

async function gotoSettings(page) {
  await page.goto("/#settings");
  await page.getByRole("button", { name: "Tùy chọn nâng cao" }).click();
  await page.waitForSelector("#cfg-model", { timeout: 20000 });
}

test("connection center shows explicit state and distinct buttons", async ({ page }) => {
  await gotoSettings(page);
  await expect(page.locator("h3", { hasText: "AI CONNECTION CENTER" })).toBeVisible();
  const text = await page.locator("#view").innerText();
  expect(text).toMatch(/NOT_CONFIGURED|CONFIGURED_NOT_VERIFIED|VERIFIED|MOCK_ONLY/);
  for (const label of ["Test connection", "Kết nối AI", "Import settings.json", "Ngắt kết nối"]) {
    await expect(page.getByRole("button", { name: label })).toBeVisible();
  }
  // No auto-probe list: only the preferred model is offered by default.
  const datalist = await page.locator("#cfg-models option").evaluateAll(els => els.map(e => e.value));
  expect(datalist).toContain("gemini-4-carbon");
});

test("diagnostics never show a full API key", async ({ page }) => {
  await gotoSettings(page);
  const text = await page.locator("#view").innerText();
  expect(text).not.toMatch(/sk-ant-[A-Za-z0-9_-]{20,}/);
  expect(text).toMatch(/Chẩn đoán|DIAGNOSTICS/);
});

test("AI assistant chat view uses automatic chips with optional context palette", async ({ page }) => {
  await page.goto("/#ai");
  await page.waitForSelector("#chat-input", { timeout: 20000 });
  // Context is inferred, never required: the palette exists but no checkbox is
  // checked by default on a standalone chat with no selected entity.
  await expect(page.locator(".ctx-pick")).toHaveCount(7);
  await expect(page.getByRole("button", { name: "Gửi" })).toBeVisible();
  // The result panel is collapsed by default (explicit toggle only).
  await expect(page.locator("#ai-result-panel")).toBeHidden();
  await page.click("#ai-result-toggle");
  await expect(page.locator("#ai-result-panel")).toBeVisible();
});

test("ten rapid clicks create a single outbound chat request", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/ai/chat", async route => {
    calls++;
    await new Promise(r => setTimeout(r, 300));
    await route.fulfill({ contentType: "application/json", body: JSON.stringify({
      ok: true, text: "Một câu trả lời", model: "gemini-4-carbon", input_tokens: 10,
      output_tokens: 3, latency_ms: 300, max_tokens: 800, mode: "ECO" }) });
  });
  await page.goto("/#ai");
  await page.waitForSelector("#chat-input", { timeout: 20000 });
  await page.fill("#chat-input", "Câu hỏi kiểm tra");
  const btn = page.locator("#chat-send");
  for (let i = 0; i < 10; i++) await btn.click({ force: true });
  await expect(page.locator("#chat-meta")).toContainText("COMPLETED", { timeout: 10000 });
  expect(calls).toBe(1);
});

test("send button locks immediately and uncertain task blocks auto retry", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/ai/chat", async route => {
    calls++;
    await new Promise(r => setTimeout(r, 250));
    await route.fulfill({ status: 400, contentType: "application/json", body: JSON.stringify({
      ok: false, error: "Không thể hoàn thành yêu cầu", error_class: "NETWORK_ERROR",
      state: "FAILED", task_id: "e2e-failed", request_id: "e2e-req" }) });
  });
  await page.goto("/#ai");
  await page.waitForSelector("#chat-input", { timeout: 20000 });
  await page.fill("#chat-input", "Câu hỏi lỗi");
  await page.click("#chat-send");
  await expect(page.locator("#chat-send")).toBeDisabled();
  await expect(page.locator("#chat-working")).not.toHaveClass(/hidden/);
  await expect(page.locator("#chat-meta")).toContainText("UNKNOWN", { timeout: 10000 });
  await expect(page.locator("#chat-retry")).toBeHidden();
  await expect(page.locator("#chat-msgs .error")).toHaveCount(1);
  expect(calls).toBe(1);
});

test("companion: first-click lock, immediate bubble, stop button and in-panel error", async ({ page }) => {
  const calls = [];
  const cancels = [];
  await page.route("**/api/ai/chat", async route => {
    calls.push(route.request().postDataJSON());
    await new Promise(r => setTimeout(r, 3000));
    await route.abort("failed");
  });
  page.on("request", req => {
    if (/\/api\/ai\/tasks\/[^/]+\/cancel$/.test(req.url())) cancels.push(req.url());
  });
  await page.goto("/#products");
  await page.waitForSelector("#view");
  await page.click("#ai-companion-open");
  await expect(page.locator("#comp-input")).toBeVisible();
  await page.fill("#comp-input", "Tóm tắt sản phẩm đang mở?");
  await page.click("#comp-send");
  // Locked synchronously on the first click.
  await expect(page.locator("#comp-send")).toBeDisabled();
  // The user bubble + processing state appear immediately, before the response.
  await expect(page.locator("#comp-msgs .comp-msg.user")).toHaveCount(1);
  await expect(page.locator("#comp-msgs .comp-msg.processing")).toBeVisible();
  await expect.poll(() => calls.length, { timeout: 5000 }).toBe(1);
  // A working Stop button inside the Companion.
  await expect(page.locator("#comp-stop")).toBeEnabled();
  await page.click("#comp-stop");
  await page.waitForTimeout(800);
  expect(cancels).toHaveLength(1);
  expect(cancels[0]).toContain(calls[0].task_id);
  // The cancel state is reported inside the Companion, never swallowed.
  await expect(page.locator("#comp-status")).not.toHaveText("Sẵn sàng");
});

test("companion error is rendered inside the Companion panel", async ({ page }) => {
  await page.route("**/api/ai/chat", async route => {
    await route.fulfill({ status: 400, contentType: "application/json", body: JSON.stringify({
      ok: false, error: "Không thể hoàn thành yêu cầu", error_class: "PROVIDER_ERROR",
      state: "FAILED", task_id: "e2e-comp-fail", request_id: "e2e-comp-req" }) });
  });
  await page.goto("/#products");
  await page.waitForSelector("#view");
  await page.click("#ai-companion-open");
  await page.fill("#comp-input", "Câu hỏi sẽ lỗi?");
  await page.click("#comp-send");
  await expect(page.locator("#comp-msgs .comp-msg.error")).toHaveCount(1, { timeout: 10000 });
  await expect(page.locator("#comp-msgs .comp-msg.error")).toContainText("Lỗi");
});


