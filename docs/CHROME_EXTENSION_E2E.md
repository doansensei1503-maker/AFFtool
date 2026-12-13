# CHROME EXTENSION E2E – HƯỚNG DẪN KIỂM THỬ

## Trạng thái
**AUTOMATED E2E: PASS** – `tests/e2e/extension.spec.js` chạy extension unpacked thật
trong Microsoft Edge (Chromium) qua Playwright, với AFFtool chạy ở `127.0.0.1:5177`.

Những gì E2E đã kiểm chứng thật:
- MV3 CSP: không có inline `<script>`, không có `on*=` trong `sidepanel.html`,
  `popup.html`, `options.html`; manifest không thêm/nới `content_security_policy`;
  không có CSP violation hay page error khi mở popup/options/sidepanel.
- Pairing thật: `apiBase` lấy từ `chrome.storage.local` (không còn mặc định `:5000`).
- Capture tab được phép → lưu sản phẩm thật qua `/api/extension/capture` → hiển thị ID thật.
- So sánh nhiều tab: người dùng chọn tab, adapter từng tab, bảng cấu trúc + số học local.
- Chat Core: single-flight, Stop gọi `/cancel` + `/transport-cancelled` thật, không gửi lại,
  trạng thái UNKNOWN thay vì tuyên bố gateway đã hủy; lỗi hiển thị trong panel.
- Layout side panel ở 320 / 360 / 400 / 480 px: không tràn ngang, tab bar vừa.
- Dò API base: base sai `:9999` không được tin, extension tự tìm runtime thật `:5177`.

Lệnh:
```
npx playwright test --project=extension
```

## Còn lại (kiểm thử tay, chưa tuyên bố đạt)
Các bước dưới đây cần trang thật (TikTok Shop/Shopee/Lazada) và dữ liệu thật:
1. Mở trang sản phẩm thật → side panel → *Đọc trang hiện tại* → kiểm tra tên/giá/ID.
2. Trang chặn script → kỳ vọng thông báo quyền rõ ràng, không tự đọc.
3. So sánh 2-3 tab sản phẩm thật → đối chiếu giá/hoa hồng/rating với trang.
4. Chat với AI thật (không mock) → kiểm tra lưu kết quả trong tab AI của AFFtool.
5. Tắt app → kỳ vọng trạng thái offline rõ ràng, không treo.

## Điều kiện
- Chrome (hoặc Edge/Chromium) trên máy có AFFtool.
- Chạy ứng dụng: `py run.py` → `http://127.0.0.1:5000` (hoặc EXE ở `:5010`).

## Bảo mật đã đảm bảo trong thiết kế
- Không lưu API key AI trong extension; chỉ pairing token ngắn hạn.
- Không đọc cookie/mật khẩu/access token nền tảng.
- Không vượt cơ chế chống bot; chỉ đọc dữ liệu công khai khi người dùng chủ động.
- Proxy background chỉ cho phép endpoint loopback trong allowlist.
