# DIRECTIVE_018 — SECURITY THREAT MODEL & ACCEPTANCE (Gate B)

Trạng thái: **IMPLEMENTED/TESTED** cho các kiểm soát nêu dưới; **không** tuyên bố an toàn tuyệt đối.

## 1. Attack surfaces & trust boundaries

| Asset | Threat | Boundary | Impact | Mitigation | Test | Residual risk |
|---|---|---|---|---|---|---|
| Local API (`127.0.0.1:5000/5010`) | Website gọi fetch tới loopback (DNS rebinding/CSRF) | Browser/web → local service | Đọc/ghi dữ liệu trái phép | Origin check trên write endpoints; Host loopback-only; extension dùng token; desktop dùng cửa sổ riêng | `core.spec.js` 403 foreign Origin / 415 non-JSON; extension fixture E2E | OS bị chiếm quyền → không bảo vệ được |
| Desktop WebView | Điều hướng tới site độc hại có native bridge | Web content → native API | Exfiltration/file access | Chỉ load URL loopback do app tạo; `private_mode=True`, `debug=False`; bridge whitelist 4 hàm, không shell/exec | Chạy EXE thật, check URL + API surface | WebView2 runtime cũ chưa vá lỗi |
| Pairing token | Token bị đánh cắp/replay | Extension ↔ API | Ghi sản phẩm giả | Mã 6 số dùng 1 lần, hạn 5 phút, hash trong DB; token rotate/revoke; capture yêu cầu token | Extension E2E: revoke → 401 | Malware local đọc storage Chrome |
| Gemini key | Lộ key trong source/DB/log | App → gateway | Chi tiền trái phép | DPAPI, không trả lại key sau khi lưu; chỉ gửi tới gateway đã cấu hình; budget circuit breaker | `tests/test_core.py` secrets tests | User tự dán key vào máy bị chia sẻ |
| SQLite | Xóa/ghi đè DB kinh doanh | File system | Mất dữ liệu | Backup API trước migration/restore; integrity_check; EXE dùng `%LOCALAPPDATA%\AFFtool` tách source | Backup/restore thực tế + pytest migration tests | Không mã hóa DB — **không tuyên bố đã mã hóa** |
| CSV import | Formula injection (`=cmd|...`) | Untrusted file → spreadsheet | RCE khi mở CSV | `sanitize_cell()` prefix `'` cho formula prefixes | `test_core.py` import tests | User mở bằng phần mềm cũ |
| Untrusted page data | DOM XSS / stored XSS | Website/AI → UI | Chiếm session | `textContent`/`esc()`; extension `renderCapture` DOM APIs; CSP | Extension E2E XSS fixture | Inline `onclick` trong UI cũ (không chứa data người dùng) |
| AI output | Prompt injection → hành động trái phép | Gateway → decision system | Sai quyết định/ghi sai | AI không gọi lệnh/SQL/file/thanh toán; output validate; luôn gắn nhãn mock | pytest AI tests | Model hallucination trong evidence synthesis |
| Release package | Secret/DB lọt vào artifact | Build → user | Lộ key/dữ liệu | `git archive HEAD` + secret scan + SHA256SUMS; build từ tree sạch | `build_release.py`, kiểm tra 137 file không có `.env`/DB | Build từ commit sai nếu không kiểm soát quy trình |

## 2. Các kiểm soát đã kiểm thử (Gate B)
- HTTP status + Content-Type validation trong API client (mọi response lỗi → `ApiError`, không render như data).
- Origin validation cho `pair`/`capture` (foreign Origin 403; non-JSON 415).
- Token: 1-time code, expiry, revoke → 401; extension proxy path allowlist (tested).
- Request size limit 5MB (`MAX_CONTENT_LENGTH`).
- `os.kill(pid,0)` đã bị loại khỏi desktop shell; single instance = Win32 named mutex.
- Stop script verify command line chứa `run_server.py` → không giết python khác (thử nghiệm thực tế).
- EXE user data tại `%LOCALAPPDATA%\AFFtool`, source tree không bị ghi (đối chiếu timestamp).
- Debug mode off, loopback bind, WSGI production server (waitress).

## 3. Chưa đạt / không tuyên bố
- Chưa có independent penetration test hay chứng nhận OWASP ASVS.
- Chưa code-sign (không có cert; không mua khi chưa phê duyệt).
- Chưa có rate limit tập trung cho mọi endpoint (chỉ có ở pairing).
- Chưa mã hóa SQLite; chỉ có filesystem ACL mặc định của Windows user profile.
- Desktop WebView navigation enforcement cần hardening thêm (chưa có hook chặn external navigation ở mức WebView event; hiện tại chỉ load trusted URL và private mode).
- Không bảo vệ được nếu malware có quyền OS của chính người dùng.

## 4. Security release gate
Không phát hành "Commercial" khi còn Critical/High chưa xử lý; các controls trên là nền tảng,
chưa đủ để gọi là security-accepted. Cần bổ sung rate limiting và navigation hook trước Gate E.
