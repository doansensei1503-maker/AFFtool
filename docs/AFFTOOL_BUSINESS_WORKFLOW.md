# AFFTOOL BUSINESS WORKFLOW

Vòng vận hành thực tế mà AFFtool hỗ trợ (mỗi bước ánh xạ tới chức năng đã có):

```
1. Thu thập sản phẩm        -> /api/products (manual/CSV/extension), có source + collected_at
2. Chấm điểm & chọn         -> scoring.py (opportunity score) + data confidence riêng
3. Kiểm tra compliance      -> compliance_gate() / promotable()  (quyền quảng bá phải xác minh)
4. Nghiên cứu khách hàng    -> reviews (REAL/MANUAL/AI_HYPOTHESIS), redaction PII
5. Chiến lược nội dung      -> /api/products/<id>/content  -> content_drafts
6. Sản xuất                 -> content_items (9 trạng thái), lịch đăng
7. Vận hành chiến dịch      -> affiliate_links + campaigns + content_items
8. Đo hiệu suất video       -> content_performance (snapshot), metrics
9. Theodõi click/đơn        -> experiments (clicks/orders)
10. Đối soát commission     -> commission_ledger + /api/commissions/reconcile
11. Tính lợi nhuận          -> finance.py (product/campaign/portfolio)
12. Đề xuất tối ưu          -> operator.py (daily plan, weekly review), diagnosis
13. Vòng thử nghiệm tiếp    -> Action Center tasks -> nội dung mới
```

## Nguyên tắc dữ liệu tại mỗi bước
- Mọi bản ghi quan trọng có `source`, `collected_at`, `data_status`, `confidence`.
- Doanh thu xác minh CHỈ đến từ ledger có `commission_id` đã đối soát.
- Commission tự báo trong snapshot performance KHÔNG phải doanh thu xác minh.
- Chi phí campaign chưa attribution nằm ở nhóm `unallocated`, không nhân bản.

## KPI điều hành
- Verified net profit (trước thuế).
- Profit / working hour (chỉ tính khi có giờ làm).
- Unreconciled amount + số dòng cần đối soát.
- Cost per order, ROI, CTR, CVR theo từng video.
