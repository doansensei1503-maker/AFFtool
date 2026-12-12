// Node test for extension/common.js pure helpers (no chrome APIs needed).
// Run: node tests/extension_common.test.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "..", "extension", "common.js"), "utf8");
const sandbox = {
  document: { addEventListener() {}, querySelector() { return null; } },
  chrome: { runtime: { sendMessage() {} }, storage: { local: { get: async () => ({}), set: async () => {} } } },
  URL,
};
vm.createContext(sandbox);
vm.runInContext(src + "\n;this.__parsePrice = parsePrice; this.__detectPlatform = detectPlatform;", sandbox);
const parsePrice = sandbox.__parsePrice;
const detectPlatform = sandbox.__detectPlatform;

let failures = 0;
function eq(actual, expected, label) {
  const ok = Object.is(actual, expected);
  if (!ok) failures++;
  console.log(`${ok ? "ok  " : "FAIL"} ${label}: ${JSON.stringify(actual)} (expected ${JSON.stringify(expected)})`);
}

// Vietnamese price formats - never a bare "strip all non-digits"
eq(parsePrice("1.299.000₫"), 1299000, "dot thousands");
eq(parsePrice("1,299,000"), 1299000, "comma thousands");
eq(parsePrice("1.299.000 - 1.499.000"), 1299000, "range takes first group correctly");
eq(parsePrice("129.9"), 129.9, "decimal dot");
eq(parsePrice("129,9"), 129.9, "decimal comma");
eq(parsePrice("99.000"), 99000, "three-digit group is thousands, not decimal");
eq(parsePrice("₫ 250.000"), 250000, "currency prefix");
eq(parsePrice(""), null, "empty -> null (unknown, not 0)");
eq(parsePrice("abc"), null, "no digits -> null");
eq(parsePrice("0"), null, "zero price -> null");

eq(detectPlatform("https://www.tiktok.com/x"), "tiktok", "tiktok");
eq(detectPlatform("https://shopee.vn/x"), "shopee", "shopee");
eq(detectPlatform("https://www.lazada.vn/x"), "lazada", "lazada");
eq(detectPlatform("https://example.com"), "other", "other");
eq(detectPlatform("not a url"), "other", "invalid url");

if (failures) { console.error(`${failures} failure(s)`); process.exit(1); }
console.log("all extension common tests passed");
