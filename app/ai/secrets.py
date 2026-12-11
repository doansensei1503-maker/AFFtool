"""Secure secret storage for the AI API key.

On Windows: DPAPI (CurrentUser scope) via ctypes, so the key is encrypted with
the logged-in user's profile and never stored in plaintext or in the repo.
Fallback (non-Windows / DPAPI failure): file with 0600 permissions.

The plaintext key is NEVER logged, printed or returned by the API.
"""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import os
import stat

SECRET_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "data", "secrets")
SECRET_FILE = os.path.join(SECRET_DIR, "genzshop_api_key.bin")

_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
    buf = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _dpapi_available() -> bool:
    return os.name == "nt"


def _dpapi_encrypt(data: bytes) -> bytes:
    blob_in, _keep = _blob(data)
    blob_out = _DataBlob()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(blob_in), "AFFtool", None, None, None,
        _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out))
    if not ok:
        raise OSError("CryptProtectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _dpapi_decrypt(data: bytes) -> bytes:
    blob_in, _keep = _blob(data)
    blob_out = _DataBlob()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None,
        _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out))
    if not ok:
        raise OSError("CryptUnprotectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def save_api_key(key: str, path: str = SECRET_FILE, allow_plaintext: bool = False) -> str:
    """Store key securely. Returns storage backend name.

    On Windows this always uses DPAPI. The plaintext-file fallback is only
    used when explicitly allowed (non-Windows dev), never silently.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    raw = key.strip().encode("utf-8")
    if _dpapi_available():
        try:
            payload = b"DPAPI1:" + base64.b64encode(_dpapi_encrypt(raw))
            backend = "dpapi"
        except OSError:
            if not allow_plaintext:
                raise
            payload = b"PLAIN1:" + base64.b64encode(raw)
            backend = "file"
    else:
        if not allow_plaintext:
            raise OSError("DPAPI unavailable and plaintext storage not allowed")
        payload = b"PLAIN1:" + base64.b64encode(raw)
        backend = "file"
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(payload)
    os.replace(tmp, path)
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    return backend


def load_api_key(path: str = SECRET_FILE) -> str:
    """Return key or '' (never raises)."""
    try:
        with open(path, "rb") as fh:
            payload = fh.read()
    except OSError:
        return ""
    try:
        if payload.startswith(b"DPAPI1:"):
            return _dpapi_decrypt(base64.b64decode(payload[7:])).decode("utf-8")
        if payload.startswith(b"PLAIN1:"):
            return base64.b64decode(payload[7:]).decode("utf-8")
    except Exception:  # noqa: BLE001
        return ""
    return ""


def delete_api_key(path: str = SECRET_FILE) -> bool:
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def has_api_key(path: str = SECRET_FILE) -> bool:
    return bool(load_api_key(path))


def mask(key: str) -> str:
    """Never reveal more than a hint."""
    if not key:
        return ""
    return "••••••••" + key[-4:] if len(key) >= 8 else "••••"
