# KNOWN ISSUES

| # | Mức độ | Vấn đề | Ảnh hưởng | Cách xử lý tạm |
|---|---|---|---|---|
| 1 | High | Chưa có GenzShop API key hợp lệ mới (key cũ đã lộ) | AI Gemini live không chạy | Dùng mock/Ollama |
| 2 | High | TikTok Shop / Shopee API chưa được cấp quyền | Không có dữ liệu sản phẩm thật tự động | CSV import / extension capture |
| 3 | Medium | Ollama chưa cài | Không có local AI | Mock provider |
| 4 | Medium | Chrome Extension chưa test tay trong Chrome | Chưa xác nhận capture trên TikTok/Shopee thật | Test thủ công |
| 5 | Medium | PowerShell `Invoke-RestMethod` gửi tiếng Việt không đúng encoding | Chỉ ảnh hưởng test bằng PS, không ảnh hưởng app | Gửi body UTF-8 từ file |
| 6 | Low | `python`/`pip` không có trên PATH máy này | Script phải dùng `py -m` | Dùng `py` |
| 7 | Low | Ko có icon cho extension | Hiển thị icon mặc định | Bổ sung sau |
