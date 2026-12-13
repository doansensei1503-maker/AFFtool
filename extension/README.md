# AFFtool Browser Copilot – Chrome Extension

Manifest V3 extension, phiên bản 1.3.0. Side Panel là không gian làm việc chính; popup chỉ là thao tác nhanh và mở Side Panel.

## Tính năng chính
- **Smart Page Intelligence**: phân loại marketplace product, affiliate marketplace, listing, video, creator dashboard, social publishing, research và unsupported. Hành động hiển thị theo loại trang.
- **Smart Capture V2**: dùng adapter theo nền tảng, provenance từng trường, canonical URL, product/shop ID, rating, currency, missing fields và affiliate link do người dùng dán.
- **Opportunity Intelligence**: số học local từ giá/hoa hồng/rating có nguồn; không gọi AI khi đã đủ dữ liệu, không tự bịa doanh số hay điểm số.
- **Dual Agent integration**: Fast Assistant (`agent_fast`) cho chat/caption/kịch bản; Research Intelligence (`agent_research`) chỉ khi người dùng chọn. Mọi yêu cầu đi qua AFFtool Core.
- **One-click Content Workflow**: Capture → Validate → Context → Generate → Review → Save/Copy/Publishing package trong cùng Side Panel.
- **Durable Outbox**: capture được ghi vào `chrome.storage.local` trước khi gửi, kèm idempotency key. Trạng thái: pending/synced/error/needs_review. Chỉ đồng bộ lại khi người dùng bấm.
- **Connection status**: phân biệt desktop online, đã ghép nối và AI readiness (`/api/ai/status.live_usable`).
- **Structured compare**: so sánh nhiều tab bằng dữ liệu có cấu trúc và số học local.

## Cài đặt / cập nhật (Chrome trên Windows)
1. Chạy AFFtool Desktop (EXE: `http://127.0.0.1:5010`; dev: `http://127.0.0.1:5000`).
2. Trong AFFtool: Settings → tạo mã ghép nối 6 số (hạn 5 phút).
3. Mở `chrome://extensions`, bật Developer mode.
4. Lần đầu: Load unpacked → thư mục `extension/`.
5. Khi cập nhật source: giữ nguyên extension ID, bấm **Reload** trên card extension.
6. Mở Options hoặc popup → nhập mã ghép nối → Ghép nối. API base để trống = tự dò 5010/5000/5177/5200. Nếu extension báo "Desktop sẵn sàng · chưa ghép nối", đây là trạng thái **chưa** kết nối đúng nghĩa; phải ghép nối trước khi dùng AI.
7. Kiểm tra trong `chrome://extensions`: ID ổn định, version 1.3.0, service worker hoạt động, Side Panel mở được. Dòng trạng thái duy nhất trong side panel phải phân biệt rõ: desktop online / đã ghép nối / AI sẵn sàng.
8. Ghép nối lại (revoke): trong AFFtool Settings thu hồi token cũ, tạo mã mới, mở Options extension nhập mã mới; extension sẽ thay token đã lưu. Không dùng lại token cũ.

## Quyền
- `sidePanel`, `storage`, `activeTab`, `scripting`, `tabs` — dùng theo nguyên tắc least privilege.
- Host permissions chỉ `http://127.0.0.1/*` và `http://localhost/*`. Không dùng `all_urls`.
- Chỉ đọc nội dung trang công khai khi người dùng bấm hành động. Không đọc cookie, mật khẩu, session token. Không chứa API key AI. Không tự đăng bài.

## Giới hạn thực tế
- Affiliate link chỉ được liên kết khi người dùng dán link chính thức từ nền tảng. Extension không tự tạo tracking URL.
- Hoa hồng chỉ được lưu khi có nguồn hiển thị trên trang affiliate được phép truy cập; nếu không có thì để trống.
- Một số marketplace chặn script injection trên trang thật; khi đó hiển thị missing fields và BLOCKED trong acceptance matrix.
- Publishing package là file JSON để người dùng thực hiện bước đăng cuối trên nền tảng; extension không vượt CAPTCHA hay tự động đăng hàng loạt.

## Privacy
Xem `PRIVACY.md`.

