# TEST REPORT

**Date:** 2026-12-12 (Directive 012) · **Command:** `py -m pytest tests -q` · **Result:** **91 passed**

## Nhóm test mới (Directive 012)
- Financial reconciliation: refund không trừ vào đơn khác (A 500k + B refund 100k − 150k = 350k);
  hoàn một phần/điều chỉnh; NaN/Infinity/số âm bị loại.
- Financial Service dùng chung: `/profit` và Decision Engine cùng nguồn.
- Daily Action Center V3: task_key ổn định, trạng thái lưu DB, blocked chỉ được xuất hiện ở nhiệm vụ nghiên cứu.
- Trend: UNKNOWN khi thiếu snapshot, đúng khi đủ 2 snapshot trong khung.
- Reviews CSV import: dedupe + từ chối mock.
- Product Hunter: filter server-side, upsert, PATCH.

## Gemini live
`gemini-4-carbon` → HTTP 400; `claude-haiku-4-5` cùng request → 200. **BLOCKED**.

## Chưa test
- Browser E2E (chưa có công cụ điều khiển Chrome trong phiên này).
- Chrome Extension E2E thật – xem `docs/CHROME_EXTENSION_E2E.md`.
- Live acceptance Consumer/Content/Muse (phụ thuộc Gemini).

## Nhóm test mới (Directive 011)
- Scoring: NaN/Infinity, return_risk ngoài khoảng, high_opportunity cần dữ liệu thiết yếu, missing≠verified,
  promotion cần quyền.
- Settings: request lỗi giữ credential cũ; host chưa phê duyệt.
- Profit: state machine chống trùng (confirmed→paid), refund giảm net, cost buckets, reconciliation qua API.
- Product Hunter V2: filter server-side, upsert idempotent, PATCH không ghi đè bằng rỗng, trend thiếu snapshot.
- Operations: reviews (từ chối mock), affiliate links/campaign, content status machine,
  performance metrics, costs, commission transitions.
- Daily Action Center V2: loại sản phẩm bị chặn, đủ trường task.
- Migration: backup + ADD COLUMN, dữ liệu cũ giữ nguyên (kiểm tra trên `data/affiliate.db` thật).

## Gemini live
`gemini-4-carbon` → HTTP 400 (gateway). Cùng request với `claude-haiku-4-5` → 200. **BLOCKED**.

## Chưa test
- Chrome Extension trong trình duyệt thật.
- Live acceptance của Consumer/Content/Muse (phụ thuộc Gemini).

## Nhóm test mới (Directive 009)
Product Hunter (xếp hạng + compliance), snapshot/history, compare, action-center (không số liệu giả),
consumer/content/muse analysis (mock AI, lưu `ai_hypothesis`), decision (facts do code tính),
content drafts, settings đổi thông số → mất VERIFIED, settings từ chối host chưa phê duyệt.

## Live check (Gemini thật)
- Sản phẩm thật (nồi chiên): `/api/products/1/consumer` trả `ok=false`, `HTTP 400 invalid_request_error: bad request`
  từ gateway với `gemini-4-carbon` (đã thử nhiều max_tokens/độ dài prompt, cùng key và key Claude Code đều bị).
  `gemini-4-hydrogen` trả 429 rate_limit. Không có phản hồi nội dung → KHÔNG báo thành công.
- Trước đó (Directive 008) cùng model đã trả 200 hợp lệ → gateway không ổn định; không tự đổi model khi chưa xác minh.
- Đã sửa: khi provider thật lỗi, hệ thống KHÔNG còn âm thầm trả Mock như thành công.
- Consumer/Content/Muse/Decision đã kiểm thử end-to-end bằng Mock AI (parser JSON, persistence, provenance).

## Trước đó (Directive 008)
gemini-4-carbon + Bearer → VERIFIED; gemini-4-argon/3.8-flash → 403 model_not_allowed;
host allowlist, no-redirect, error redaction, empty content, invalid JSON...

## Chưa test
- Chrome Extension trong trình duyệt thật.
- Thu thập đủ 100 sản phẩm thật (hiện chưa có dữ liệu thị trường thật ngoài dữ liệu người dùng nhập).

## Live verification (với key của chủ dự án, không in key)
| Tổ hợp | Kết quả |
|---|---|
| gemini-4-carbon + Anthropic + Bearer | ✅ 200, text `AFFTOOL_CONNECTED`, usage ghi nhận |
| gemini-4-carbon + Anthropic + x-api-key | ✅ 200 |
| gemini-4-argon + Anthropic + Bearer | ❌ 403 `model_not_allowed` |
| gemini-3.8-flash + Anthropic + Bearer | ❌ 403 `model_not_allowed` |
| Product Analysis (sản phẩm thật) | ✅ trả lời theo dữ liệu, không mock |

## Nhóm test mới (Directive 008)
host allowlist, HTTPS bắt buộc, no-redirect, parse lỗi + redact secret, empty content, HTTP 200 chứa error object,
invalid JSON, valid Anthropic response, auth headers (Bearer vs x-api-key, có User-Agent).

## Nhóm test trước đó
scoring, profit (chống trùng hoa hồng), importer (dedupe + formula injection), local API (Host/Origin/CSRF),
DPAPI (roundtrip, từ chối plaintext), AI manager (cache TTL/LRU, circuit breaker, phân loại lỗi),
activation (thiếu key, thất bại không ghi đè, không báo mock), disconnect, default provider.

## Chưa test
- Chrome Extension trong trình duyệt thật.
- gemini-4-argon / gemini-3.8-flash (chưa được cấp quyền cho key hiện tại).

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
