# BROWSER E2E REPORT

**Trạng thái:** **BLOCKED**

## Lý do
Phiên làm việc không có môi trường điều khiển trình duyệt thật (Playwright/Chrome) để chạy E2E tự động.
Không giả lập kết quả nghiệm thu.

## Đã kiểm tra thay thế
- JavaScript: `node --check` trên toàn bộ script `public/index.html` → PASS (không lỗi cú pháp).
- API: Flask test client cho tất cả endpoint chính (products, hunter, trend, action-center, dashboard, profit,
  operations, reviews, performance, commissions) → 200/201/400/404/409 đúng.
- HTML được phục vụ: `GET /` → 200.

## Khi có môi trường, cần chạy
Dashboard · Product Hunter · Product Detail · Action Center · Profit · Finance Center ·
Operations · Performance Center · Reviews · AI Settings
– kiểm tra: không lỗi JS, không API 500, không nút hỏng, không dữ liệu giả, reload không mất trạng thái.

## Chrome Extension
Xem `docs/CHROME_EXTENSION_E2E.md` (checklist thủ công, trạng thái BLOCKED).
