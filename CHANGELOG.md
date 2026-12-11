# CHANGELOG

## [0.1.0] – 2026-12-11
### Added
- Khởi tạo dự án: Flask + SQLite local-first.
- Product database với provenance fields; CRUD, CSV import/export, compare, watchlist.
- Opportunity scoring (0–100) + classification + compliance gate; profit metrics + break-even.
- Experiment tracker + commission ledger (forecast/pending/confirmed/paid).
- AI Provider Manager: GenzShop (Anthropic protocol), Ollama, Mock; retry/backoff,
  circuit breaker, cache, daily budget cap, usage log.
- Dashboard SPA (`public/index.html`).
- Chrome Extension MV3: popup, side panel, options, capture, pairing token, origin validation.
- 19 unit/API tests; smoke test live server.
- Docs: audit, API research, feasibility matrix, PRD, architecture, schema, scoring.

### Security
- `.gitignore` bảo vệ `.env`, DB, cache, venv.
- Không credential trong code/history (đã audit).
