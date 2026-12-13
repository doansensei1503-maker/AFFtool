"""Launch the AFFtool local server on 127.0.0.1 and open the browser.

- Verifies /api/health identity (app + version) before opening the browser,
  so a foreign process on the port is never mistaken for AFFtool.
- Writes logs/afftool.pid so stop_afftool.bat stops ONLY this process.
- Refuses a second instance when the PID file shows a live AFFtool.
"""
import json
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
PID_FILE = os.path.join(ROOT, "logs", "afftool.pid")
HEALTH_URL = f"http://{HOST}:{PORT}/api/health"


def force_utf8_console() -> None:
    """Windows consoles/redirected pipes often default to cp1252/cp437.

    Our operator-facing messages are Vietnamese; without this, printing them
    would raise UnicodeEncodeError and abort the launcher AFTER the PID file is
    written (leaving a stale lock). Reconfigure with errors="replace" so the
    launcher never dies because of console encoding.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass


def port_in_use() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


def fetch_health(timeout=1):
    with urllib.request.urlopen(HEALTH_URL, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8", "replace"))


def is_afftool(timeout=1) -> bool:
    try:
        status, data = fetch_health(timeout)
        # Identity, not just "something answers": our app name, DB and runtime.
        return (status == 200 and isinstance(data, dict) and data.get("app") == "afftool"
                and isinstance(data.get("database"), dict) and isinstance(data.get("runtime"), dict))
    except Exception:
        return False


def pid_alive(pid: int) -> bool:
    """Check a PID without signalling it.

    ``os.kill(pid, 0)`` is a POSIX probe that can be interpreted as a signal
    request on Windows and is unsafe under PID reuse. On Windows we inspect
    process metadata with the Win32 API (no termination, no signalling).
    """
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenProcess.restype = wintypes.HANDLE
            k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            k32.CloseHandle.argtypes = (wintypes.HANDLE,)
            handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not handle:
                return False
            try:
                code = wintypes.DWORD()
                ok = k32.GetExitCodeProcess(handle, ctypes.byref(code))
                return bool(ok and code.value == 259)  # STILL_ACTIVE
            finally:
                k32.CloseHandle(handle)
        except (OSError, AttributeError, ValueError):
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def existing_pid():
    try:
        with open(PID_FILE, encoding="utf-8") as fh:
            return int(fh.read().strip())
    except (OSError, ValueError):
        return None


def write_pid():
    os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
    with open(PID_FILE, "w", encoding="ascii") as fh:
        fh.write(str(os.getpid()))


def remove_pid():
    try:
        os.remove(PID_FILE)
    except OSError:
        pass


def wait_health(timeout=20) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if is_afftool(1):
            return True
        time.sleep(0.3)
    return False


def main() -> int:
    force_utf8_console()
    pid = existing_pid()
    if pid and pid_alive(pid) and is_afftool(1):
        print(f"AFFtool đã chạy (PID {pid}). Mở http://{HOST}:{PORT}")
        webbrowser.open(f"http://{HOST}:{PORT}")
        return 0
    if port_in_use() and is_afftool(1):
        print(f"Cổng {PORT} đang phục vụ AFFtool. Mở http://{HOST}:{PORT}")
        webbrowser.open(f"http://{HOST}:{PORT}")
        return 0
    if port_in_use():
        print(f"ERROR: cổng {PORT} bị chiếm bởi tiến trình khác (không phải AFFtool). Không mở trình duyệt nhầm; hãy dừng tiến trình đó hoặc đổi AFFTOOL_PORT.")
        return 1
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    write_pid()
    try:
        from app import create_app
        app = create_app()
        threading.Thread(target=lambda: (wait_health() and webbrowser.open(f"http://{HOST}:{PORT}")),
                         daemon=True).start()
        print(f"AFFtool đang chạy tại http://{HOST}:{PORT} (PID {os.getpid()}); Ctrl+C để dừng")
        app.run(host=HOST, port=PORT, debug=False, use_reloader=False)
    finally:
        if existing_pid() == os.getpid():
            remove_pid()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nĐã dừng AFFtool.")
