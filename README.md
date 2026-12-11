# AFFILIATE INTELLIGENCE & PROFIT SYSTEM
Thương hiệu kênh affiliate: **Món Đáng Mua** · v0.1.0 (Local-first MVP)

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
py run.py
```
Mở http://127.0.0.1:5000

## Cấu hình AI
- Mặc định chạy **mock mode** (không cần key, không tốn tiền).
- GenzShop Gemini: điền `GENZSHOP_API_KEY`, `GENZSHOP_BASE_URL`, `GENZSHOP_MODEL`,
  đặt `GENZSHOP_API_MODE=live` trong `.env`. Không commit `.env`.
- Ollama local: cài Ollama + model `qwen3:1.7b`, hệ thống tự fallback sang local khi API lỗi.
- Có giới hạn ngân sách ngày (`GENZSHOP_DAILY_BUDGET`), retry có backoff, circuit breaker, cache.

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
