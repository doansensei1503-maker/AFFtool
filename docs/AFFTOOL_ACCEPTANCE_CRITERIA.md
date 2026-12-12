# AFFTOOL ACCEPTANCE CRITERIA

Kết quả phải kiểm chứng được. Không đánh dấu đạt khi chưa có bằng chứng.

| # | Năng lực | Tiêu chí đạt | Bằng chứng hiện tại |
|---|---|---|---|
| 1 | Nhập sản phẩm có nguồn | Tạo qua API/CSV có source + collected_at | unit test |
| 2 | Phân tích & chọn sản phẩm | Điểm giải thích được, confidence tách riêng | unit test |
| 3 | Nghiên cứu khách hàng | Phân biệt evidence level, redaction PII | unit test |
| 4 | Chiến lược nội dung | Sinh strategy + lưu draft | unit test (analysis mock) |
| 5 | Kịch bản & storyboard | Prompt yêu cầu storyboard/script | BLOCKED live (Gemini 400) |
| 6 | Quản lý sản xuất | 9 trạng thái content item | unit test |
| 7 | Lịch đăng | Danh sách + ngày đăng + trạng thái | unit test; grid view PENDING |
| 8 | Nhập số liệu video | Snapshot inherit, 0 ≠ missing | unit test |
| 9 | Click & đơn | experiments clicks/orders | unit test |
| 10 | Đối soát commission | verified/unreconciled tách, reconcile atomic | unit test |
| 11 | Tính lợi nhuận | 1 Financial Service, không double-count | unit test |
| 12 | Đề xuất tối ưu | Operator daily/weekly + diagnosis | unit test |
| 13 | Vòng thử nghiệm tiếp | Action Center tasks persist | unit test |

## Nghiệm thu kỹ thuật
- `py -m pytest tests -q` → 110 passed.
- `node --check` → PASS.
- Render 14 trang → PASS.
- Browser E2E → BLOCKED (không có môi trường trình duyệt) – không tuyên bố PASS.
