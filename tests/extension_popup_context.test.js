const fs = require("fs");
const path = require("path");
const html = fs.readFileSync(path.join(__dirname, "..", "extension", "popup.html"), "utf8");
let fail = 0;
const check = (c, m) => { if (!c) fail++; console.log(`${c ? "ok  " : "FAIL"} ${m}`); };
check(/id="p-link"[^>]*/.test(html) && /classList\.toggle\("hidden", !canLink\)/.test(html),
  "affiliate action hidden unless decideActions allows link");
check(/tab\.url !== ctx\.url/.test(html), "context revalidated at action execution");
check(/LINK_START/.test(html) && /LINK_STATUS/.test(html), "popup delegates affiliate work to durable background job");
check(/C\.decideActions/.test(html), "popup consumes shared context policy");
check(/C\.updateConnectionStatus/.test(html), "popup uses one authoritative Core connection state");
process.exit(fail ? 1 : 0);
