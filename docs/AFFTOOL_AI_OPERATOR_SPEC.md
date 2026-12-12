# AFFTOOL AI OPERATOR SPEC

`app/operator.py` – lớp quyết định. Số liệu do code tính; AI chỉ giải thích.

## Mỗi đề xuất có đủ trường
`action`, `reason`, `supporting_data`, `source`, `confidence`, `expected_impact`,
`estimated_effort`, `risk`, `next_step`.

## Daily Business Plan (`GET /api/operator/daily`)
Nguồn: Action Center tasks (đã persist) + Financial Service.
Ưu tiên: đối soát commission thiếu ID, lợi nhuận âm, việc ưu tiên cao theo phút công sức.
`?ai=1` → AI (nếu khả dụng) tóm tắt/ưu tiên, KHÔNG tạo số. AI lỗi → vẫn trả kế hoạch code.

## Weekly Business Review (`GET /api/operator/weekly`)
- Lợi nhuận thực tế (trong cửa sổ), hoa hồng xác minh/chờ, chi phí, giờ làm, lợi nhuận/giờ.
- Nội dung tốt nhất / kém nhất (từ snapshot mới nhất mỗi video).
- Bài học sinh bằng code từ số liệu thật (views nhưng 0 hoa hồng, còn chưa đối soát...).

## Performance diagnosis (`GET /api/content-items/<id>/diagnosis`)
Phễu impressions → views → clicks → orders → commission. Finding nêu tầng yếu + số thật + cách sửa.
`?ai=1` → AI giải thích và đề xuất A/B, không bịa số.

## Quy tắc an toàn
1. AI không tính toán tài chính.
2. AI không tuyên bố đã thực hiện hành động nếu backend chưa xác nhận.
3. Khi AI không khả dụng, toàn bộ báo cáo vẫn dùng được (code-first).
4. Không gửi API key hay dữ liệu nhạy cảm trong prompt.

## Model routing
`app/ai/manager.py` giữ provider/budget/circuit breaker. Gemini Carbon hiện HTTP 400 qua gateway
(gateway upstream) - không đổi model/key, không giả lập kết nối. Mock không che lỗi thật.
