# AFFTOOL DESIGN SYSTEM (Gate C — incremental implementation)

Trạng thái: **IMPLEMENTED (incremental)** — chưa phải thiết kế lại hoàn toàn 21 phase;
đây là nền tảng design system tối thiểu đã áp dụng lên UI thật.

## Nguyên tắc
- Modern Commercial Desktop + Professional Business Intelligence.
- Minimal, readable, information-dense, consistent; một màu accent trung tính dùng có chừng mực.
- Không tải font/icon/JS từ CDN; mọi tài nguyên offline, dùng Segoe UI/system font (hỗ trợ tiếng Việt).

## Tokens (CSS variables trong `public/index.html`)
| Token | Light | Dark | Dùng cho |
|---|---|---|---|
| `--bg` | `#f6f7fb` | `#0f1420` | nền ứng dụng |
| `--panel` | `#ffffff` | `#171e2e` | card, sidebar, topbar |
| `--line` | `#e3e7ef` | `#26304a` | border, divider |
| `--text` | `#171b26` | `#e8ecf5` | chữ chính |
| `--muted` | `#64708a` | `#94a0b8` | chữ phụ |
| `--accent` | `#ff7a45` | `#ff7a45` | CTA, active nav, score bar |
| `--good/--warn/--bad` | semantic states | semantic states | pill/trạng thái |
| `--shadow` | subtle elevation | none | card depth |

## Information architecture
Sidebar cố định, có thể thu gọn (232px → 60px), nhóm 6 nhóm: Điều hành, Nghiên cứu,
Sản xuất, Vận hành, Phân tích, Hệ thống. Topbar có breadcrumb + theme toggle + AI status.
Trạng thái sidebar/theme lưu trong `localStorage`. Responsive tự thu gọn dưới 1100px.

## Component variants hiện có
`btn`, `btn ghost`, `pill high/test/monitor/reject/low`, `card`, `grid`, `toolbar`,
`table`, `scorebar`, `muted`, `out`, empty state, error state (có nút Thử lại).

## State machine (Gate A)
Mỗi view: INITIAL → LOADING → READY / EMPTY / ERROR / CANCELLED. Không loading vô hạn.

## Bằng chứng nghiệm thu
- `scripts/verify_ui.js`: 1366×768 và 1920×1080, sidebar 232/60px, không horizontal overflow,
  theme toggle, breadcrumb đúng sau điều hướng.
- Screenshot thật: `docs/screenshots/ui_light_1366x768.png`, `ui_dark_1366x768.png`,
  `ui_collapsed_1366x768.png`, `desktop_1366x768.png`.
- E2E: 14/14 PASS sau redesign.

## Chưa đạt (không tuyên bố)
- Chưa tách frontend thành ES modules; vẫn là `index.html` nguyên khối.
- Chưa có command palette Ctrl+K, global search, saved filters, form autosave, undo.
- Chưa kiểm tra WCAG 2.2 AA bằng工具 chuyên dụng (chỉ có focus-visible + contrast tokens).
- Chưa đo scaling 125%/150% của Windows.

Những mục này nằm trong Phase 02 continuation, không được đánh dấu ACCEPTED.
