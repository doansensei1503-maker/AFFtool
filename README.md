# AFFILIATE INTELLIGENCE & PROFIT SYSTEM
Thương hiệu kênh affiliate: **Món Đáng Mua** · v1.0.0-rc1 (Release Candidate, local-first)

Hệ thống local giúp người làm affiliate: quản lý sản phẩm, chấm điểm cơ hội, tính lợi nhuận,
theo dõi thử nghiệm, phân tích bằng AI (Gemini gateway / Ollama local / mock) và capture sản phẩm
bằng Chrome Extension.

## Yêu cầu
- Windows, Python 3.13 (`py` launcher) hoặc Node 20+ (chỉ cho extension)
- Flask, pytest (đã có sẵn trên máy này)
- Chrome / Edge (cho extension)

## Cài đặt & chạy
```powershell
cd d:\appfilate\tool
py -m pip install -r requirements.txt
Copy-Item .env.example .env   # rồi điền cấu hình nếu có
py scripts\run_server.py     # hoặc double-click shortcut "AFFtool" trên Desktop
```
Mở http://127.0.0.1:5000 · Dừng an toàn: `scripts\stop_afftool.bat`

Không cần mở IDE: `scripts\create_shortcuts.ps1` tạo shortcut Desktop + Start Menu.

## Cấu hình AI (kích hoạt một bấm)
- Mở app → **Cài đặt AI** trên sidebar → dán API Key GenzShop → bấm **"Kiểm tra kết nối & Kích hoạt AI"**.
- Key được mã hóa bằng **Windows DPAPI**, không cần sửa `.env` hay source code.
- Base URL / Model / Protocol / Authentication điền sẵn cấu hình GenzShop và có thể chỉnh nếu nhà cung cấp thay đổi.
- Nếu gateway từ chối model (403 `model_not_allowed`), chọn model khác được cấp quyền hoặc bấm **"Làm mới danh sách Model"**.
- Trạng thái kết nối hiển thị rõ: chưa cấu hình / đã cấu hình / đã xác minh (VERIFIED) / lỗi xác thực / lỗi model...
- Không có key thì app vẫn chạy đầy đủ chức năng không cần AI (mock AI).
- Ollama local là tùy chọn. `.env` vẫn được hỗ trợ nhưng không bắt buộc; không commit `.env`.

## Chrome Extension
Xem `extension/README.md` (cài unpacked).

## Kiểm thử
```powershell
py -m pytest tests -q
```

## Cấu trúc
```
app/            Flask app, DB, scoring, profit, AI provider manager, importer
public/         Dashboard (HTML/CSS/JS thuần)
extension/      Chrome Extension Manifest V3
tests/          Unit + API tests
data/           SQLite database (tự tạo, không commit)
```

## Tài liệu
- [`AI_HANDOVER.md`](AI_HANDOVER.md) – bàn giao cho chuyên gia AI độc lập
- [`PROJECT_STATUS.md`](PROJECT_STATUS.md) – trạng thái từng module
- [`CHANGELOG.md`](CHANGELOG.md)
- `docs/` – master plan, audit, API research, PRD, kiến trúc, schema, scoring, security, test report…

## Backup / Restore
Database là file `data/affiliate.db`. Sao lưu = copy file. Restore = chép đè khi app đã tắt.
