# Real Data Onboarding — 20 sản phẩm thật đầu tiên

Mục tiêu: đưa **20 sản phẩm thật, có nguồn, có thời điểm thu thập, có trạng thái
xác minh** vào AFFtool. Hệ thống **không** tạo dữ liệu giả để đạt con số này.

## 0. Nguyên tắc bất di bất dịch
- Mỗi sản phẩm phải có: `source`, `source_url`, `collected_at` (tự động), `data_status`.
- `data_status`:
  - `real` — bạn đã trực tiếp xem trang/nguồn chính thức.
  - `manual` — bạn nhập tay từ ghi chú/ảnh chụp có kiểm chứng.
  - `mock` — CHỈ để thử hệ thống; **không bao giờ** dùng cho nghiên cứu thật.
- Không đọc CAPTCHA, không vượt anti-bot, không dùng cookie/mật khẩu nền tảng.

## 1. Thu thập bằng extension (khuyến nghị)
1. Cài extension: `chrome://extensions` → Developer mode → Load unpacked →
   chọn thư mục `extension/` (hoặc dùng `dist/mon-dang-mua-extension-1.0.0.zip`).
2. Trong AFFtool: Cài đặt → tạo **mã ghép nối 6 số** (hạn 5 phút, dùng 1 lần).
3. Extension Options → nhập `http://127.0.0.1:5000` + mã → Ghép nối.
4. Mở trang sản phẩm công khai (Shopee / TikTok Shop / Lazada / trang khác).
5. Popup → "Đọc trang hiện tại" → **kiểm tra lại giá/ID** → nhập hoa hồng % →
   "Lưu vào ứng dụng".
6. Nếu extension không đọc được trường nào, ô đó để trống — **nhập tay** sau,
   không đoán.

## 2. Nhập hàng loạt bằng CSV
- Template: `templates/products_import.csv`.
- UI Sản phẩm → dán CSV hoặc dùng `POST /api/products/import`.
- Chỉ điền dòng bạn có dữ liệu thật; xóa cột/dòng trống.

## 3. Product Research Checklist (mỗi sản phẩm)
- [ ] Link sản phẩm công khai hoạt động.
- [ ] Giá hiện tại + ngày xem.
- [ ] Hoa hồng % (từ trang affiliate chính thức của bạn).
- [ ] Số bán / đánh giá (nếu hiển thị công khai).
- [ ] Rủi ro hoàn hàng ước lượng (0–1) + lý do.
- [ ] Mức cạnh tranh (0–1).
- [ ] Khách mục tiêu + nỗi đau.
- [ ] Có nội dung gì đáng làm (angle)?
- [ ] `data_status=real`.

## 4. Data Quality Checklist
- [ ] Không có ô nào do bạn "đoán" mà không xem.
- [ ] `product_id` là ID thật của sàn (không tự sinh).
- [ ] Giá là số VND, không chứa "₫", không chứa khoảng giá.
- [ ] `data_status` phản ánh đúng nguồn.
- [ ] Mỗi sản phẩm có `source_url`.

## 5. Xác minh hoa hồng
- Hoa hồng chỉ được xem là **xác minh** khi có dòng `commission_ledger` với
  `commission_id` thật từ sàn.
- Không dùng `commission` trong snapshot hiệu suất để tuyên bố lợi nhuận thực nhận.
- Dòng thiếu ID nằm ở mục "chưa đối soát", không cộng vào doanh thu xác minh.

## 6. Nghiên cứu khách hàng
- Thu review công khai (không scraping trái phép) vào mục Reviews.
- Ghi lại nỗi đau lặp lại, phản đối, lý do mua.
- Mọi phân tích AI đều có nhãn nguồn; AI mô phỏng không phải dữ liệu nghiên cứu.

## 7. Chọn sản phẩm thử nghiệm
- Ưu tiên: hoa hồng ổn định, ít hoàn, có nội dung hay, cạnh tranh vừa.
- Chạy thử 3–5 sản phẩm trước, đo bằng dữ liệu thật (clicks/orders/commission).

## 8. Chiến dịch đầu tiên
1. Sản phẩm → Affiliate Link chính thức.
2. Campaign Manager → tạo chiến dịch gắn link.
3. Content Calendar → tạo video gắn campaign.
4. Performance Center → nhập số liệu theo từng video.
5. Finance Center → đối soát; Work Log → ghi giờ.
6. Operator → ghi quyết định và **đo kết quả**.

## 9. Định nghĩa "hoàn thành 20 sản phẩm"
20 sản phẩm `data_status=real`, mỗi sản phẩm có `source_url` + ngày thu thập, và
mở được trong Product Hunter với điểm cơ hội tính bằng code.
