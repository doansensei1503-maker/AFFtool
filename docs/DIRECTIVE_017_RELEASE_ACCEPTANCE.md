# DIRECTIVE 017 — RELEASE ACCEPTANCE (v1.0.0-rc1)

Ngày: 2026-12-12 · Nhánh: `directive-016` · App version: `1.0.0-rc1` ·
Extension version: `1.0.0`

Tài liệu này là báo cáo nghiệm thu **trung thực** cho Directive 017: cái gì đã
kiểm chứng bằng máy, cái gì chưa, và vì sao. Không có tuyên bố "đã xong" cho
hạng mục chưa có bằng chứng.

---

## 1. Tóm tắt trạng thái

| Hạng mục | Kết quả | Bằng chứng |
|---|---|---|
| P0 tài chính (position / accrual / cash, cost events, campaign invariant, cắt phiên nửa đêm, UTC) | **ĐẠT** | `tests/test_financial_integrity.py` |
| Runtime Windows an toàn (PID, nhận diện app, backup API, health probe rollback) | **ĐẠT** | `tests/test_runtime_safety.py` |
| Extension: mã ghép nối một lần + allowlist loopback | **ĐẠT** | `tests/extension_background.test.js`, `test_core.py` |
| Platform adapters (Shopee / TikTok / Lazada / generic) | **ĐẠT (no-guess)** | `tests/extension_adapters.test.js` |
| Content Studio (phiên bản, checklist, assets) | **ĐẠT** | `tests/test_content_studio.py` + E2E |
| Work Log (timer, phiên thủ công, tổng giờ theo kỳ) | **ĐẠT** | `tests/test_content_studio.py` + E2E |
| Operator decision loop (ghi → trạng thái → đo kết quả) | **ĐẠT** | `tests/test_operator_decisions.py` + E2E |
| Profit scenario (dự phóng có nhãn, toán do code) | **ĐẠT** | `tests/test_product_scenario.py` + E2E |
| Funnel diagnosis UI | **ĐẠT** | E2E + API test cũ |
| Browser E2E (Chromium thật, SPA + API) | **ĐẠT 9/9** | `tests/e2e/core.spec.js` |
| Extension browser E2E (MV3 thật, unpacked) | **ĐẠT** | `tests/e2e/extension.spec.js` — ghép nối, capture, dedupe, không ghi đè, watchlist, analyze, thu hồi token, SW restart, allowlist |
| Windows runtime lifecycle (máy thật) | **ĐẠT** | PID + health + single instance + stop đúng tiến trình + backup/restore + đường dẫn có dấu cách/tiếng Việt |
| Gemini Live thật | **CHƯA KIỂM CHỨNG (BLOCKED)** | Không có credentials/ngân sách trong môi trường test |
| Live-site adapter (Shopee/TikTok/Lazada thật) | **CHƯA KIỂM CHỨNG (BLOCKED)** | Cần trang thật người dùng được phép truy cập; không vượt CAPTCHA/anti-bot |
| Dữ liệu nghiên cứu thật 20/100 sản phẩm | **CHƯA CÓ (DATA BLOCKED)** | Không tạo dữ liệu giả; quy trình: `docs/REAL_DATA_ONBOARDING.md` |

Tổng kiểm thử: **153 pytest** + **3 bộ Node** (common/background/adapters) +
**10 Playwright spec** trên Chromium thật (9 core + 1 extension MV3).

## CI trên GitHub (commit HEAD)
- Run: https://github.com/doansensei1503-maker/AFFtool/actions/runs/49005080871
- Commit: `c3787bd92ead429e02d29db16395a2215dc534c5` (nhánh `directive-016`) — **SUCCESS**
- Job `test`: pytest + Node + syntax check. Job `e2e`: Playwright dưới xvfb.
- Hai run trước đó trên `4f1d30a`/`23b9f1d` **FAILED** ở job `e2e` (workflow thiếu
  `run:` cho `npm install`, và dùng `py` chỉ có trên Windows) — đã sửa nguyên nhân gốc.
  Không dùng kết quả run cũ để nghiệm thu commit mới.

---

## 2. Bộ kiểm chứng và cách chạy

```powershell
py -m pytest -q                 # 152 passed
node tests/extension_common.test.js
node tests/extension_background.test.js
node tests/extension_adapters.test.js
npx playwright test             # 9 passed (tự dựng server + DB tạm)
```

CI (`.github/workflows/ci.yml`): job `test` chạy pytest + Node + kiểm tra cú
pháp JS; job `e2e` tải Chromium thật và chạy Playwright, lưu trace khi fail.

---

## 3. Bất biến tài chính (đã kiểm bằng máy)

1. **Vị thế (position)** = trạng thái mới nhất theo từng `commission_id`.
2. **Dòng phát sinh (accrual)** trong `[since, until)` = thay đổi trạng thái đã
   xác minh; `confirmed → paid` **không** tạo doanh thu mới, chỉ tạo dòng tiền.
3. **Dòng tiền (cash)** = chuyển sang `paid` trong kỳ.
4. **Chi phí là sự kiện** (`cost_entries`) có `incurred_at` cố định; cập nhật
   view sau này **không** dời chi phí cũ sang tháng mới.
5. **Đối soát chiến dịch**: `SUM(campaigns) + unallocated == portfolio` cho cả
   doanh thu phát sinh và chi phí.
6. **Cắt phiên** theo tỉ lệ phút giao với cửa sổ `[start, end)` (UTC, biên
   `Asia/Ho_Chi_Minh`, nửa mở).
7. **Tiền chưa đối soát** (thiếu `commission_id`) không bao giờ vào doanh thu
   xác minh; báo riêng.

---

## 4. Những gì E2E thật đã chứng minh (Chromium)

- `/api/health` báo `status=ok`, `database.writable=true`, có `version` và
  `runtime.platform`.
- Vòng đời Windows thật trên máy: launcher ghi `logs/afftool.pid`, health trả
  `version=1.0.0-rc1`, `writable=true`, `platform=nt`, `pid` khớp PID file;
  chạy lần hai bị chặn đúng ("đã chạy"); `stop_afftool.bat` chỉ dừng đúng PID
  đó và giải phóng cổng 5000 (không kill theo cổng).
- Chuỗi nghiệp vụ: product → affiliate link → campaign → content → experiment →
  commission `confirmed` → cost → `profit_before_tax = 200.000₫` khớp chính xác
  và hiển thị trong UI tài chính.
- `pending → confirmed → paid` giữ tổng xác minh 100k (không nhân đôi).
- Work Log: nhập phiên 60 phút qua UI → lưu thành công, danh sách làm mới.
- Content Studio: checklist tự sinh, tick bước đầu → "1/N", thêm asset → hiển thị.
- Operator: quyết định `done` chưa đo bị cảnh báo; nhập kết quả đo → hiển thị.
- Profit scenario: 1000 clicks · CVR 2% · hoàn 10% → 20 đơn dự kiến.
- Bảo mật: body `text/plain` bị từ chối **415**; `Origin` lạ bị từ chối **403**.

---

## 5. Giới hạn còn lại (nói rõ, không giấu)

| Hạng mục | Trạng thái | Ghi chú |
|---|---|---|
| Gemini/Claude/GPT live | BLOCKED | Cần credentials thật + ngân sách; test dùng mock và được dán nhãn `mock_only`. |
| Dữ liệu 20–100 sản phẩm thật | BLOCKED | Cần thu thập thủ công; hệ thống từ chối bịa dữ liệu. |
| Capture trên site thật (Shopee/TikTok/Lazada) | CHƯA KIỂM CHỨNG | Adapter đọc DOM/meta công khai, không giả ID/giá; cần kiểm trên site thật. |
| Shortcut/GUI cài đặt Windows | IMPLEMENTED | Script có; chưa đóng gói installer. |

---

## 6. Định nghĩa "Release Candidate"

RC này **đạt** khi và chỉ khi:

1. Toàn bộ pytest + Node + Playwright xanh trên CI. *(cục bộ: đạt)*
2. Không còn bug P0 tài chính đã biết. *(đạt)*
3. Không có tuyên bố năng lực chưa kiểm chứng trong UI/docs. *(đạt — xem §5)*

RC **không** bao gồm: kết nối AI live đã xác minh, dữ liệu thị trường thật, hỗ
trợ đầy đủ mọi selector từng nền tảng. Đây là phạm vi đã biết, được ghi nhận.

---

## 7. Bàn giao

- App: `py scripts/run_server.py` → `http://127.0.0.1:5000`
- Dừng an toàn: `scripts/stop_afftool.bat`
- Sao lưu / phục hồi: `scripts/backup_database.ps1`, `scripts/restore_database.ps1`
- Extension: `dist/mon-dang-mua-extension-1.0.0.zip` (hoặc nạp thư mục
  `extension/` ở chế độ developer), ghép nối bằng mã một lần trong Cài đặt.
