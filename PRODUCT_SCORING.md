# PRODUCT SCORING

Module: `app/scoring.py` (pure functions, có unit test).

## Opportunity Score (0–100)
| Thành phần | Trọng số | Cách tính |
|---|---|---|
| Profit potential | 25% | hoa hồng/đơn × (1 − return_risk), chuẩn hóa theo 200.000₫ |
| Market demand | 20% | trung bình của sales_volume, review_count, rating |
| Conversion potential | 15% | purchase_intent |
| Content opportunity | 15% | content_opportunity |
| Competition advantage | 10% | 1 − competition_level |
| Seller/product trust | 10% | seller_trust |
| Commission stability | 5% | commission_stability |

- Thiếu input → bỏ thành phần đó, tái chuẩn hóa phần còn lại (**không bịa số**).
- `confidence` = tổng trọng số có dữ liệu (0..1).

## Phân loại
- `high_opportunity` ≥ 75
- `test_required` ≥ 55
- `monitor` ≥ 35
- `reject` < 35
- `insufficient_data` nếu confidence < 0.3

## Compliance gate
Chặn sản phẩm có `permission_status = denied/prohibited` bất kể điểm.

## Profit metrics (`app/profit.py`)
CVR, EPC, CPA, ROI, profit, profit/hour, pending commission, break-even.
`sample_ok` = orders ≥ 10 – dưới ngưỡng này không được kết luận "thắng".

## Hiệu chỉnh trọng số
Trọng số là khởi tạo; sau khi có dữ liệu thật, so sánh dự đoán với kết quả thử nghiệm
và cập nhật `WEIGHTS` – mọi thay đổi phải cập nhật test.
