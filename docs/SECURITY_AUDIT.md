# SECURITY AUDIT

**Date:** 2026-12-11 · **Scope:** workspace `d:\appfilate\tool`, toàn bộ git history (2 commit), staging area.

## Kết quả
| Kiểm tra | Kết quả |
|---|---|
| File `.env` thật trong repo | ✅ Không có (chỉ có `.env.example` với giá trị rỗng) |
| API key / token / private key trong working tree | ✅ Không phát hiện |
| API key / token / private key trong git history | ✅ Không phát hiện (scan pattern `sk-…`, `AIza…`, `ghp_…`, `BEGIN … PRIVATE KEY` — chỉ in tên file, không in giá trị) |
| Database chứa dữ liệu thật (`data/affiliate.db`) | ✅ Bị loại bởi `.gitignore` (`data/*.db`) |
| `__pycache__`, `.pytest_cache`, venv | ✅ Bị loại bởi `.gitignore` |
| Extension chứa AI key | ✅ Không — extension chỉ giữ pairing token trong `chrome.storage.local` |
| Log ghi credential | ✅ Code không log header/key; lỗi HTTP chỉ trả mã lỗi |

## Ghi chú về credential lịch sử
Một GenzShop API key cũ từng xuất hiện trong ảnh chụp (ngoài repo này) và được coi là **đã lộ**.
Repo này không chứa key đó; key cũ phải được thu hồi/phát hành mới.

## Khuyến nghị
- Thêm GitHub Secret Scanning / push protection (repo public).
- Bật 2FA cho tài khoản GitHub.
- Không bao giờ commit `.env`; giữ `.gitignore` như hiện tại.
- Khi tích hợp TikTok/Shopee OAuth: token lưu trong Windows Credential Manager / DPAPI, không vào repo.
