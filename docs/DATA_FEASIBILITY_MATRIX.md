# DATA FEASIBILITY MATRIX

| Data need | Primary source | Access status | Fallback | Confidence |
|---|---|---|---|---|
| Product info | TikTok Shop / Shopee API | Unknown (needs approval) | CSV import, manual entry, extension capture | Medium |
| Commission | Affiliate API | Unknown | Manual entry | Medium |
| Orders / performance | Affiliate API reports | Unknown | CSV export from dashboards | Medium |
| Market trends | Gemini analysis + user-provided data | Needs key | Local heuristics | Low-Med |
| Review insights | User-pasted reviews / CSV | Available (manual) | — | High (real data) |
| Competitor info | Gemini + public research | Needs key | Manual notes | Low-Med |

**Rule:** every record carries `source`, `source_url`, `collected_at`, `data_status`
(`real`/`mock`/`manual`), `confidence`. Mock data is always flagged.
