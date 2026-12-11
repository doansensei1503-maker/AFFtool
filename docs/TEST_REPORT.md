# TEST REPORT

**Date:** 2026-12-12 (Directive 005) · **Command:** `py -m pytest tests -q` · **Result:** **48 passed**

## Nhóm test mới (Directive 005)
| Test | Kết quả |
|---|---|
| activate thiếu key → 400 (config) | ✅ |
| activate thất bại (gateway không tới được) không ghi đè cấu hình, không lưu key | ✅ |
| activate không bao giờ báo thành công từ mock | ✅ |
| disconnect xóa key và bỏ provider mặc định | ✅ |
| default_provider được dùng khi không truyền prefer | ✅ |

Cùng với các nhóm trước: scoring, profit (chống trùng hoa hồng), importer (dedupe + formula injection),
local API (Host/Origin/CSRF), DPAPI (roundtrip, từ chối plaintext), AI manager (cache TTL/LRU,
circuit breaker theo provider, phân loại lỗi, chi phí UNKNOWN), API key không rò rỉ.

## Chưa test
- Nhánh kích hoạt live thật (cần key hợp lệ và chủ dự án bấm nút – chỉ khi đó mới gọi API trả phí).
- Chrome Extension trong trình duyệt thật.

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
| AI manager | fallback sang mock khi provider lỗi (mock flag) | ✅ |
| AI manager | cache hit | ✅ |
| AI manager | cache TTL hết hạn | ✅ |
| AI manager | cache LRU giới hạn kích thước | ✅ |
| AI manager | circuit breaker mở sau nhiều lỗi (theo provider) | ✅ |
| AI manager | phân loại lỗi (401/404/429/500/timeout) | ✅ |
| AI manager | chi phí UNKNOWN khi chưa có đơn giá | ✅ |
| AI manager | chi phí chính xác khi có đơn giá | ✅ |
| AI manager | usage lưu SQLite, unknown cost không bị tính vào budget | ✅ |
| API | health | ✅ |
| API | CRUD product | ✅ |
| API | import/export CSV | ✅ |
| API | extension capture yêu cầu token | ✅ |
| API | watchlist | ✅ |
| API | experiment metrics | ✅ |
| API | AI analyze (mock), mock không tính phí | ✅ |
| API | AI settings + status | ✅ |
| API | API key không bao giờ trả về frontend (masked) | ✅ |
| API | usage chi phí UNKNOWN hiển thị null | ✅ |

## Smoke test thực tế
- `/api/ai/status` → budget `{cost_budget:1.0, cost_known:false, request_limit:200}`.
- `/api/ai/analyze` → provider mock, `mock=true`.
- `/` dashboard → HTTP 200.

## Chưa test
- GenzShop live API (chưa có key hợp lệ mới; chỉ chạy khi chủ dự án bấm Test Connection).
- Ollama (chưa cài – tùy chọn).
- Chrome Extension trong trình duyệt thật.
- DPAPI trên máy này: logic chạy qua file fallback trong test; lưu thật cần test trên Windows session của người dùng.
