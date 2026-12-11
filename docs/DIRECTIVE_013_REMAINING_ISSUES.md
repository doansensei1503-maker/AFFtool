# DIRECTIVE 013 – REMAINING ISSUES

| # | Vấn đề | Trạng thái | Ghi chú |
|---|---|---|---|
| 1 | Gemini `gemini-4-carbon` HTTP 400 | BLOCKED | Lỗi phía gateway; không đổi model/key, không retry |
| 2 | Chrome Extension E2E thật | BLOCKED | Cần Chrome thật; checklist: `docs/CHROME_EXTENSION_E2E.md` |
| 3 | Browser E2E tự động (Playwright) | BLOCKED | Chưa có môi trường chạy |
| 4 | Performance Center UI riêng | DONE | Trang "Hiệu suất": nhập snapshot, hiển thị CTR/CVR/ROI/profit, lịch sử |
| 5 | Content Calendar dạng ngày/tuần/tháng | IN PROGRESS | Danh sách + trạng thái + ngày đăng đã có; view lịch chưa xong |
| 6 | Commission đối soát thủ công | DONE | `POST /api/commissions/reconcile` (ID do người dùng nhập, dòng cũ được giữ) |
| 7 | Xuất CSV báo cáo tài chính | DONE | `/api/finance/export.csv?kind=products\|campaigns\|summary` |
| 8 | Biểu đồ doanh thu/chi phí theo thời gian | NOT STARTED | Chờ dữ liệu thật + thư viện biểu đồ |
| 9 | 20–100 sản phẩm thật | NOT STARTED | Không tạo dữ liệu giả |
| 10 | Ẩn danh review hoàn toàn | KNOWN LIMIT | Regex chỉ che mẫu phổ biến, không bảo đảm |
| 11 | Nội dung Content Studio V2 / Muse V2 / Viral | OUT OF SCOPE | Directive 013 loại trừ |

## Cần quyết định nghiệp vụ
- Quy tắc gán `commission_id` cho dòng cũ khi đối soát thủ công (có cần trường lý do/người duyệt?).
- Quy đổi USD credit gateway → VND: chưa có tỷ giá xác minh nên KHÔNG tự quy đổi.
