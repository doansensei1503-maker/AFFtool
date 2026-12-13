// Node test for extension platform adapters (Directive 017 Phase 3).
// Run: node tests/extension_adapters.test.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "..", "extension", "common.js"), "utf8");
const sandbox = {
  document: { addEventListener() {}, querySelector() { return null; } },
  chrome: { runtime: { sendMessage() {} }, storage: { local: { get: async () => ({}), set: async () => {} } },
            tabs: { query: async () => [] }, scripting: { executeScript: async () => [] } },
  URL, JSON, Promise, Math, Set, Number, String, Object, Array,
  console, setTimeout, clearTimeout,
};
vm.createContext(sandbox);
vm.runInContext(src, sandbox);
const C = sandbox.__afftoolCommon;
const A = C.platformAdapters;

let failures = 0;
function eq(actual, expected, label) {
  const ok = Object.is(actual, expected);
  if (!ok) failures++;
  console.log(`${ok ? "ok  " : "FAIL"} ${label}: ${JSON.stringify(actual)} (expected ${JSON.stringify(expected)})`);
}

// TikTok product id from path
eq(A.tiktok.productId("https://www.tiktok.com/shop/p/1729384756102938", null), "1729384756102938", "tiktok /p/<id>");
eq(A.tiktok.productId("https://www.tiktok.com/product/1729384756102938", null), "1729384756102938", "tiktok /product/<id>");
// Shopee: shopid.itemid form
eq(A.shopee.productId("https://shopee.vn/Noi-chien-khong-dau-i.123456.9876543210"), "123456.9876543210", "shopee -i.shop.item");
eq(A.shopee.productId("https://shopee.vn/category"), "", "shopee non-product -> empty not invented");
// Lazada: -i<item>-s<seller>
eq(A.lazada.productId("https://www.lazada.vn/products/noi-chien-i123456789-s9876543.html"), "123456789", "lazada -i<item>-s<seller>");
eq(A.lazada.productId("https://www.lazada.vn/catalog/"), "", "lazada non-product -> empty");
// Other: never guesses
eq(A.other.productId("https://example.com/x/123"), "", "other never invents id");

// DOM helpers with fake doc
function fakeDoc({ metaSel = {}, ld = null } = {}) {
  return {
    querySelector(sel) { return metaSel[sel] ? { getAttribute: () => metaSel[sel], textContent: metaSel[sel] } : null; },
    querySelectorAll(sel) {
      if (sel.includes("ld+json") && ld) return [{ textContent: JSON.stringify(ld) }];
      return [];
    },
  };
}
const ldDoc = fakeDoc({ ld: { "@type": "Product", sku: "SKU-1", offers: { price: "1299000" } } });
eq(C.readJsonLd(ldDoc).sku, "SKU-1", "JSON-LD product parsed");
eq(C.readJsonLd(null), null, "null doc never throws");
eq(A.lazada.price(ldDoc), "1299000", "lazada price from JSON-LD");
eq(A.other.seller(null), "", "missing doc -> empty, no throw");

if (failures) { console.error(`${failures} failure(s)`); process.exit(1); }
console.log("all extension adapter tests passed");
