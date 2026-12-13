# Privacy Policy – AFFtool Browser Copilot

- Extension giao tiếp với AFFtool Desktop trên loopback (`127.0.0.1` / `localhost`) qua endpoint được allowlist. Không gửi dữ liệu duyệt web đến dịch vụ bên ngoài.
- Extension chỉ đọc nội dung công khai của tab khi người dùng bấm hành động cụ thể và Chrome cấp quyền (`activeTab`/`scripting`).
- Không đọc cookie, mật khẩu, session token, lịch sử duyệt web hay nội dung form nhạy cảm.
- Không lưu AI API key trong extension. Mọi generation đi qua AFFtool Core.
- Pairing token và outbox capture được lưu trong `chrome.storage.local` trên máy người dùng. Token chỉ gửi tới loopback AFFtool đã xác thực danh tính qua `/api/health`.
- Capture offline có idempotency key và trạng thái rõ ràng (pending/synced/error/needs_review). Không tự động retry vô hạn; người dùng quyết định đồng bộ lại.
- Dữ liệu capture được ghi vào SQLite local của AFFtool (`%LOCALAPPDATA%\AFFtool\affiliate.db`), không đồng bộ đám mây.
- Link affiliate chỉ được lưu khi người dùng cung cấp link chính thức; extension không tự tạo hoặc chỉnh sửa tracking parameters.
- Publishing package chứa nội dung đã tạo và link do người dùng cung cấp; người dùng tự thực hiện bước đăng cuối trên nền tảng.

Liên hệ: chủ sở hữu ứng dụng AFFtool local.
