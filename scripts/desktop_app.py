"""AFFtool desktop shell (ADR-001): own window via PyWebView/WebView2.

- Spawns an in-process Flask app through a production WSGI server (waitress),
  bound to loopback only, debug off.
- Verifies /api/health identity BEFORE showing the window.
- Native API is a strict whitelist (no shell, no arbitrary Python/file access).
- Navigation is confined to the loopback origin this process created by an
  HTTP-level check in the WSGI app (trusted origin only).
- Window geometry is remembered in %LOCALAPPDATA%/AFFtool/window.json.
- Single instance is guarded by a Win32 named mutex; no os.kill(pid, 0).
"""
from __future__ import annotations

import ctypes
import json
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

if getattr(sys, "frozen", False):
    # In a PyInstaller one-folder build the bundled app/public/extension live
    # next to AFFtool.exe (dist/AFFtool/); user data stays in LOCALAPPDATA.
    ROOT = Path(sys._MEIPASS)
else:
    ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HOST = "127.0.0.1"
# Packaged desktop runtime is always 5010 so the paired extension can rely on
# one documented origin. AFFTOOL_PORT remains a developer-only override when
# running from source; it is ignored by the frozen EXE.
PORT = 5010 if getattr(sys, "frozen", False) else int(os.environ.get("AFFTOOL_PORT", "5010"))
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "AFFtool"
GEOM = DATA_DIR / "window.json"
HEALTH = f"http://{HOST}:{PORT}/api/health"
APP_URL = f"http://{HOST}:{PORT}/"
MUTEX_NAME = "Local\\AFFtool_Desktop_SingleInstance"


def log(*a):
    try:
        print(*a, flush=True)
    except Exception:
        pass


def native_error(title: str, message: str) -> None:
    """Show a native Windows dialog. No CMD window, no browser fallback."""
    log(f"{title}: {message}")
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(0, str(message)[:800], str(title)[:120], 0x10)
        except Exception:
            pass


def acquire_mutex() -> bool:
    """Atomic single-instance guard on Windows. Returns False if already running."""
    if sys.platform != "win32":
        return True
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = ctypes.c_void_p
    h = k32.CreateMutexW(None, False, MUTEX_NAME)
    return k32.WaitForSingleObject(h, 0) == 0  # WAIT_OBJECT_0


def port_free() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((HOST, PORT)) != 0


def health_ok(timeout=20) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(HEALTH, timeout=1) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            if (r.status == 200 and isinstance(d, dict) and d.get("app") == "afftool"
                    and d.get("database", {}).get("writable") is True):
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False


def load_geometry() -> dict:
    try:
        g = json.loads(GEOM.read_text(encoding="utf-8"))
        if isinstance(g, dict) and 800 <= int(g.get("width", 0)) <= 4000:
            return g
    except Exception:
        pass
    return {"width": 1366, "height": 768}


def save_geometry(window) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        GEOM.write_text(json.dumps({"width": window.width, "height": window.height},
                                   ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def main() -> int:
    if not acquire_mutex():
        native_error("AFFtool", "AFFtool đang chạy trong cửa sổ khác. Không mở thêm bản thứ hai.")
        return 2
    if not port_free():
        native_error("AFFtool", f"Cổng {PORT} bị chiếm bởi tiến trình khác. "
                                "Đóng ứng dụng đó hoặc liên hệ quản trị; AFFtool không dùng cổng của tiến trình lạ.")
        return 3

    from app import create_app, __version__
    from waitress import serve
    app = create_app()
    threading.Thread(target=lambda: serve(app, host=HOST, port=PORT, threads=6,
                                          clear_untrusted_proxy_headers=True),
                     daemon=True).start()
    if not health_ok():
        native_error("AFFtool", "Backend không khởi động hoặc sai định danh. "
                                "Không mở cửa sổ và không mở trình duyệt thay thế. Vui lòng cài đặt lại AFFtool.")
        return 4
    log(f"AFFtool Desktop v{__version__} ready at {HEALTH}")

    import webview
    g = load_geometry()
    owner = {"w": None}

    class Api:
        """Minimal native bridge. ALLOWLIST ONLY — no shell/exec/file paths."""
        def version(self):
            return __version__

        def health(self):
            try:
                with urllib.request.urlopen(HEALTH, timeout=2) as r:
                    return json.loads(r.read().decode("utf-8", "replace"))
            except Exception as e:
                return {"status": "unavailable", "error": type(e).__name__}

        def open_file(self):
            w = owner["w"]
            return list(w.create_file_dialog(webview.OPEN_DIALOG) or []) if w else []

        def save_file(self, suggested):
            if not isinstance(suggested, str) or len(suggested) > 200:
                return ""
            w = owner["w"]
            if not w:
                return ""
            files = w.create_file_dialog(webview.SAVE_DIALOG, save_filename=suggested) or []
            return files[0] if files else ""

    owner["w"] = webview.create_window(
        f"AFFtool · Affiliate Intelligence {__version__}", APP_URL,
        width=int(g["width"]), height=int(g["height"]),
        min_size=(1024, 640), confirm_close=True, js_api=Api(),
    )
    try:
        # Edge Chromium (WebView2) is the preferred hardened backend on Win10/11.
        webview.start(gui="edgechromium", private_mode=True, debug=False)
    except Exception as e:
        native_error("AFFtool", f"Không khởi động được cửa sổ desktop: {type(e).__name__}. "
                                "Không chuyển sang Chrome. Vui lòng cài đặt lại WebView2/AFFtool.")
        return 5
    finally:
        save_geometry(owner["w"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
