// Playwright config for AFFtool UI E2E (Directive 017 Phase 10).
// The Flask app is started by the test harness as a webServer with a
// throwaway SQLite database so tests never touch real data.
const { defineConfig, devices } = require("@playwright/test");
const os = require("os");
const path = require("path");

const dbPath = path.join(os.tmpdir(), `afftool-e2e-${process.pid}.db`);
// 'py' is the Windows launcher; Linux CI has 'python' only.
const PY = process.env.AFFTOOL_PYTHON || (process.platform === "win32" ? "py" : "python");

module.exports = defineConfig({
  testDir: "./tests/e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:5177",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "core", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /(core|ai_composer_tools)\.spec\.js/ },
    { name: "extension", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /extension\.spec\.js/ },
    { name: "router", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /router\.spec\.js/ },
    { name: "watchlist", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /watchlist\.spec\.js/ },
    { name: "aicc", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /ai_connection_center\.spec\.js/ },
    { name: "aiworkspace", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /ai_workspace\.spec\.js/ },
    { name: "refoundation", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /product_refoundation\.spec\.js/ },
    { name: "navigation", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /ui_navigation_hotfix\.spec\.js/ },
    { name: "efficiency", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /ai_efficiency_acceptance\.spec\.js/ },
    { name: "d023", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /d023_adaptive_layout\.spec\.js/ },
    { name: "ux-ai-001", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /ux_ai_001_.*\.spec\.js/ },
    { name: "nav-fix", use: { ...devices["Desktop Chrome"], channel: "msedge" }, testMatch: /ux_(navigation_remediation|connection_manager|research_workflow|studio_workspace)\.spec\.js/ },
  ],
  webServer: {
    command: `${PY} tests/e2e/serve_e2e.py`,
    url: "http://127.0.0.1:5177/api/health",
    reuseExistingServer: false,
    timeout: 60_000,
    env: { AI_ALLOW_MOCK: "1", EXTENSION_TOKEN: "e2e-token", AFFTOOL_E2E_DB: dbPath,
           AFFTOOL_E2E_PORT: "5177" },
  },
});
