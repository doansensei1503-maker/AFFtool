# EXTENSION INSTALL GUIDE (Chrome/Edge, Manifest V3)

## Cài đặt (unpacked)
1. Khởi động AFFtool (`scripts\start_afftool.bat`).
2. Mở `chrome://extensions` → bật **Developer mode**.
3. **Load unpacked** → chọn thư mục `extension\` của repo.
   (Hoặc giải nén `extension.zip` rồi chọn thư mục đó.)
4. Ghim icon "Món Đáng Mua – Affiliate Companion".

## Ghép nối (pairing)
1. Mở popup extension.
2. Mục **4. KẾT NỐI LOCAL**: API Base mặc định `http://127.0.0.1:5000`.
3. Bấm **Lấy token từ app** → token được lấy từ AFFtool và lưu vào `chrome.storage.local`.
4. Trạng thái hiển thị "● Đã kết nối · v…".
- Token được lưu bền vững ở phía app (SQLite cục bộ) nên khởi động lại app **không mất kết nối**.
- Thu hồi/đổi token: `POST /api/extension/revoke` trong app (mọi extension cũ bị ngắt).

## Sử dụng
1. Mở trang sản phẩm công khai (TikTok Shop / Shopee / Lazada…).
2. Popup → **Đọc trang hiện tại** → xem preview (giá đọc được hiển thị để xác nhận).
3. Sửa nếu cần → **Lưu vào ứng dụng** (chống trùng: cùng platform + product_id hoặc URL).
4. **Phân tích AI** và **Sản phẩm gần đây** dùng cùng token.

## Bảo mật
- Chỉ đọc dữ liệu công khai của tab đang mở; không cookie, token đăng nhập, mật khẩu.
- Không vượt captcha/anti-bot, không tự đăng bài, không gửi dữ liệu ra dịch vụ ngoài.
- Mọi dữ liệu trang được hiển thị bằng `textContent` (chống XSS).

## Known limits
- Adapter hiện dùng metadata chuẩn (og/meta/itemprop) + selector giá chung; trang đổi cấu trúc có thể không đọc được → nhập tay.
- Side panel chỉ hữu ích khi có thao tác mở rõ ràng; popup là luồng chính.

## E2E status
- Kiểm thử tự động extension helper: `node tests/extension_common.test.js` (PASS).
- Chrome extension E2E thật (Playwright + Chromium): **NOT TESTED** – môi trường này không có trình duyệt.
