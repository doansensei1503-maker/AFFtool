# TEST REPORT

**Date:** 2026-12-11 · **Command:** `py -m pytest tests -q` · **Result:** **19 passed**

## Phạm vi test (`tests/test_core.py`)
| Nhóm | Test | Kết quả |
|---|---|---|
| Scoring | empty product → score None | ✅ |
| Scoring | full product → 0..100, confidence 1.0 | ✅ |
| Scoring | thiếu dữ liệu → confidence thấp | ✅ |
| Scoring | classify thresholds + insufficient_data | ✅ |
| Profit | CVR/EPC/profit-per-hour | ✅ |
| Profit | không có click | ✅ |
| Profit | break-even | ✅ |
| Importer | thiếu name → lỗi | ✅ |
| Importer | ép kiểu số + data_status | ✅ |
| Importer | CSV có dòng lỗi | ✅ |
| AI manager | fallback sang mock khi provider lỗi | ✅ |
| AI manager | cache response | ✅ |
| API | health | ✅ |
| API | CRUD product | ✅ |
| API | import/export CSV | ✅ |
| API | extension capture yêu cầu token | ✅ |
| API | watchlist | ✅ |
| API | experiment metrics | ✅ |
| API | AI analyze (mock) | ✅ |

## Smoke test thực tế (live server)
- `/api/health` → 200
- Tạo sản phẩm → điểm 65.7, confidence 0.95, classification `test_required`
- Watchlist thêm thành công; experiment metrics CVR 4%, `sample_ok=true`; AI analyze mock ghi usage.

## Chưa test
- Chrome Extension trong trình duyệt thật (cần môi trường có Chrome, thao tác tay).
- GenzShop live API (chưa có key hợp lệ mới).
- Ollama fallback thật (Ollama chưa cài).
- TikTok Shop / Shopee connectors (chưa có quyền API).
