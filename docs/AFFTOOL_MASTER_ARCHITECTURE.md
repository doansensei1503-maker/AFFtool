# AFFTOOL MASTER ARCHITECTURE

**Brand:** Món Đáng Mua · **Stack:** Flask + SQLite + vanilla JS (local-first, Windows-friendly)
**Business goal:** maximize verified net profit per working hour.

## Layers

```
public/index.html (SPA)  ->  Flask REST API (app/__init__.py)
                              ├── app/scoring.py      opportunity score / compliance gate
                              ├── app/finance.py      SINGLE source of money (product, campaign, portfolio)
                              ├── app/profit.py       ledger state machine, cost totals, metrics
                              ├── app/operator.py     AI Business Operator (code-first facts)
                              ├── app/intelligence.py AI analysis (Gemini), ai_hypothesis only
                              ├── app/privacy.py      review redaction
                              ├── app/validation.py   finite/non-negative money parsing
                              ├── app/importer.py     CSV import
                              ├── app/ai/manager.py   provider routing, budget, circuit breaker
                              └── app/db.py + schema.sql  SQLite, additive migrations + backup
```

## Modules (Directive 015)

| # | Module | Backend | Notes |
|---|---|---|---|
| 1 | Business Command Center | `/api/dashboard?period=` | Counts, finance, profit/hour, period filter |
| 2 | Product Intelligence | `/api/hunter`, `/api/products/*` | Score + confidence separated, explainable |
| 3 | Customer Intelligence | `/api/products/<id>/reviews*` | Evidence levels, privacy redaction |
| 4 | Content Production | `/api/products/<id>/content`, content-drafts | Strategy → drafts |
| 5 | Viral Intelligence | `/api/viral-references*` | Observed (code) vs hypotheses (AI) |
| 6 | Affiliate Operations | links, campaigns, content-items | Calendar by status + date |
| 7 | Performance Intelligence | `/api/content-items/<id>/metrics`, `/diagnosis` | Funnel diagnosis, missing vs 0 |
| 8 | Financial Intelligence | `/api/finance/*`, `/api/commissions*` | Verified vs unreconciled, campaign attribution |
| 9 | AI Business Operator | `/api/operator/daily`, `/weekly` | Code facts, optional AI explanation |

## Invariants
1. All money math in Python (`finance.py`, `profit.py`), never in an AI prompt.
2. AI output is `ai_hypothesis`, stored with evidence; never market data.
3. Missing data is NULL/UNKNOWN - never coerced to 0.
4. Verified revenue only from the identified ledger; unreconciled is reported separately.
5. Compliance is enforced in backend code, not by trusting the model.
