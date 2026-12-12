// Node test for extension/background.js allowlist (Directive 017 Phase 3).
// Run: node tests/extension_background.test.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");

let listener = null;
let storage = { apiBase: "http://127.0.0.1:5000", token: "tok" };
let fetchCalls = [];
const sandbox = {
  console, setTimeout, clearTimeout, AbortController, URL, JSON, Promise,
  chrome: {
    sidePanel: { setPanelBehavior: async () => {}, open: async () => {} },
    storage: { local: { get: async (k) => { const o={}; for(const key of [].concat(k)) o[key]=storage[key]; return o; }, set: async (o) => { storage = {...storage, ...o}; } } },
    runtime: { onMessage: { addListener: (fn) => { listener = fn; } } },
  },
  fetch: async (url, opts) => { fetchCalls.push({url:String(url), opts}); return { ok:true, status:200, headers:{get:()=>"application/json"}, json: async()=>({ok:true}) }; },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname,"..","extension","background.js"),"utf8"), sandbox);

let failures=0;
function check(cond,label){ if(!cond) failures++; console.log(`${cond?"ok  ":"FAIL"} ${label}`); }
async function send(msg){ return new Promise(res=>{ listener(msg, {}, res); }); }

(async()=>{
  check(typeof listener==="function","listener registered");
  fetchCalls=[]; let r=await send({type:"API", path:"/api/health"});
  check(r.ok && fetchCalls.length===1,"GET /api/health allowed");
  fetchCalls=[]; r=await send({type:"API", path:"/api/ai/settings", opts:{method:"POST", body:{}}});
  check(r.status===403 && fetchCalls.length===0,"POST /api/ai/settings blocked (not allowlisted), no fetch");
  fetchCalls=[]; r=await send({type:"API", path:"/api/products/1/costs", opts:{method:"POST", body:{}}});
  check(r.status===403 && fetchCalls.length===0,"POST arbitrary product subroute blocked");
  fetchCalls=[]; r=await send({type:"API", path:"/api/extension/capture", opts:{method:"POST", body:{}}});
  check(r.ok && fetchCalls[0].opts.headers["X-Extension-Token"]==="tok","POST capture allowed with token header");
  storage.apiBase="https://evil.example.com"; fetchCalls=[];
  r=await send({type:"API", path:"/api/health"});
  check(!r.ok && fetchCalls.length===0,"non-loopback apiBase blocked");
  storage.apiBase="http://127.0.0.1:5000";
  fetchCalls=[]; r=await send({type:"API", path:"https://evil.example.com/api/health"});
  check(fetchCalls.length===0,"absolute evil URL path blocked by URL resolution");
  if(failures){ console.error(`${failures} failure(s)`); process.exit(1); }
  console.log("all extension background tests passed");
})();
