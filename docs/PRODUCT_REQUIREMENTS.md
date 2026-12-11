# PRD – AFFILIATE INTELLIGENCE & PROFIT SYSTEM (MVP)

## 1. Mục tiêu
Giúp người làm affiliate (thương hiệu Món Đáng Mua) biết **sản phẩm nào đáng bán, khách hàng muốn gì,
tiếp cận thế nào, lợi nhuận dự kiến bao nhiêu và làm gì tiếp theo** – trong một sản phẩm local nhẹ,
có thể thương mại hóa sau khi kiểm chứng.

## 2. Người dùng
- Chính chủ (affiliate creator, vận hành kênh nội dung).
- Giai đoạn sau: affiliate khác dùng thử → license/subscription.

## 3. Phạm vi MVP
| # | Tính năng | Trạng thái |
|---|---|---|
| 1 | Dashboard tổng quan | ✅ |
| 2 | Product Database (CRUD, import/export CSV, compare) | ✅ |
| 3 | Product Opportunity Score + compliance gate | ✅ |
| 4 | Profit Calculator + Experiment Tracker + commission ledger | ✅ |
| 5 | AI Research Assistant (Gemini gateway / Ollama / mock, budget cap) | ✅ (mock verified; live chờ key) |
| 6 | Chrome Extension MV3 (capture, analysis, watchlist, pairing) | ✅ (unpacked) |
| 7 | Settings / extension pairing | ✅ |
| 8 | TikTok/Shopee API connectors | ⏳ phụ thuộc quyền API → CSV/manual/extension thay thế |

## 4. Ngoài phạm vi
AI video, avatar, clone video, bot spam, tương tác giả, tài khoản giả, scraping trái điều khoản,
tự đăng nội dung không có API chính thức.

## 5. User journey (chính)
1. Người dùng duyệt trang sản phẩm → extension **Đọc trang** → xác nhận → **Lưu**.
2. Mở Dashboard → xem điểm cơ hội + phân loại (High / Test / Monitor / Reject).
3. So sánh ứng viên → chọn để thử nghiệm.
4. Tạo thử nghiệm (clicks/orders/giờ) → theo dõi CVR, EPC, profit/hour.
5. Dùng AI Assistant để phân tích khách hàng, góc nội dung, objection.
6. Nhập commission vào ledger theo trạng thái forecast → pending → confirmed → paid.
7. Dashboard cập nhật → quyết định sản phẩm tiếp theo.

## 6. Yêu cầu phi chức năng
- Chạy trên Windows, RAM 8 GB, không cần Cursor.
- Không credential trong code/extension/log.
- AI lỗi → fallback local/mock, không chặn ứng dụng.
- Có backup (copy `data/affiliate.db`), export CSV.
- Test: unit + API (19 test).

## 7. Tiêu chí nghiệm thu MVP (theo master directive)
1-9, 11-20: đạt trong phạm vi local (10: chỉ khi Ollama được cài; 13: extension kết nối qua localhost + token).

## 8. Sau MVP
TikTok/Shopee official API connectors khi có quyền, Content Intelligence nâng cao,
License/Activation, multi-user SaaS.
