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
3. **P1** – Content Intelligence module (5 góc nội dung/sản phẩm, calendar).
4. **P1** – TikTok Shop / Shopee provider adapters (khi có quyền API + OAuth).
5. **P1** – Backup/restore UI + license/activation (Phase 6).
6. **P2** – Market research thật (Phase 2), consumer/competitor analysis.
7. **P2** – E2E tests, packaging, user docs.

## Điều kiện chặn
- BLOCKED: live Gemini calls (thiếu key), TikTok/Shopee API (thiếu quyền), Ollama local (chưa cài).
