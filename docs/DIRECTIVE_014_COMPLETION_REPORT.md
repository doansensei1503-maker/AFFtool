# DIRECTIVE 014 – COMPLETION REPORT

**Repo:** `doansensei1503-maker/AFFtool` · **Baseline:** `b47c830` · **Version:** v0.5.2 → v0.5.3

## Mục tiêu
Loại bỏ Muse hoàn toàn, sửa snapshot performance, đối soát commission, export campaign, cost management,
Performance Center, regression test và tài liệu.

## Kết quả theo mục

| Mục | Trạng thái | Ghi chú |
|---|---|---|
| 1. Muse removal | DONE | Endpoint/prompt/UI/test/bucket mới đã xóa; dữ liệu cũ migrate sang `content_production` có backup |
| 2. Performance snapshot | DONE | Kế thừa field không gửi; `0` ≠ NULL; UI prefill snapshot gần nhất |
| 3. Commission reconciliation | DONE | Transaction nguyên tử, `superseded_by`, chống gửi lặp, history đầy đủ |
| 4. Campaign CSV export | DONE | Chỉ tính money gắn campaign + `unallocated`; chống injection; `kind` lạ → 400 |
| 5. Cost management | DONE | 404 khi không tồn tại; audit trail `cost_audit` |
| 6. Performance Center UI | DONE | Chọn video, prefill, lịch sử, missing data, nguồn commission |
| 7. Muse repository check | DONE | Không còn Muse trong chức năng hoạt động |
| 8. Regression test | DONE | 106 passed; `node --check` OK; render 12 trang OK |
| 9. Documentation & Git | DONE | Báo cáo + commit |

## File đã sửa

**Backend**
- `app/__init__.py` – xóa endpoint muse; sửa `add_performance`, `content_metrics`, `reconcile_commission`,
  `finance_export`, cost CRUD; `create_experiment` nhận `campaign_id`; `list_commissions`/`commission_history`.
- `app/intelligence.py` – xóa `muse_prompt`.
- `app/finance.py` – bỏ Muse khỏi tổng hợp video cost; thêm `campaign_finance()`.
- `app/profit.py` – bỏ bucket `muse`; `commission_totals()` bỏ qua dòng `superseded_by`.
- `app/db.py` – migration cột `superseded_by`, `campaign_id`, `experiments.campaign_id`; data migration Muse.
- `app/schema.sql` – `cost_audit`; `experiments.campaign_id`; comment legacy `cost_muse`.

**Frontend**
- `public/index.html` – xóa Muse UI; Performance Center prefill/inherit/missing/nguồn dữ liệu.

**Tests**
- `tests/test_core.py` – cập nhật test Muse; thêm test snapshot inherit, reconcile (trước/sau), campaign export,
  formula injection, cost audit, Muse data migration.

**Docs**
- `PROJECT_STATUS.md`, `CHANGELOG.md`, `AI_HANDOVER.md`, `DEVELOPMENT_ROADMAP.md`
- `docs/DIRECTIVE_014_COMPLETION_REPORT.md`, `docs/DIRECTIVE_014_TEST_REPORT.md`,
  `docs/MUSE_REMOVAL_AUDIT.md`, `docs/FINANCE_RECONCILIATION_AUDIT.md`

## Lỗi phát hiện thêm và đã sửa
- `content_metrics` cộng trùng chi phí (spend + costs).
- `create_experiment` không lưu `campaign_id` dù schema có cột (thêm cột `experiments.campaign_id`).

## PASS / BLOCKED
- PASS: toàn bộ unit + integration test (106), JS syntax, render 12 trang.
- BLOCKED: Browser E2E thật (không có môi trường trình duyệt), Chrome Extension E2E, Gemini live (gateway 400).
- Không tuyên bố Browser E2E PASS.

## Còn tồn tại
Xem `docs/DIRECTIVE_013_REMAINING_ISSUES.md` và mục BLOCKED ở trên.
