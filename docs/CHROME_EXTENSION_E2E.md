# CHROME EXTENSION E2E – HƯỚNG DẪN KIỂM THỬ

## Trạng thái
**BLOCKED** – chưa kiểm thử trong Chrome thật trong phiên này.
Không tuyên bố đã nghiệm thu. Chỉ backend/unit test đã chạy.

## Điều kiện
- Chrome (hoặc Edge/Chromium) trên máy có AFFtool.
- Chạy ứng dụng: `py run.py` → `http://127.0.0.1:5000`.

## Các bước kiểm thử
1. **Tải extension**: `chrome://extensions` → bật Developer mode → *Load unpacked* → chọn thư mục `extension/`.
2. **Pairing**: mở app → tab "Cài đặt AI" → tạo token. Mở Options của extension → nhập API Base `http://127.0.0.1:5000` + token → Lưu.
   - Kỳ vọng: "Đã kết nối" (không lỗi CORS/origin).
3. **Capture sản phẩm**: mở một trang sản phẩm công khai (TikTok Shop/Shopee) → mở side panel → *Đọc trang hiện tại* → xem trước → xác nhận → **Lưu**.
   - Kỳ vọng: sản phẩm xuất hiện trong tab "Sản phẩm" với `source = extension`.
4. **Dedupe**: lưu lại cùng sản phẩm → kỳ vọng cập nhật (upsert) hoặc báo trùng, KHÔNG tạo bản ghi rác.
5. **Watchlist**: bấm *Theo dõi* → xuất hiện trong tab Watchlist.
6. **Capture review**: trên trang có review công khai → lưu review → kiểm tra tab "Reviews" (có nguồn + thời điểm).
7. **Lỗi**: tắt app rồi bấm capture → kỳ vọng thông báo lỗi rõ ràng ("Không kết nối được tới AFFtool"), không treo.
8. **Bảo mật**: kiểm tra không có cookie/token nền tảng nào bị đọc; extension chỉ gọi `127.0.0.1/localhost`.

## Ghi nhận kết quả
Với mỗi bước, ghi: ĐẠT / KHÔNG ĐẠT + ảnh chụp + lỗi console (nếu có).
Chỉ khi đủ 8 bước ĐẠT mới chuyển trạng thái sang **ACCEPTED**.

## Bảo mật đã đảm bảo trong thiết kế
- Không lưu Gemini key trong extension.
- Không đọc cookie/mật khẩu/access token nền tảng.
- Không vượt cơ chế chống bot; chỉ đọc dữ liệu công khai khi người dùng chủ động.
