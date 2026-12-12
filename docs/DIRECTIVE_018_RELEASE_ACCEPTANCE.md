# DIRECTIVE_018 — RELEASE ACCEPTANCE (session checkpoint)

Branch `directive-018` · Local/remote HEAD `4185420` · Version `1.0.0-rc1` (target rc2 Commercial Desktop Edition sau khi Gate D/E hoàn tất).

## 1. Root cause của lỗi "Đang tải…"
Đã tái hiện bằng chứng (xem `DIRECTIVE_018_ROOT_CAUSE_REPORT.md`): `api()` không kiểm tra status/content-type, `go()` không try/catch nên response lỗi/sai schema gây `TypeError` và giữ view ở trạng thái loading vĩnh viễn; không có AbortController/sequence guard.
Sửa: centralized ApiError + state machine 6 trạng thái + generation guard + retry UI + timeout 15s.

## 2. Lỗi đã sửa
- Infinite loading / error-as-data / rapid navigation race / auto-refresh ghi đè form.
- EXE build failure: thiếu `schema.sql` trong bundle; data ghi vào source tree.
- Commission `adjusted` được tính nhầm thành verified revenue khi chưa có settlement xác minh.

## 3. Chức năng hoàn thành trong checkpoint này
Gate A (recovery), Gate B (native shell + finance), Gate C (UI shell), và một phần Gate D (code-first decision report + watchlist CRUD/offline E2E).

## 4. Kiến trúc desktop thực tế
`scripts/desktop_app.py`: Flask → waitress loopback → health identity → PyWebView (`gui=edgechromium`) cửa sổ riêng. Named mutex single instance. Dữ liệu tại `%LOCALAPPDATA%\AFFtool`. Build bằng `scripts/build_desktop.py` (PyInstaller + SHA256SUMS).

## 5. Screenshot giao diện thật
- `docs/screenshots/desktop_1366x768.png` (cửa sổ AFFtool.exe thật)
- `docs/screenshots/ui_light_1366x768.png`, `ui_dark_1366x768.png`, `ui_collapsed_1366x768.png` (UI thật chạy trên Chromium, không mockup)

## 6. Bằng chứng kiểm thử
- `py -m pytest`: **157 passed**
- `npx playwright test`: **16 passed** (9 core + 1 extension + 4 router + 2 watchlist)
- Gate A failure injection: 17/17 view → ERROR state có nút Thử lại, 0 pageerror.
- Desktop EXE thật: window title `Món Đáng Mua · AFFtool 1.0.0-rc1`, health 200, RAM ~115MB, instance #2 exit code 2.

## 7. Gemini status
Trung thực: UI hiển thị "Đã kết nối" nhưng `last_check_ok=false` — không có live verification trong checkpoint này. Không gọi paid API. Không đổi provider/model (`gemini-4-carbon`, GenzShop).

## 8. Chưa đạt / không tuyên bố
- Chưa có installer (.msi/.exe setup), uninstaller, desktop/start menu shortcut script.
- Chưa code-sign (không có cert; không mua khi chưa phê duyệt).
- Chưa tách frontend thành ES modules; chưa command palette Ctrl+K; chưa kiểm tra WCAG bằng tool; chưa đo Windows scaling 125/150%.
- Gate D còn phần lớn: Market/Customer/Competitor/Content/Campaign/Experiment/Profit/AI Operator nâng cấp (xem tracker `BI-001` IN_PROGRESS).
- Chưa có CI chạy trên `directive-018` (workflow chỉ trigger master/directive-016/PR).
- Không có business acceptance với dữ liệu thật; không tạo dữ liệu giả.

## 9. Kết luận
**Chưa đạt Commercial Desktop Release Candidate** theo Definition of Done. Đây là checkpoint an toàn, đã phục hồi sản phẩm (Gate A) và có desktop chạy thật (Gate B/C), nhưng Gate D/E còn tiếp tục. Không đánh dấu PASS cho các mục chưa kiểm thử.
