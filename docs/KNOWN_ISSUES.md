# KNOWN ISSUES

| # | Mức độ | Vấn đề | Ảnh hưởng | Cách xử lý tạm |
|---|---|---|---|---|
| 1 | High | Gemini gateway trả HTTP 400 cho `gemini-4-carbon` (upstream routing) | AI Gemini live không chạy | Không đổi model/key; dùng provider đã cấu hình khác; diagnostic `docs/GEMINI_400_DIAGNOSTIC_REPORT.md` |
| 2 | High | TikTok Shop / Shopee API chưa được cấp quyền | Không có dữ liệu sản phẩm thật tự động | CSV import / extension capture |
| 3 | Medium | Ollama chưa cài | Không có local AI | Mock provider |
| 4 | Medium | Chrome Extension chưa test tay trong Chrome | Chưa xác nhận capture trên TikTok/Shopee thật | Test thủ công theo `docs/EXTENSION_INSTALL_GUIDE.md` |
| 5 | Medium | PowerShell `Invoke-RestMethod` gửi tiếng Việt không đúng encoding | Chỉ ảnh hưởng test bằng PS, không ảnh hưởng app | Gửi body UTF-8 từ file |
| 6 | Low | `python`/`pip` không có trên PATH máy này | Script phải dùng `py -m` | Dùng `py` |
| 7 | Low | Ko có icon cho extension | Hiển thị icon mặc định | Bổ sung sau |
| 8 | Medium | Browser E2E (Playwright) chưa chạy được trong môi trường này | Chưa có báo cáo E2E thật | Chạy trên máy có Chrome: `docs/REAL_WORLD_ACCEPTANCE_REPORT.md` |
| 9 | Medium | Calendar/extension UI mới chỉ kiểm bằng render harness, chưa bằng trình duyệt | Chưa xác nhận hành vi thật | Browser E2E |
