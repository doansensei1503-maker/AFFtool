# DIRECTIVE_018 — ROOT CAUSE REPORT (Phase 00.1 evidence)

## Đối tượng điều tra
- HEAD được xác minh: `980df69bd381f9c2c39b13c3c7e96c294bb7b374`, branch mới `directive-018`.
- Máy điều tra: Windows thật, Python `py` 3.13, Flask chạy bằng `scripts/run_server.py`,
  database `data/affiliate.db`, cổng 5000, Chromium thật qua Playwright.

## Bằng chứng tái hiện
1. **Probe từng route** (`scripts/probe_ui.js`, tải trang một lần, chờ `networkidle`,
   đọc text của `#view`): **17/17 viewrender được nội dung**, không có view nào còn
   "Đang tải…", không có HTTP lỗi, không có `pageerror`.
   ⇒ Khi backend khỏe và điều hướng tuần tự, lỗi người dùng báo cáo **không tái hiện**.
2. **Probe failure injection** (`scripts/probe_failures.js`, route mọi `/api/**` trả
   HTTP 503): view `actions` trông "có nội dung" nhưng thực chất render từ response
   lỗi (`{"error":...}` bị đọc như object rỗng); view `operator` nổ ngoại lệ
   `TypeError: Cannot read properties of undefined (reading 'length')` tại dòng 358
   của `index.html` → lời gọi `go()` bị reject, **không có error state, không có nút thử lại**.
3. **Probe race** (`scripts/probe_race.js`, chặn API 1.5s rồi bấm liên tiếp 6 view):
   các render cũ vẫn ghi đè lên view mới theo thứ tự response về. Dù lần này kết quả
   cuối cùng đúng, cơ chế này cho phép response của request cũ ghi đè trang mới →
   trạng thái "Đang tải…"/nội dung sai tùy nhịp mạng.

## Root cause (xác nhận bằng bằng chứng, không suy đoán)
`public/index.html` dùng một hàm `api()` tối giản:
- `fetch()` rồi `.json()` **không kiểm tra `res.ok`, không kiểm tra Content-Type**;
  response lỗi được trả về như dữ liệu thành công.
- Các `views[name]()` giả định schema (ví dụ `a.tasks.length`) nên một response lỗi
  hoặc sai kiểu gây `TypeError` ngay trong render.
- `go()` đặt `#view = "Đang tải…"` rồi `await views[name]()` **không có try/catch**:
  ngoại lệ làm `go()` reject; `#view` giữ nguyên chữ "Đang tải…" vô thời hạn và phát
  sinh unhandled promise rejection (đúng triệu chứng người dùng mô tả).
- Không có request sequence/AbortController: hashchange, auto-refresh 30s và điều
  hướng nhanh tạo ra các request chồng chéo; response cũ ghi đè view mới.
- Không có timeout → network treo là loading treo vĩnh viễn.

## Điều kiện xảy ra với người dùng
Backend offline/lỗi 5xx, response sai schema, mạng nghẽn hoặc nhấp nhanh giữa các
module → `go()` reject trước khi thay thế loading. Đây là lỗi frontend architecture,
không phải dữ liệu hay migration (DB probe: schema đọc/ghi bình thường, health 200).

## Phạm vi sửa (Gate A)
1. Centralized `apiClient`: validate status/content-type/schema, timeout + AbortController,
   phân loại lỗi, request id, cancel generation.
2. `go()` có state machine INITIAL/LOADING/READY/EMPTY/ERROR/CANCELLED + try/catch
   + error state có nút "Thử lại" + diagnostic đã redact.
3. Sequence number trong `go()` + hủy request cũ để response cũ không ghi đè trang mới.
4. Auto-refresh chỉ chạy khi không có form đang soạn/thao tác.
5. Regression tests: failure injection 503, invalid JSON, slow response + navigate nhanh.

## Gate A 状态：已修复并有回归测试（2026-12-13）
- 已实现集中式 `api()`：HTTP status / Content-Type / JSON 校验、12s timeout、
  AbortController、`ApiError` 分类（400/401/403/404/409/415/422/429/500/503/
  NETWORK/CANCELLED）、请求 ID、仅对 GET 的 429/503 受限重试、写操作幂等键。
- `go()` 改为状态机：INITIAL/LOADING/READY/EMPTY/ERROR/CANCELLED + generation guard
  + try/catch + 15s 硬上限；错误页有“Thử lại”，不产生未处理 rejection。
- 自动刷新不再覆盖正在编辑的表单或在途导航。
- 回归：`tests/e2e/router.spec.js` 4/4 PASS（17 页正常渲染 / 503 全站故障 /
  非 JSON / 快速切换），`npx playwright test --project=router` 验证。
- 复测 `scripts/probe_ui.js`：17/17 页有内容；`scripts/probe_failures.js`：17/17
  显示错误状态且 0 pageerror（修复前 operator 抛 TypeError）。

## Ghi chú trung thực
- Không có bằng chứng người dùng chạy bản nào (source/EXE/cache). Probe trên source
  tại HEAD cho thấy backend API đáp ứng đầy đủ; lỗi nằm ở lớp render/API client.
- Không tuyên bố đã đáp ứng Gate A cho đến khi regression tests chạy xanh.
