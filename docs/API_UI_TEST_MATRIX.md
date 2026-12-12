# API / UI TEST MATRIX (Directive 016)

Levels: **U** = unit, **I** = API integration (Flask test client), **B** = browser E2E, **X** = extension E2E.
B and X are **NOT TESTED** in this environment (no browser) – never reported as PASS.

| Area | Endpoint group | U | I | B | X |
|---|---|---|---|---|---|
| Products | `/api/products*` | ✅ | ✅ | ⛔ | – |
| Hunter | `/api/hunter` | ✅ | ✅ | ⛔ | – |
| Reviews | `/api/products/<id>/reviews*` | ✅ | ✅ | ⛔ | – |
| Content | `/api/products/<id>/content`, `/content-drafts*` | ✅ | ✅ | ⛔ | – |
| Content versions | `/api/content-drafts/<id>/versions*`, `/api/content-versions/<id>` | – | ✅ | ⛔ | – |
| Calendar | `/api/calendar`, `/api/content-items*` | ✅ | ✅ | ⛔ | – |
| Campaigns / links | `/api/campaigns*`, `/api/affiliate-links*` | – | ✅ | ⛔ | – |
| Performance | `/api/content-items/<id>/{performance,metrics,diagnosis}` | ✅ | ✅ | ⛔ | – |
| Finance | `/api/{finance/export.csv,products/<id>/profit,commissions*}` | ✅ | ✅ | ⛔ | – |
| Costs | `/api/{products/<id>/costs,costs/<id>,costs/<id>/audit}` | – | ✅ | ⛔ | – |
| Work sessions | `/api/work-sessions*` | – | ✅ | ⛔ | – |
| Viral | `/api/viral-references*` | – | ✅ | ⛔ | – |
| Action Center | `/api/action-center*` | – | ✅ | ⛔ | – |
| Operator | `/api/operator/{daily,weekly}` | – | ✅ | ⛔ | – |
| Decision | `/api/products/<id>/decision` | – | ✅ | ⛔ | – |
| AI | `/api/ai/*` | ✅ | ✅ (mock) | ⛔ | – |
| Health/pairing | `/api/health`, `/api/extension/{pair,pairing-status,revoke,capture}` | – | ✅ | ⛔ | ⛔ |
| Extension helpers | `parsePrice`, `detectPlatform` | ✅ node | – | – | ⛔ |

Notes:
- "✅ I" means exercised through the Flask test client against a real SQLite database.
- AI tests use a mock provider; that is **not** Gemini Live.
- Browser/E2E columns require a real browser and are blocked here.
