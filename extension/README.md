# Món Đáng Mua – Affiliate Companion (Chrome Extension)

Manifest V3 extension kết nối với ứng dụng local `http://127.0.0.1:5000`.

## Tính năng
- **Capture Product**: đọc dữ liệu công khai của trang sản phẩm (og:title, giá, URL),
  người dùng xác nhận rồi lưu vào Product Database.
- **Quick Analysis**: gửi yêu cầu phân tích AI tới ứng dụng chính.
- **Save to Watchlist**: thêm sản phẩm vào danh sách theo dõi.
- **Local connection**: pairing token + origin validation, timeout 8s, error handling.

## Cài đặt (unpacked)
1. Chạy ứng dụng chính: `py run.py` (http://127.0.0.1:5000).
2. Trong ứng dụng: `Settings` → `Tạo / xem token` (pairing token).
3. Mở `chrome://extensions`, bật **Developer mode**, chọn **Load unpacked** → thư mục `extension/`.
4. Mở Options của extension (hoặc popup mục 4), nhập API Base `http://127.0.0.1:5000`
   và dán pairing token (hoặc bấm "Lấy token từ app"), bấm **Lưu**.
5. Mở trang sản phẩm (TikTok Shop / Shopee) → bấm extension → **Đọc trang hiện tại** → **Lưu**.

## Quyền sử dụng (permissions)
- `sidePanel`, `storage`, `activeTab`, `scripting` – tối thiểu cần thiết.
- Host: chỉ `http://127.0.0.1/*` và `http://localhost/*`.
- **Không** đọc cookie, mật khẩu, token đăng nhập. Không chứa API key AI. Không tự đăng bài.

## Giới hạn
- Chỉ đọc dữ liệu công khai trên trang người dùng đang mở, theo yêu cầu người dùng.
- Trang có thể chặn script injection → khi đó người dùng nhập tay.
- Chưa phát hành Chrome Web Store; đây là bản unpacked để thử nghiệm.

## Privacy
Xem `PRIVACY.md`.
