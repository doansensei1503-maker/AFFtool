"""Import Claude Code settings.json — Mode B (Directive 018 Addendum §V).

Extracts ONLY supported connection fields from the `env` object the user
explicitly selected. Never scans directories, never reads conversations, never
writes the source file, never persists plaintext keys.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from app.ai.secrets import mask

ALLOWED_FIELDS = {
    "ANTHROPIC_AUTH_TOKEN": "api_key",
    "ANTHROPIC_BASE_URL": "base_url",
    "API_TIMEOUT_MS": "timeout_ms",
    # Model aliases are SHOWN for confirmation, never copied silently as the
    # AFFtool model (gateways may report different IDs).
    "ANTHROPIC_DEFAULT_OPUS_MODEL": "alias_opus",
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "alias_sonnet",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL": "alias_haiku",
}
MODEL_ALIAS_FIELDS = {"alias_opus", "alias_sonnet", "alias_haiku"}


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12] if value else ""


def import_claude_settings(path: str, *, max_bytes: int = 256_000) -> dict:
    """Parse a user-selected settings.json and return a REDACTED preview.

    The returned dict NEVER contains the plaintext API key. The caller must
    pass the key separately (from the in-memory request) into save flow.
    """
    p = Path(path)
    if not p.is_file():
        return {"ok": False, "error": "File không tồn tại", "fields": {}}
    try:
        if p.stat().st_size > max_bytes:
            return {"ok": False, "error": "File quá lớn", "fields": {}}
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": f"Không đọc được JSON: {type(exc).__name__}", "fields": {}}
    if not isinstance(data, dict):
        return {"ok": False, "error": "settings.json phải là JSON object", "fields": {}}
    env = data.get("env")
    if not isinstance(env, dict):
        return {"ok": False, "error": "Không tìm thấy object 'env'", "fields": {}}

    fields: dict = {}
    for src, dest in ALLOWED_FIELDS.items():
        v = env.get(src)
        if v is None:
            continue
        if not isinstance(v, (str, int, float)):
            continue
        v = str(v).strip()
        if not v:
            continue
        if dest == "api_key":
            fields[dest] = {"masked": mask(v), "fingerprint": fingerprint(v),
                            "length": len(v), "_plaintext": v}  # in-memory only
        elif dest == "base_url":
            fields[dest] = {"value": v, "host": _host(v)}
        elif dest == "timeout_ms":
            fields[dest] = {"value": v, "seconds": _ms_to_seconds(v)}
        else:
            fields[dest] = {"value": v}

    redacted = {k: ({kk: vv for kk, vv in v.items() if kk != "_plaintext"}
                    if isinstance(v, dict) else v) for k, v in fields.items()}
    return {"ok": True, "source": p.name, "fields": redacted,
            "_plaintext_key": fields.get("api_key", {}).get("_plaintext", "")}


def _host(url: str) -> str:
    try:
        from urllib.parse import urlparse
        return urlparse(url.strip()).hostname or ""
    except Exception:
        return ""


def _ms_to_seconds(v: str) -> float | None:
    try:
        n = float(v)
        return round(n / 1000.0, 1) if n >= 1000 else None
    except ValueError:
        return None
