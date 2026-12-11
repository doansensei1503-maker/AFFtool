# PROJECT STATUS

Legend: NOT STARTED · IN PROGRESS · IMPLEMENTED · TESTED · BLOCKED

| Module | Trạng thái | File | Hoàn thành | Test | Lỗi | Tiếp theo |
|---|---|---|---|---|---|---|
| Database layer | TESTED | `app/db.py`, `app/schema.sql` | 100% | API tests | – | Migration khi đổi schema |
| Product CRUD | TESTED | `app/__init__.py` | 100% | 2 API tests | – | Auth cho multi-user sau |
| CSV Import/Export | TESTED | `app/importer.py` | 100% | importer + API tests | – | Dedupe theo product_id |
| Product Scoring | TESTED | `app/scoring.py` | 100% | 4 unit tests | Trọng số chưa hiệu chỉnh | Hiệu chỉnh bằng dữ liệu thật |
| Compliance Gate | IMPLEMENTED | `app/scoring.py` | 80% | Gián tiếp | Rule còn đơn giản | Bổ sung rule pháp lý |
| Profit Metrics | TESTED | `app/profit.py` | 100% | 3 unit tests | – | Thêm ROI theo kênh |
| Experiment Tracker | TESTED | `app/__init__.py` | 100% | 1 API test | – | UI biểu đồ |
| Commission Ledger | IMPLEMENTED | `app/schema.sql` | 70% | Gián tiếp | Chưa có UI nhập ledger | UI + test riêng |
| AI Provider Manager | TESTED (mock) | `app/ai/manager.py` | 85% | 2 unit tests | Live GenzShop chưa verify | Verify key mới |
| GenzShop Gemini Provider | BLOCKED | `app/ai/manager.py` | 70% | Mock only | Cần key hợp lệ mới | Live test |
| Ollama Provider | BLOCKED | `app/ai/manager.py` | 70% | Không | Ollama chưa cài | Cài + test |
| Dashboard SPA | IMPLEMENTED | `public/index.html` | 90% | Smoke | Chưa test UI tay | UI test |
| Chrome Extension | IMPLEMENTED | `extension/` | 85% | Chưa test tay | Chưa test trong Chrome | Test thủ công |
| Extension pairing/auth | TESTED | `app/__init__.py`, `extension/background.js` | 100% | 1 API test | – | – |
| TikTok Shop Connector | NOT STARTED | – | 0% | – | Cần quyền API | Adapter khi có quyền |
| Shopee Connector | NOT STARTED | – | 0% | – | Cần quyền API | Adapter khi có quyền |
| Content Intelligence | NOT STARTED | – | 0% | – | – | Module 5 góc nội dung |
| Market Research | NOT STARTED | `docs/MARKET_RESEARCH.md` | 0% | – | Thiếu dữ liệu | Khi có dữ liệu hợp lệ |
| License/Activation | NOT STARTED | – | 0% | – | – | Phase 6 |
| Backup/Restore UI | NOT STARTED | – | 0% | – | Copy file thủ công hiện được | UI đơn giản |
| E2E Tests | NOT STARTED | – | 0% | – | – | Sau khi extension test |
