# AI_HANDOVER

> Dành cho chuyên gia AI độc lập (ChatGPT, agent khác) đọc để hiểu toàn bộ dự án mà không cần giải thích lại.

## 1. Tổng quan
**AFFILIATE INTELLIGENCE & PROFIT SYSTEM** – sản phẩm local-first cho người làm affiliate,
thương hiệu **Món Đáng Mua**. Giúp chọn sản phẩm đáng bán, hiểu khách hàng, tính lợi nhuận,
theo dõi thử nghiệm và phân tích bằng AI.
Repo: https://github.com/doansensei1503-maker/AFFtool · Version 1.0.0-rc1

## 2. Mục tiêu kinh doanh
A. Affiliate marketing (ưu tiên): tìm sản phẩm, tạo nội dung, tối ưu click/đơn/hoa hồng thực nhận.
B. Thương mại hóa phần mềm (sau): license/subscription khi đã chứng minh giá trị.

## 3. Phạm vi
Product research, product intelligence, profit analytics, written content assistant,
Chrome companion. **Không** làm: video AI, avatar, clone video, bot spam, tương tác giả,
scraping trái điều khoản, tự đăng khi chưa có API chính thức.

## 4. Công nghệ
- Backend: Python 3.13 + Flask 3.1, SQLite.
- Frontend: HTML/CSS/vanilla JS SPA (`public/index.html`).
- Extension: Chrome Manifest V3, JavaScript thuần.
- AI: provider adapter – GenzShop Gemini gateway (Anthropic Messages protocol), Ollama local, Mock.
- Test: pytest (153 tests) + node (`tests/extension_common.test.js`, `extension_background.test.js`, `extension_adapters.test.js`) + Playwright E2E trên Chromium thật (`tests/e2e/core.spec.js`, `extension.spec.js`).

## 5. Cấu trúc mã nguồn
```
run.py                 entry point (loads .env, create_app)
app/__init__.py        Flask factory + REST API + static serving
app/db.py              SQLite helpers
app/schema.sql         DB schema
app/scoring.py         opportunity score, classification, compliance gate
app/profit.py          profit metrics, break-even
app/importer.py        CSV import/export, validation
app/ai/manager.py      AI providers + router/retry/breaker/cache/budget
public/index.html      dashboard SPA
extension/             MV3 popup, side panel, options, background, common.js
tests/test_core.py     unit + API tests
docs/                  research & design documents
```

## 6. Nghiên cứu đã hoàn thành
- Project audit (workspace trống, env Windows/Python/Node, Ollama chưa có).
- API feasibility sơ bộ (GenzShop gateway).
- Security audit repo (không có credential trong working tree/history).
- Market/consumer/competitor/platform/growth research: **đợt 1 có dẫn chứng** (Metric 2025, TikTok/Meta/YouTube docs, báo cáo affiliate VN); dữ liệu ngành chi tiết còn thiếu.
- Directive 004: Muse API OUT OF SCOPE; TikTok Shop/Shopee API ngoài phạm vi hiện tại.
- Directive 014: Muse đã bị LOẠI BỎ HOÀN TOÀN khỏi AFFtool (endpoint, prompt, UI, cost bucket mới).
- Directive 015: Master architecture → AI Affiliate Business Operating System (Command Center period
  filter + profit/hour, Viral Intelligence MVP, funnel diagnosis, AI Business Operator daily/weekly).
  Xem `docs/AFFTOOL_MASTER_ARCHITECTURE.md` và `docs/AFFTOOL_PHASE_REPORTS/`.

## 7. Tính năng đã hoàn thành
Product CRUD, CSV import/export, compare, watchlist; scoring + classification + compliance gate;
profit calculator; experiment tracker + commission ledger; AI assistant API + usage log;
dashboard; extension capture/analysis/pairing; 117 pytest + extension helper tests pass; smoke test live.

## 8. Đang phát triển
Không có hạng mục dở dang trong code – phase tiếp theo chưa bắt đầu.

## 9. Chưa bắt đầu
Content Intelligence nâng cao, TikTok/Shopee connectors, license/activation, backup UI,
market research thật, E2E tests, packaging.

## 10. API đang tích hợp (không credential)
| API | Trạng thái | Ghi chú |
|---|---|---|
| GenzShop Gemini gateway `/v1/messages` | Adapter xong, mock tested; live BLOCKED | Cần key mới |
| Ollama `/api/chat` | Optional adapter; chưa cài Ollama | Không bắt buộc |
| TikTok Shop Open API | OUT OF SCOPE (hiện tại) | Theo Directive 004 |
| Shopee Affiliate Open API | OUT OF SCOPE (hiện tại) | Theo Directive 004 |
| Muse API | REMOVED (Directive 014 – Muse không còn trong AFFtool) |

## 11. Chrome Extension
Manifest V3, unpacked. Đã code: popup, side panel, options, background, capture dữ liệu công khai,
pairing token, origin validation, timeout. **Chưa test tay trong Chrome.**

## 12. Kiểm thử thực tế
`py -m pytest tests -q` → **99 passed** (v0.5.2). Xem `docs/DIRECTIVE_013_TEST_REPORT.md`.

## 12g. Directive 013 (2026-12-12)
- P0 tài chính: NaN/Infinity bị chặn ở API; verified vs unreconciled; snapshot chi phí video; ledger theo id.
- Compliance cưỡng chế backend (Decision ghi đè AI, campaign 409).
- Reviews: privacy redaction, chỉ gửi AI khi có quyền.
- Action Center UI, Dashboard tài chính, Operations CRUD.
- Gemini vẫn **BLOCKED**. Báo cáo: `docs/DIRECTIVE_013_COMPLETION_REPORT.md`.

## 12f. Directive 012 (2026-12-12)
- Financial Service dùng chung `app/finance.py` (Profit, Dashboard, Action Center, Decision).
- Sửa lỗi refund bị trừ hai lần (A paid 500k + B refund 100k − cost 150k = 350k); hỗ trợ hoàn một phần/điều chỉnh; từ chối NaN/Infinity.
- Daily Action Center V3 (task lưu DB); Product Hunter UI đầy đủ; Operations + Reviews UI.
- Trend tính riêng từng khung 24h/7d/30d, thiếu dữ liệu → UNKNOWN.
- Gemini vẫn **BLOCKED**; báo cáo chẩn đoán không chứa secret: `docs/GEMINI_400_DIAGNOSTIC_REPORT.md`.

## 12e. Directive 011 (2026-12-12)
- P0: scoring (NaN/Infinity, return_risk, completeness/reliability), settings atomic validate,
  profit state machine + reconciliation, migration có backup.
- Product Hunter V2 (filters/upsert/PATCH/trend), Consumer Research (reviews), Affiliate Operations
  (links/campaigns/calendar/performance/costs), Daily Action Center V2.
- Gemini: **BLOCKED** – cùng request, `claude-haiku-4-5`→200 nhưng `gemini-4-carbon`→400 ⇒ lỗi gateway
  định tuyến model. Không đổi model, không retry 400.
- Kế hoạch & báo cáo: `docs/DIRECTIVE_011_EXECUTION_PLAN.md`, `docs/INDEPENDENT_AUDIT_RESPONSE.md`.

## 12d. Lưu ý vận hành AI
- Khi provider thật đã cấu hình mà lỗi, hệ thống báo lỗi thật; Mock chỉ dùng khi CHƯA có provider thật.
- Gateway GenzShop có thể đổi danh sách model/giới hạn; dùng "Làm mới danh sách Model" và `/api/ai/status`.
- `max_tokens` mặc định 1200 (cấu hình được).

## 12c. Intelligence Engine (Directive 009)
- `app/intelligence.py`: prompt builders + `analyze()` lưu `ai_analyses` với `data_status = ai_hypothesis`
  và evidence (dữ liệu sản phẩm đã gửi). Chỉ gửi trường liên quan (kiểm soát token).
- Endpoint: `/api/hunter`, `/api/products/:id/{consumer,content,muse,decision,analyses,history,snapshot,compare}`,
  `/api/content-drafts`, `/api/action-center`.
- UI: tab "Việc hôm nay" (Daily Action Center), "Product Hunter", panel AI Intelligence trên trang sản phẩm.
- Nguyên tắc: phép tính tài chính/điểm số do code; AI chỉ phân tích và giải thích; không coi AI là dữ liệu
  thị trường thời gian thực.

## 12b. Kích hoạt Gemini một bấm (Directive 005)
- Settings → "Cài đặt AI": dán key → "Kiểm tra kết nối & Kích hoạt AI".
- Backend `POST /api/ai/activate` gọi thử tối thiểu tới gateway thật; chỉ thành công mới lưu key (DPAPI),
  lưu cấu hình, đặt `genzshop` làm provider mặc định và khởi tạo lại manager (không cần restart).
- Thanh điều hướng hiển thị "● Gemini AI – Đã kết nối" khi `ai_active`.
- Mọi module AI dùng chung `AIProviderManager` (không hardcode key/model). Chrome Extension dùng chung
  Gemini qua backend, không lưu key.

## 13. Lỗi đã biết
Xem `docs/KNOWN_ISSUES.md` (thiếu key, thiếu API quyền, Ollama chưa cài, extension chưa test tay).

## 14. Rủi ro kỹ thuật
- Gateway GenzShop không tài liệu chính thức, có thể đổi protocol / giới hạn quota (429).
- Điều khoản reseller gateway có thể cấm chia sẻ lại API → cần BYOK hoặc nhà cung cấp khác.
- Scoring dùng trọng số khởi tạo chưa hiệu chỉnh bằng dữ liệu thật.
- 8 GB RAM: không thêm dependency nặng.

## 15. Giả định kinh doanh chưa kiểm chứng
- Affiliate khác sẵn sàng trả tiền cho tool.
- Local-first đủ hấp dẫn (không cần cloud).
- BYOK khả thi về điều khoản.

## 16. Quyết định kiến trúc & lý do
Xem `docs/DECISION_LOG.md`. Tóm tắt: Flask+SQLite (nhẹ), provider adapter (không khóa vendor),
scoring tính khi đọc (luôn mới), extension localhost-only (bảo mật), không tài liệu giả (trung thực).

## 17. Vấn đề cần chuyên gia AI phản biện
1. Trọng số scoring có hợp lý? Có nên dùng dữ liệu thật để hiệu chỉnh bằng regression?
2. Confidence = tổng trọng số có dữ liệu – có đủ chặt chẽ về mặt thống kê?
3. `sample_ok = orders ≥ 10` – ngưỡng có đủ để kết luận?
4. Kiến trúc local-first có mở rộng được sang multi-user SaaS?
5. Cách phân biệt commission forecast/pending/confirmed/paid đã đúng nghiệp vụ chưa?
6. Rủi ro pháp lý khi dùng dữ liệu từ gateway reseller AI?

## 18. Công việc ưu tiên tiếp theo
Xem `docs/NEXT_ACTIONS.md`: verify GenzShop key mới, test extension tay, Content Intelligence,
TikTok/Shopee adapters, backup/license, market research.
