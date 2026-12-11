# CHROME EXTENSION DESIGN

Manifest V3, thư mục `extension/`. Bản unpacked (dev), chưa phát hành Chrome Web Store.

## Thành phần
- `manifest.json` — permissions tối thiểu: `sidePanel`, `storage`, `activeTab`, `scripting`;
  host chỉ `127.0.0.1` / `localhost`.
- `background.js` — service worker; proxy gọi API local; mở side panel.
- `common.js` — logic dùng chung popup/side panel/options.
- `popup.html`, `sidepanel.html`, `options.html`.

## Chức năng
1. Capture sản phẩm: đọc dữ liệu công khai (og:title, giá, URL) khi người dùng chủ động bấm;
   người dùng xác nhận trước khi lưu. Không đọc cookie/token.
2. Quick analysis: gửi yêu cầu AI tới app chính.
3. Watchlist.
4. Kết nối local: API base + pairing token, timeout 8s, xử lý lỗi.

## Bảo mật
Không AI key, không cookie, không gửi dữ liệu ra ngoài localhost, không tự đăng bài.

## Việc còn lại
- Test tay trong Chrome (capture trên TikTok Shop/Shopee thật).
- Icon bộ.
- Chuẩn bị listing Web Store (chỉ sau khi kiểm tra chính sách).
