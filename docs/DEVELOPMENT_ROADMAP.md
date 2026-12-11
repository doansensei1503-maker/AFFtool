# DEVELOPMENT ROADMAP

## Đã xong (v0.1.0)
- [x] Phase 0 audit, Phase 1 API research (một phần), Phase 3 design docs.
- [x] Backend MVP: product DB, CSV import/export, scoring, profit, experiments, commission ledger.
- [x] AI Provider Manager (GenzShop adapter, Ollama adapter, mock) + budget/circuit breaker/cache.
- [x] Dashboard SPA (public/index.html).
- [x] Chrome Extension MV3 (popup, side panel, options, background).
- [x] 19 unit/API tests + smoke test live server.

## Tiếp theo (ưu tiên)
1. **P0** – Verify GenzShop live API (cần key mới + tài liệu) → update integration doc.
2. **P0** – Test Chrome Extension tay trong Chrome trên trang TikTok Shop/Shopee.
3. **P1** – Market research đợt 2 (10 ngành hàng chi tiết, competitor còn thiếu).
4. **P1** – Market/Product/Consumer Intelligence modules (Phase D).
5. **P1** – Content Intelligence + Muse Prompt Studio (Phase E).
6. **P1** – Backup/restore UI + license/activation (Phase H).
7. **P2** – E2E tests, packaging, user docs.

## Điều kiện chặn
- BLOCKED: live Gemini calls (thiếu key), Chrome extension manual test, Ollama (optional, chưa cài).
- OUT OF SCOPE: Muse API, TikTok Shop API, Shopee Affiliate API.
