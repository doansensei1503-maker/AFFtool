# AFFTOOL DESKTOP ARCHITECTURE (ADR-001)

Trạng thái: **PROPOSED** (chưa có EXE thực tế — không tuyên bố đã đóng gói).
Ngày: 2026-12-13 · Branch: `directive-018` · Checkpoint: `31cf77a`.

## Bối cảnh
Người dùng báo cáo phải mở AFFtool bằng localhost trong trình duyệt. Directive 017
chỉ bàn giao `.bat` + shortcut trỏ tới `run_server.py`. Cần cửa sổ desktop riêng
trên Windows 10/11, RAM ≥ 8GB, không bắt người dùng cài Python/Node/pip.

## Lựa chọn so sánh (đánh giá định tính trên môi trường hiện tại)

| Tiêu chí | PyWebView + WebView2 | Qt (PySide6) | Tauri | Electron |
|---|---|---|---|---|
| Tái dùng backend Flask + UI HTML/JS hiện tại | **Cao** (load localhost/loopback) | Thấp (phải viết lại UI hoặc nhúng webview) | Trung bình (port UI/Rust) | Cao (nhúng webview) |
| RAM khởi động ước tính | Thấp–Trung bình (WebView2 có sẵn trên Win10/11) | Trung bình | Thấp | **Cao** (chromium riêng) |
| Kích thước installer | Nhỏ (nếu dùng WebView2 runtime có sẵn) | Lớn (Qt binaries) | Nhỏ | Lớn (~80–150MB) |
| Tách biệt native bridge | Có thể hàẹp chặt (chỉ loopback, message schema) | C桥接 tự nhiên | Rust bridge mạnh | JS bridge cần hardening |
| Đóng gói Python | PyInstaller (đã cài sẵn) | PyInstaller | Rust toolchain chưa có | Node toolchain có |
| Phụ thuộc mới | `pywebview`, `pythonnet` (WebView2) | PySide6 | Rust + WebView2 | Electron |
| Maintainability | **Cao** (giữ nguyên source) | Trung bình | Thấp (đổi stack) | Trung bình |

## Quyết định
Chọn **Python + PyWebView + WebView2** làm hướng đi ưu tiên, vì:
- Giữ nguyên backend Flask và toàn bộ UI đã nghiệm thu ở Gate A — không viết lại.
- WebView2 có mặt trên máy Windows thử nghiệm (`EdgeWebView 158.x`), nên không đóng
  gói Chromium riêng → RAM/Installer thấp hơn Electron.
- PyInstaller đã có sẵn trong môi trường, khả năng tạo `AFFtool.exe` thực tế.

Điều kiện bắt buộc trước khi gọi là ACCEPTED:
1. Cài `pywebview`/`pythonnet` và tạo được cửa sổ thật, load lại được mọi route.
2. WebView chỉ điều hướng tới `http://127.0.0.1:<loopback>` do chính app khởi tạo;
   chặn mọi external navigation/popup.
3. Native bridge tối thiểu: chỉ expose các hàm đã whitelist (open file dialog,
   save dialog, version, diagnostics). Không expose shell/Python tùy ý.
4. Backend chạy loopback, `debug=False`, identity health check trước khi show window.
5. Single instance bằng named mutex Win32 (không dùng `os.kill(pid,0)`).
6. Đóng gói bằng PyInstaller, tạo EXE thật, đo RAM/startup, chụp screenshot thật.

## Rủi ro đã biết
- WebView2 runtime có thể thiếu trên máy sạch cũ → cần bootstrap/offline installer
  hoặc fallback; chưa giải quyết, sẽ ghi rõ nếu blocker.
- Code signing: **không có chứng chỉ**; không ký được, không mua khi chưa phê duyệt.
- PyWebView dùng `pythonnet` để chọn WebView2 trên Windows; nếu cài đặt fail,
  fallback `chromium`/Edge Chromium sẽ được đánh giá lại bằng bằng chứng.

## Không làm
- Không thay Gemini, không thêm provider trả phí, không tích hợp Muse.
- Không tự merge master, không force-push.
