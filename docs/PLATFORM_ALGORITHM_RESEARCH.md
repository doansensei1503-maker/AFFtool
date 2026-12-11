# PLATFORM ALGORITHM RESEARCH

**Status:** IN PROGRESS (verified pass, 2026-12-12)

## 1. TikTok
- ✅ Hệ thống gợi ý chọn video đã qua kiểm duyệt, dự đoán khả năng tương tác (like/share/comment/skip),
  xếp hạng, kiểm tra tính tương đồng, áp quy tắc khu vực/độ tuổi
  ([TikTok recommendation system](https://www.tiktok.com/safety/en/policies-and-engagement/recommendation-system)).
- ✅ Nội dung vi phạm Community Guidelines hoặc không đủ chất lượng/không độc quyền có thể không được phân phối.
- ⚠️ "New account boost" cho 5–10 video đầu: nguồn bên thứ ba ([Sendcove](https://www.sendcove.app/integrations/tiktok/algorithm-explained),
  [Tikomate](https://tikomate.com/algorithm/new-account-algorithm)) – TikTok không xác nhận chính thức.
- ✅ Giữ nhất quán 1 ngách trong các video đầu giúp mô hình phân loại đối tượng chính xác hơn (nguồn bên thứ ba).

## 2. Facebook Reels
- ✅ AI xếp hạng reel theo dự đoán mức độ quan tâm: follow, tương tác gần đây, tài khoản tương tự,
  độ dài, tính tương đồng; có bước integrity để giảm nội dung xấu
  ([Meta transparency](https://transparency.meta.com/features/explaining-ranking/fb-reels)).
- ✅ Facebook tăng hiển thị reel mới trong ngày (+50%) và ưu tiên nội dung gốc
  ([Meta news](https://about.fb.com/news/2025/10/finding-sharing-reels-facebook-just-got-easier-more-fun/),
  [Creators](https://creators.facebook.com/tools/grow/)).

## 3. YouTube Shorts
- ✅ Xếp hạng dựa trên hiệu suất và cá nhân hóa người xem; tín hiệu: tỷ lệ chọn xem, thời lượng xem trung bình,
  % đã xem, lượt thích, khảo sát hài lòng
  ([YouTube Help](https://support.google.com/youtube/answer/11914225),
  [performance](https://support.google.com/youtube/answer/16559650)).
- ✅ Topic interest, cạnh tranh nội dung và mùa vụ ảnh hưởng impressions.

## 4. Kết luận
- Cả 3 nền tảng đều tối ưu theo tín hiệu "giữ chân người xem" (retention) + tương tác + hài lòng.
- Hook 3 giây đầu, nội dung gốc, không slideshow, không tái sử dụng footage người khác là điều kiện chung.

## 5. Giả định chưa kiểm chứng
- ⚠️ Con số "new account boost" của TikTok chưa được xác nhận chính thức.
- ⚠️ Tác động cụ thể của từng tín hiệu lên phân phối không công khai trọng số.

## 6. Hạn chế
- Không có quyền truy cập số liệu thuật toán nội bộ; nghiên cứu dựa trên tài liệu công khai.

## 7. Rủi ro
- Lách cơ chế phân phối = vi phạm điều khoản. Chỉ tối ưu nội dung hữu ích hợp lệ.

## 8. Đề xuất
- Ưu tiên YouTube Shorts (nội dung sống lâu 3+ tháng) + TikTok (reach nhanh), Facebook phân phối cho người không follow.
