// P1 Database Performance probe: /api/products + /api/search latency and
// payload size at 100 / 1000 / 10000 generated products. Offline fixtures only,
// no AI calls and no paid APIs. Run against a throwaway local server:
//   py -m scripts.perf_fixture_server 5179   (or your own DB path)
//   BASE=http://127.0.0.1:5179 node scripts/perf_business_probe.js
const BASE = process.env.BASE || 'http://127.0.0.1:5179';

function pct(vals, p) {
  const a = [...vals].sort((x, y) => x - y);
  return a[Math.min(a.length - 1, Math.floor(a.length * p))];
}

async function timed(path) {
  const t0 = process.hrtime.bigint();
  const res = await fetch(BASE + path);
  const body = await res.arrayBuffer();
  const ms = Number(process.hrtime.bigint() - t0) / 1e6;
  if (!res.ok) throw new Error(`${path} -> HTTP ${res.status}`);
  return { ms, bytes: body.byteLength };
}

function stats(samples) {
  const ms = samples.map(s => s.ms);
  const bytes = samples.map(s => s.bytes);
  return { p50: Math.round(pct(ms, 0.5)), p95: Math.round(pct(ms, 0.95)),
           max: Math.round(Math.max(...ms)), payloadKB: Math.round(Math.max(...bytes) / 1024) };
}

(async () => {
  const first = await (await fetch(BASE + '/api/products?limit=1')).json();
  const count = first.total;
  const cases = [
    ['products (full)', '/api/products'],
    ['products page 50', '/api/products?limit=50&page=1'],
    ['products filter', '/api/products?q=ph%E1%BA%A9m&limit=50'],
    ['products sorted', '/api/products?sort=score&limit=50'],
    ['search q=pham', '/api/search?q=ph%E1%BA%A9m&limit=8'],
  ];
  const out = { products_in_db: count, base: BASE, endpoints: {} };
  for (const [name, path] of cases) {
    const samples = [];
    for (let i = 0; i < 6; i++) samples.push(await timed(path));  // first call warms
    out.endpoints[name] = stats(samples.slice(1));
  }
  // Approximate the OLD list payload (SELECT * + full profile per row) by
  // measuring one detail row and scaling it.
  if (count) {
    const detail = await timed('/api/products/1');
    out.estimated_full_profile_payloadKB = Math.round(detail.bytes * count / 1024);
  }
  console.log(JSON.stringify(out, null, 2));
})().catch(e => { console.error('PROBE_FAILED', e.message); process.exit(1); });
