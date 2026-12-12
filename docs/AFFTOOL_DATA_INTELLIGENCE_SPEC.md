# AFFTOOL DATA INTELLIGENCE SPEC

## Provenance (mọi entity quan trọng)
| Field | Meaning |
|---|---|
| `source` | csv / manual / extension / api |
| `source_url` / source identifier | Nguồn gốc |
| `collected_at` | Thời điểm thu thập |
| `data_status` | real / manual / mock / ai_hypothesis |
| `confidence` | 0..1, do code tính |
| `last_updated` | Lần cập nhật |

## Evidence levels (customer/content intelligence)
- **REAL EVIDENCE** – review/ngữ liệu thật có nguồn, quyền đã xác minh.
- **MANUAL INPUT** – người dùng tự nhập.
- **AI HYPOTHESIS** – suy luận của AI, lưu `ai_analyses.data_status='ai_hypothesis'` + `evidence` JSON.

Không bao giờ nâng AI hypothesis thành market data.

## Historical memory
- `product_history` – snapshot giá/doanh số (cho trend per-window).
- `commission_ledger` – append-only, mỗi trạng thái là một dòng (không UPDATE đè).
- `cost_audit` – before/after mỗi lần sửa/xóa chi phí.
- `ai_analyses` – lịch sử phân tích/quyết định (không bị ghi đè bởi kết luận mới).
- `action_tasks` – trạng thái công việc bền vững qua restart.

## Quy tắc biểu diễn
- Missing ≠ 0: field thiếu là NULL/UNKNOWN; explicit 0 là giá trị thật.
- Trend: UNKNOWN khi cửa sổ < 2 snapshot; không suy diễn từ lịch sử toàn thời gian.
- Snapshot `content_performance`: chỉ bản mới nhất mỗi video được cộng; field không gửi kế thừa.

## Entity relationships
`products 1-n experiments 1-n commission_ledger`
`products 1-n campaigns 1-n content_items 1-n content_performance`
`products 1-n cost_entries` (`campaign_id` optional)
`products 1-n viral_references`
