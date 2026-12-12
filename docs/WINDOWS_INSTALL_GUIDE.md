# WINDOWS INSTALL GUIDE

## Yêu cầu
- Windows 10/11, Python 3.13 (khuyến nghị) từ python.org – tick "Add to PATH".
- ~500 MB dung lượng trống (SQLite nhỏ, không cần GPU).

## Cài đặt (một lần)
```powershell
cd d:\appfilate\tool
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
```
Script kiểm tra Python, tạo `.venv`, cài `requirements.txt`, khởi tạo database.

## Khởi động
```
scripts\start_afftool.bat
```
- Server chạy tại `http://127.0.0.1:5000` (chỉ local, không mở ra Internet).
- Trình duyệt tự mở khi `/api/health` trả 200.
- Không khởi động server thứ hai nếu cổng đã dùng (script sẽ chỉ mở trình duyệt).

## Dừng
```
scripts\stop_afftool.bat
```

## Chẩn đoán
```powershell
powershell -File scripts\diagnose_afftool.ps1
```
In Python, database, cổng 5000, health, AI providers, pairing – không in secret.

## Sao lưu / khôi phục
```powershell
powershell -File scripts\backup_database.ps1
powershell -File scripts\restore_database.ps1 -BackupFile backups\affiliate-YYYYMMDD-HHMMSS.db
```
Restore luôn kiểm tra integrity và sao lưu database hiện tại trước khi ghi đè.

## Log
`logs\afftool.log` (console) – lỗi khởi động hiển thị rõ trong cửa sổ lệnh.

## Khắc phục nhanh
| Vấn đề | Xử lý |
|---|---|
| `Không tìm thấy Python` | Cài Python 3.13, tick Add to PATH |
| Cổng 5000 bận | `stop_afftool.bat` hoặc đổi `AFFTOOL_PORT` |
| Không mở trình duyệt | Vào tay `http://127.0.0.1:5000` |
| DB lỗi | `diagnose_afftool.ps1`, rồi restore từ backup |
