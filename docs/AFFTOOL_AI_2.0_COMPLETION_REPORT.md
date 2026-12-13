# Báo cáo hoàn tất AFFtool AI 2.0 — Đợt 1 (Connection State & Workspace UX)

## Root cause đã sửa

- `ai_status()` từng để `ai_active` phản ánh `key_configured` + `default_provider`, trong khi `refreshAiStatus()` diễn giải trạng thái từ `state`/`live_usable`. Hai nguồn này mâu thuẫn.
- `refreshAiIndicator()` dùng enum kỹ thuật (`AI ${st}`, `VERIFIED`) trên topbar và không dùng chung store với phần chat.
- `CONN_CAPABILITIES` có giá trị mock "VERIFIED" cứng trong UI, có thể báo đã xác minh dù chưa có bằng chứng thật.
- `openChat()` từng `return` âm thầm khi tác vụ đang chạy; `convRow()` dùng inline `onclick` chứa title do người dùng nhập; `renameChat()` dùng `window.prompt()`.
- Dashboard settings bị tràn ngang ở 768px do grid 2 cột không co được.

## File / function đã sửa

| File | Thay đổi |
|---|---|
| `app/ai/connection_state.py` | Bảng `CONNECTION_LABELS` dùng chung; `connection_label()`; `to_dict()` trả thêm `state`, `label`; mở rộng evidence snapshot (cache, reasoning, thinking, reservation, profile, capability). |
| `app/__init__.py` | `ai_status_dict()`/`ai_status()` đưa `label`, `connection_state` từ state machine; `ai_active` chỉ là diagnostic; endpoint `/api/ai/conversations/<id>/pin`; diagnostics trả token/cache/thinking/cost/profile. |
| `public/index.html` | Store `window._aiConnection` duy nhất; labels tiếng Việt; topbar/chat/drawer dùng chung state; bỏ capability mock; modal đổi tên in-app; menu ⋮ an toàn bằng dataset + listeners; mở lịch sử khi task đang chạy; stale response guard giữ nguyên; workspace topbar/composer/tools/menu; diagnostics chuyển vào Connection → Usage; consent 1 probe có thể tính phí. |
| `public/app-shell.css` | Intelligence Blue tokens; primary/hover/soft/background/surface/text/secondary/border/dark; composer/thread/menu styles; responsive tablet fix.

## Model mapping đã xác minh

- Không gọi provider thật; không có paid generation probe trong đợt này.
- Mapping cấu hình hiện có: `gemini-4-carbon` (model mặc định), `gemini-4-argon`, `gemini-3.8-flash`; gateway `/v1/models` chỉ được gọi qua host allowlist khi đã có key.
- Chưa xác minh danh sách model thực tế của tài khoản: **BLOCKED/PARTIAL** (cần provider thật được phê duyệt).
- Chưa đổi global model setting theo mode; chuyển mode vẫn là thao tác UI/local (không sinh thêm request).

## Connection state

- Backend `state` là nguồn có thẩm quyền duy nhất.
- Nhãn hiển thị: Chưa kết nối, Đang kết nối, Đã lưu — chưa xác minh, AI sẵn sàng, Sẵn sàng một phần (chưa có state riêng; mapped từ capability), Hết hạn mức, Giới hạn tốc độ, Cần kết nối lại, Lỗi kết nối.
- `key_configured`/`ai_active` không còn được dùng để tuyên bố verified.
- Khi status fetch thất bại, toàn bộ store chuyển về "Lỗi kết nối"; không giữ nhãn cũ.

## Token benchmark

- Không có outbound generation call nào được thực hiện trong đợt này.
- Profile caps chưa được tách riêng theo Agent; dùng chung global budget/limits hiện có. **PARTIAL**.
- Không đo token/profile/latency thực tế vì không gọi provider thật. **BLOCKED**.

## Accuracy benchmark

- Không có benchmark offline ground-truth riêng cho Fast/Research trong đợt này. **PARTIAL**.
- Local-first math/search/filter vẫn đi qua `task_router.try_local()` và có test regression hiện có.

## Test results

- Full pytest: **276 passed** (`.pytest-ai2-final.log`).
- AI gateway targeted: **26 passed**.
- AI lifecycle + saved results: **25 passed**.
- JS syntax: OK.
- Visual probe 4 viewports × 8 routes: **32/32 READY, 0 errors, 0 overflow**.
- PK Pascal: py_compile OK.

## Outbound call counts

- Test suite: 0 paid generation calls (stubbed transport).
- Runtime visual probe: only `/api/ai/status` etc. local; no generation.
- Provider thật: **0 call** — không tuyên bố LIVE VERIFIED.

## Screenshot thật

- `evidence/ai2-visual-final/assertions.json`
- `evidence/ai2-visual-final/360-overview.png`, `360-catalog.png`
- `evidence/ai2-visual-final/768-overview.png`, `768-catalog.png`
- `evidence/ai2-visual-final/1366-overview.png`, `1366-catalog.png`
- `evidence/ai2-visual-final/1920-overview.png`, `1920-catalog.png`

Chưa có screenshot riêng cho rename modal, Connection Manager, Tools menu, Context chips, Result panel, Diagnostics, Image mode trong đợt này. **PARTIAL**.

## Commit SHA

- `683e9d9` — connection state, workspace UX, conversation menus, Intelligence Blue.
- `2259a7b` — tablet overflow fix.
- `a56f35a`, `7d69c1f` — visual evidence.

## EXE version

- Bundle rebuilt from clean commit and installed via `scripts/install_windows.ps1`.
- SHA256: `0778DBD462E71A95DF3F2F90F033B62CFF7D81369FDEE087E3A0B14E19435FDA`
- Runtime health `http://127.0.0.1:5010/api/health`: HTTP 200, DB status `ok`.

## PARTIAL / BLOCKED

- **PARTIAL**: Dual Agent task-profile snapshot (model id/profile version/credential scope/context/prompt in cache key), per-mode token caps, separate Fast/Research capability state, "Sẵn sàng một phần" state source, full 18-rule targeted suite, full screenshot matrix (rename/dialog/tools/context/panel/diagnostics/image).
- **BLOCKED**: Carbon/Flash authorization check with real API key, paid verification probe, live accuracy/token benchmark, real provider model mapping, LIVE VERIFIED claim.
- **Không làm**: đổi global model setting theo mode; gọi cả hai model cho cùng một request; fallback âm thầm; auto retry; lưu key vào source/log/frontend storage.
