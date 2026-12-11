# MUSE REMOVAL AUDIT (Directive 014)

Chủ dự án quyết định loại bỏ hoàn toàn Muse khỏi AFFtool. Tài liệu này ghi nhận mọi thay đổi.

## Đã xóa khỏi chức năng đang hoạt động

| Hạng mục | File | Xử lý |
|---|---|---|
| `POST /api/products/<id>/muse` | `app/__init__.py` | Xóa endpoint (giờ 404) |
| `muse_prompt()` | `app/intelligence.py` | Xóa hàm |
| Nút "Tạo Muse Prompt" | `public/index.html` | Xóa |
| Nút "Sao chép Muse Prompt" + `copyMuse()` + `_lastMuse` | `public/index.html` | Xóa |
| Bucket chi phí `muse` | `app/profit.py` `COST_BUCKETS` | Xóa (API trả 400 nếu gửi `muse`) |
| `cost_muse` trong Performance UI | `public/index.html` | Xóa khỏi form và bảng |
| `cost_muse` trong Financial Service | `app/finance.py` | Không còn cộng vào chi phí |
| Test Muse | `tests/test_core.py` | Thay bằng `test_muse_endpoint_removed` |

## Dữ liệu lịch sử (KHÔNG xóa)

Data-migration idempotent trong `app/db.py` (`DATA_MIGRATIONS`), chạy SAU backup và ghi marker vào `settings`:

1. `UPDATE cost_entries SET bucket='content_production' WHERE bucket='muse'`
2. `UPDATE content_performance SET cost_production=cost_production+cost_muse, cost_muse=0 WHERE cost_muse!=0`

**Tổng chi phí trước và sau migration không đổi** – kiểm chứng bằng
`test_muse_costs_are_migrated_without_changing_totals` (700 manual + 300 video = 1000 → content_production 1000).

Cột `content_performance.cost_muse` vẫn tồn tại trong schema (SQLite không drop cột dễ dàng và việc xóa sẽ làm
mất dữ liệu cũ) nhưng được đánh dấu LEGACY và luôn bằng 0 sau migration. Không có nghiệp vụ mới nào dùng nó.

## Có thể còn trong tài liệu lịch sử

Các tham chiếu Muse còn lại nằm trong tài liệu lịch sử quyết định (`CHANGELOG.md` mục cũ,
`docs/MUSE_API_INTEGRATION.md`, `docs/DIRECTIVE_011_EXECUTION_PLAN.md`, `docs/TEST_REPORT.md`...).
Đây là bản ghi lịch sử phát triển, không còn chức năng hoạt động – được giữ theo yêu cầu "không xóa lịch sử".

## Kết luận kiểm tra

Không còn: Muse API request, Muse UI, Muse endpoint, Muse Prompt Studio, Muse business logic,
Muse cost bucket trong nghiệp vụ mới.
