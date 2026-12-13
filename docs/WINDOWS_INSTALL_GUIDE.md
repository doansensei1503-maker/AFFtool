# AFFtool — cài đặt Windows

## Cài đặt bản desktop (khuyến nghị)

Yêu cầu: Windows 10/11, Python 3.13 và PyInstaller để build từ source. Người dùng nhận `dist/AFFtool` hoặc chạy lệnh build.

```powershell
cd d:\appfilate\tool
py scripts\build_desktop.py
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
```

Installer:

- Chép `dist\AFFtool` tới `%LOCALAPPDATA%\Programs\AFFtool`.
- Tạo shortcut Desktop và Start Menu trực tiếp tới `AFFtool.exe`.
- Không mở CMD, không mở Chrome, không cần IDE.
- Không chép/xóa dữ liệu tại `%LOCALAPPDATA%\AFFtool` (database, API configuration, secret và settings được bảo toàn khi nâng cấp).
- Desktop chạy WebView2 trong cửa sổ riêng tại `http://127.0.0.1:5010`.

Mở ứng dụng: double-click shortcut **AFFtool**. Đóng cửa sổ để thoát.

## Cập nhật

Build và chạy lại installer. Installer ghi đè code nhưng giữ nguyên thư mục dữ liệu. Nếu AFFtool đang chạy, đóng ứng dụng trước.

## Cài đặt extension

1. Mở `chrome://extensions`.
2. Bật **Developer mode**.
3. Chọn **Load unpacked** → thư mục `extension`.
4. Trong AFFtool: **Cài đặt** → tạo pairing code.
5. Trong extension Options: nhập pairing code, chọnDetect/để extension tự discovery port `5010` (EXE) hoặc `5000/5177/5200` (dev).
6. Extension không lưu API Key của provider.

## Chạy source để phát triển (không phải sản phẩm desktop)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
scripts\start_afftool.bat
```

Server dev chạy tại `http://127.0.0.1:5000` và mở trình duyệt; đây chỉ là chế độ phát triển, không phải bản desktop hoàn chỉnh.

## Sao lưu / khôi phục

```powershell
powershell -File scripts\backup_database.ps1
powershell -File scripts\restore_database.ps1 -BackupFile backups\affiliate-YYYYMMDD-HHMMSS.db
```

Restore luôn kiểm tra integrity và sao lưu database hiện tại trước khi ghi đè.

## Chẩn đoán

```powershell
powershell -File scripts\diagnose_afftool.ps1
```

Không in secret. Nếu cổng 5010 bận, AFFtool từ chối dùng nhầm tiến trình khác; đổi `AFFTOOL_PORT` chỉ khi chủ ý chạy bản dev.
