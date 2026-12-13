"""Regression: a real, non-mock chat response must synchronize connection state.

Offline stubbed provider transport; no live paid calls.
"""
from __future__ import annotations

import json
import tempfile

from app import create_app
from app.ai import manager as ai_manager
from app.ai import secrets as ai_secrets


class _LiveStubManager:
    def __init__(self):
        self.s = None

    def set_api_key(self, key):
        pass

    def __getitem__(self, key):
        return self.s

    def get(self, key):
        return self.s

    def health(self):
        return {"providers": [{"provider": "genzshop"}], "budget": {}}

    def will_generate(self, *a, **k):
        return True

    def complete(self, *a, **k):
        return ai_manager.AIResult(ok=True, text="AFFTOOL_CHAT_OK", mock=False,
                                   provider="genzshop", model="gemini-4-carbon",
                                   input_tokens=12, output_tokens=4, latency_ms=15,
                                   request_id="chat-req-1")


def _state(c):
    return c.get("/api/ai/status").get_json()["state"]


def _client(tmp_path, monkeypatch, manager=None):
    monkeypatch.setattr(ai_secrets, "SECRET_FILE", str(tmp_path / "secrets" / "key.bin"))
    monkeypatch.setattr(ai_secrets, "load_api_key", lambda *a, **k: "sk-test-key")
    monkeypatch.setattr(ai_secrets, "has_api_key", lambda *a, **k: True)
    app = create_app({"DB_PATH": str(tmp_path / "state.db"),
                      "AI_MANAGER": manager or _LiveStubManager()})
    app.testing = True
    return app.test_client()


def test_chat_ok_synchronizes_verified_state(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    assert _state(c) == "CONFIGURED_NOT_VERIFIED"
    r = c.post("/api/ai/chat", json={"message": "xin chào"})
    assert r.status_code == 200 and r.get_json()["ok"] is True
    s = c.get("/api/ai/status").get_json()
    assert s["state"] == "VERIFIED"
    assert s["label"] == "AI sẵn sàng"
    assert s["live_usable"] is True
    assert s["last_verified_at"]


def test_chat_ok_invalidates_verified_state_on_config_change(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    c.post("/api/ai/chat", json={"message": "xin chào"})
    assert _state(c) == "VERIFIED"
    r = c.post("/api/ai/settings", json={"model": "gemini-4-argon"})
    assert r.get_json()["ok"] is True
    assert _state(c) == "CONFIGURED_NOT_VERIFIED"


def test_chat_ok_with_mock_result_never_verifies(tmp_path, monkeypatch):
    class MockManager(_LiveStubManager):
        def complete(self, *a, **k):
            return ai_manager.AIResult(ok=True, text="mock text", mock=True,
                                       provider="mock", model="mock")
    c = _client(tmp_path, monkeypatch, MockManager())
    r = c.post("/api/ai/chat", json={"message": "xin chào"})
    # Current chat endpoint rejects mock output; even if accepted, state must stay unverified.
    assert r.status_code in (200, 400)
    assert _state(c) in ("CONFIGURED_NOT_VERIFIED", "MOCK_ONLY")
