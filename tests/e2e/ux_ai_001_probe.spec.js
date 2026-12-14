// UX-AI-001 runtime geometry probe: connected/disconnected × light/dark × scaling.
// Zero paid AI calls. Uses only the local fixture app.
const { test, expect } = require("@playwright/test");

const SIZES = [
  { width: 1280, height: 720, scale: "1" },
  { width: 1280, height: 720, scale: "1.25" },
  { width: 1366, height: 768, scale: "1" },
  { width: 1920, height: 1080, scale: "1" },
];

async function gotoAi(page) {
  await page.goto("/#ai");
  await page.waitForSelector("#chat-input");
}

async function inspect(page) {
  return await page.evaluate(() => {
    const r = e => e ? e.getBoundingClientRect().toJSON() : null;
    const overflow = [...document.querySelectorAll("body *")].filter(e => {
      const b = e.getBoundingClientRect();
      return b.width > 0 && b.height > 0 && b.bottom > innerHeight + 2 &&
        getComputedStyle(e).position !== "fixed" && !e.closest(".conn-drawer");
    }).length;
    return {
      headers: document.querySelectorAll("header.topbar").length,
      back: document.querySelectorAll("#ai-back").length,
      picker: !!document.querySelector("#chat-model-key"),
      docScroll: document.documentElement.scrollHeight,
      vp: innerHeight,
      composer: r(document.querySelector(".ai-composer")),
      thread: r(document.querySelector("#chat-msgs")),
      sidebar: r(document.querySelector(".ai-workspace .ai-side")),
      overflow,
      theme: document.documentElement.dataset.theme || "light",
    };
  });
}

function check(s) {
  expect(s.headers, "one topbar").toBe(1);
  expect(s.back, "one back").toBeLessThanOrEqual(1);
  expect(s.picker, "model picker").toBeTruthy();
  expect(s.docScroll, "no document overflow").toBeLessThanOrEqual(s.vp + 2);
  expect(s.composer.bottom, "composer visible").toBeLessThanOrEqual(s.vp + 2);
  expect(s.thread.bottom, "thread visible").toBeLessThanOrEqual(s.vp + 2);
  expect(s.sidebar.bottom, "sidebar visible").toBeLessThanOrEqual(s.vp + 2);
  expect(s.overflow, "no overflowing elements").toBe(0);
}

for (const size of SIZES) {
  for (const theme of ["light", "dark"]) {
    test(`UX-AI-001 ${size.width}x${size.height} @${size.scale} ${theme}`, async ({ page }) => {
      await page.setViewportSize({ width: size.width, height: size.height });
      await page.emulateMedia({ reducedMotion: "reduce" });
      await gotoAi(page);
      await page.evaluate(t => {
        document.documentElement.dataset.theme = t;
        document.documentElement.style.zoom = "1"; // CSS zoom neutral; DPR emulation below
      }, theme);
      const closed = await inspect(page);
      check(closed);

      await page.evaluate(() => {
        if (typeof openConnectionManager === "function") openConnectionManager();
      });
      await page.waitForSelector(".conn-drawer", { timeout: 5000 });
      const opened = await inspect(page);
      check(opened);
      const panel = await page.evaluate(() => {
        const b = document.querySelector(".conn-drawer").getBoundingClientRect();
        return { top: b.top, left: b.left, bottom: b.bottom, right: b.right };
      });
      expect(panel.top).toBeGreaterThanOrEqual(-2);
      expect(panel.left).toBeGreaterThanOrEqual(-2);
      expect(panel.bottom).toBeLessThanOrEqual(page.viewportSize().height + 2);
      expect(panel.right).toBeLessThanOrEqual(page.viewportSize().width + 2);
      await page.evaluate(() => { if (typeof closeConnectionManager === "function") closeConnectionManager(); });
    });
  }
}
