// Scale benchmark probe: endpoints + query count + process CPU/RAM.
// BASE=http://127.0.0.1:5183 node scripts/perf_scale_probe.js 100
const fs = require('fs');
const cp = require('child_process');
const BASE = process.env.BASE || 'http://127.0.0.1:5183';
const LABEL = process.argv[2] || 'fixture';

function pct(vals, p) {
  const a = [...vals].sort((x, y) => x - y);
  return a[Math.min(a.length - 1, Math.floor(a.length * p))];
}
async function timed(path) {
  const t0 = process.hrtime.bigint();
  const res = await fetch(BASE + path);
  const body = await res.arrayBuffer();
  const ms = Number(process.hrtime.bigint() - t0) / 1e6;
  if (!res.ok) throw new Error(`${path} -> ${res.status}`);
  return { ms, bytes: body.byteLength };
}
function stats(samples) {
  const ms = samples.map(s => s.ms);
  return {
    p50: Math.round(pct(ms, 0.5)), p95: Math.round(pct(ms, 0.95)),
    max: Math.round(Math.max(...ms)),
    payloadKB: Math.round(Math.max(...samples.map(s => s.bytes)) / 1024),
  };
}
function processSample() {
  const lines = cp.execSync('powershell -NoProfile -Command "Get-Process python | Sort-Object WorkingSet64 -Descending | Select-Object -First 1 -ExpandProperty WorkingSet64"', { encoding: 'utf8' }).trim().split(/\r?\n/);
  return Number(lines[lines.length - 1] || 0) / 1048576;
}

(async () => {
  const out = { label: LABEL, base: BASE, endpoints: {} };
  const cases = [
    ['dashboard', '/api/dashboard?period=week'],
    ['products-list', '/api/products?limit=50&page=1'],
    ['products-filter', '/api/products?category=gia%20d%E1%BB%A5ng&limit=50'],
    ['search', '/api/products?q=n%E1%BB%93%20chi%C3%AAn&limit=8'],
    ['compare', '/api/products/compare?ids=1,2,3,4,5'],
    ['research-workflow', '/api/research/local-report?goal=n%E1%BB%93%20chi%C3%AAn%20d%C6%B0%E1%BB%9Bi%20500k'],
    ['report-open', '/api/dashboard?period=week'],
  ];
  const ramBefore = processSample();
  for (const [name, path] of cases) {
    const samples = [];
    for (let i = 0; i < 6; i++) {
      try { samples.push(await timed(path)); }
      catch (e) { out.endpoints[name] = { error: e.message }; break; }
    }
    if (samples.length === 6) out.endpoints[name] = stats(samples.slice(1));
  }
  out.ramBeforeMB = Math.round(ramBefore);
  out.ramAfterMB = Math.round(processSample());
  console.log(JSON.stringify(out, null, 2));
})().catch(e => { console.error('PROBE_FAILED', e.message); process.exit(1); });




