# DECISION LOG

| # | Ngày | Quyết định | Lý do | Hệ quả |
|---|---|---|---|---|
| 1 | 2026-12-11 | Xây dự án mới tại `d:\appfilate\tool` thay vì nâng cấp `D:\AI-AFFILIATE-AUTOPILOT` | Thư mục cũ không tồn tại, workspace trống | Không có code cũ để bảo toàn |
| 2 | 2026-12-11 | Flask + SQLite + HTML/JS thuần | Nhẹ cho 8 GB RAM, kinh nghiệm sẵn có, không cần build tool | Không dùng framework nặng |
| 3 | 2026-12-11 | AI provider adapter pattern (GenzShop/Ollama/Mock) | API có thể lỗi/đổi; không khóa vào một nhà cung cấp | Thêm provider = thêm class |
| 4 | 2026-12-11 | Mock mode mặc định | Không có key hợp lệ; tránh chi phí | Live cần `.env` |
| 5 | 2026-12-11 | Scoring không lưu DB, tính khi đọc | Luôn cập nhật, dễ test | Chi phí tính toán nhỏ |
| 6 | 2026-12-11 | Extension chỉ giao tiếp localhost + pairing token | Bảo mật, không chứa AI key | Người dùng phải pair |
| 7 | 2026-12-11 | Không tạo tài liệu giả cho phase chưa làm | Trung thực, đánh dấu NOT STARTED | Docs phản ánh đúng tiến độ |
