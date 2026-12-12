"""Launch the AFFtool local server on 127.0.0.1 and open the browser.

- Refuses to start a second server on the same port.
- Waits for /api/health before opening the browser.
- Logs to logs/afftool.log; Ctrl+C (or stop_afftool.bat) stops it cleanly.
"""
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

HOST, PORT = "127.0.0.1", int(os.environ.get("AFFTOOL_PORT", "5000"))


def port_in_use() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


def wait_health(timeout=20) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://{HOST}:{PORT}/api/health", timeout=1) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(0.3)
    return False


def main() -> int:
    if port_in_use():
        print(f"Cổng {PORT} đang được dùng - AFFtool có thể đã chạy. Mở http://{HOST}:{PORT}")
        webbrowser.open(f"http://{HOST}:{PORT}")
        return 0
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    from app import create_app

    app = create_app()
    threading.Thread(target=lambda: (wait_health() and webbrowser.open(f"http://{HOST}:{PORT}")),
                     daemon=True).start()
    print(f"AFFtool đang chạy tại http://{HOST}:{PORT}  (Ctrl+C để dừng)")
    app.run(host=HOST, port=PORT, debug=False, use_reloader=False)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nĐã dừng AFFtool.")
