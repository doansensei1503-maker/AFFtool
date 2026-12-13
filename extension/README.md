# AFFtool Companion – Chrome Extension

Manifest V3 extension kết nối với ứng dụng local `http://127.0.0.1:5000`.

## Tính năng
- **Capture Product**: đọc dữ liệu công khai của trang sản phẩm (og:title, giá, URL),
  người dùng xác nhận rồi lưu vào Product Database.
- **So sánh tab**: người dùng chọn tab, adapter từng nền tảng trích xuất cấu trúc,
  hiển thị bảng cạnh nhau (tên, giá, hoa hồng, đánh giá, nguồn) với số học local.
- **Hỏi AI (AFFtool Core)**: hội thoại qua `/api/ai/chat` (conversation, task/request ID,
  single-flight, Stop gọi cancel + transport-cancelled), lưu kết quả qua `/api/ai/saved-results`.
- **Local connection**: tự dò API base loopback (5010 EXE · 5000 · 5177 · 5200 dev),
  pairing token + origin validation, timeout 8s, xử lý lỗi offline/401/version mismatch.

## Cài đặt (unpacked)
1. Chạy ứng dụng chính: `py run.py` (http://127.0.0.1:5000) hoặc bản EXE (:5010).
2. Trong ứng dụng: `Settings` → tạo mã ghép nối 6 số (hạn 5 phút).
3. Mở `chrome://extensions`, bật **Developer mode**, chọn **Load unpacked** → thư mục `extension/`.
4. Mở Options của extension, nhập mã ghép nối (API base để trống = tự dò), bấm **Ghép nối**.
5. Mở trang sản phẩm → mở side panel → **Đọc trang hiện tại** → **Lưu vào AFFtool**.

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
