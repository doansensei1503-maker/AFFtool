"""Next Generation Milestone 1-2 tests — token/budget/single-flight."""
from __future__ import annotations

import json

import pytest

from app import create_app
from app.ai import manager as m
from app.ai.task_router import estimate_tokens, task_kind, try_local, trim_context


@pytest.fixture()
def c(tmp_path):
    a = create_app({"DB_PATH": str(tmp_path / "t.db")})
    a.testing = True
    with a.app_context():
        p = a.config["AI_MANAGER"].get("genzshop")
        if p: p.set_api_key("sk-test")
    return a.test_client()


def test_local_task_never_calls_manager(c, monkeypatch):
    called = []
    orig = m.AIProviderManager.complete
    def spy(self, prompt, **kw): called.append(prompt); return orig(self, prompt, **kw)
    monkeypatch.setattr(m.AIProviderManager, "complete", spy)
    r = c.post("/api/ai/chat", json={"message": "/calc 12 * 5", "contexts": []}).get_json()
    assert r["ok"] is True and r["local_only"] is True and not called


def test_manager_full_payload_cap_blocks_outbound(c, monkeypatch):
    """Cap applies to the FINAL prompt, not just the context slice."""
    manager = c.application.config["AI_MANAGER"]
    provider = manager.get("genzshop")
    assert provider is not None
    calls = []
    def forbidden(*a, **kw):
        calls.append(True)
        raise AssertionError("provider must not be called")
    monkeypatch.setattr(provider, "complete", forbidden)
    r = manager.complete("system " + "x" * 2000, prefer="genzshop",
                         max_input_tokens=10, allow_fallback=False)
    assert r.ok is False and r.error_class == "TOKEN_LIMIT" and calls == []


def test_chat_idempotency_suppresses_duplicate(c, monkeypatch):
    """Same request_id + payload -> one outbound call, second suppressed."""
    calls = []
    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1):
            return json.dumps({"content": [{"type": "text", "text": "OK"}],
                               "model": "gemini-4-carbon", "usage": {"input_tokens": 5, "output_tokens": 2}}).encode()
    class Opener:
        def open(self, req, timeout=None):
            calls.append(req); return Resp()
    monkeypatch.setattr(m, "_opener", Opener())
    body = {"message": "Xin chào", "contexts": [], "request_id": "dup-1"}
    r1 = c.post("/api/ai/chat", json=body).get_json()
    r2 = c.post("/api/ai/chat", json=body).get_json()
    assert r1["ok"] is True and r2.get("duplicate_suppressed") is True
    assert len(calls) == 1


def test_budget_blocks_when_input_tokens_exceed(c, monkeypatch):
    """Input token cap is enforced BEFORE any outbound call."""
    called = []
    p = m.GenzShopProvider("https://1gw.gwai.cloud", "m", "sk-x")
    monkeypatch.setattr(p, "complete", lambda *a, **k: called.append(1) or m.AIResult(ok=True, text="x"))
    mg = m.AIProviderManager(providers=[p], usage_store=None,
                             daily_input_token_limit=10, max_retries=0)
    r = mg.complete("x" * 100, max_tokens=10)
    assert r.ok is False and r.error == "daily_input_token_limit" and not called


def test_usage_mismatch_flag():
    assert m.usage_mismatch(16, {"input_tokens": 70000, "output_tokens": 238}) is True
    assert m.usage_mismatch(1200, {"input_tokens": 100, "output_tokens": 30000}) is True
    assert m.usage_mismatch(1200, {"input_tokens": 100, "output_tokens": 300}) is False


def test_estimate_and_task_kind():
    assert estimate_tokens("abcdefghij") >= 4
    assert task_kind("/calc 1+1") == "LOCAL_ONLY"
    assert task_kind("Viết kịch bản TikTok") == "AI_REQUIRED"


def test_trim_context_flags_truncation():
    out, truncated = trim_context(["a" * 100, "b" * 100], budget=20)
    assert truncated is True and len(out) < 200


def test_eco_output_cap(c, monkeypatch):
    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1):
            return json.dumps({"content": [{"type": "text", "text": "OK"}],
                               "model": "gemini-4-carbon", "usage": {}}).encode()
    seen = []
    class Opener:
        def open(self, req, timeout=None):
            seen.append(json.loads(req.data)); return Resp()
    monkeypatch.setattr(m, "_opener", Opener())
    r = c.post("/api/ai/chat", json={"message": "Chào", "contexts": [], "max_tokens": 5000}).get_json()
    assert r["ok"] is True and r["max_tokens"] <= 800
    assert all(x["max_tokens"] <= 800 for x in seen)


def test_no_generation_on_navigation(c, monkeypatch):
    """Opening dashboard/switching tabs never calls the gateway."""
    called = []
    orig = m.GenzShopProvider.complete
    def spy(self, *a, **k): called.append(1); return orig(self, *a, **k)
    monkeypatch.setattr(m.GenzShopProvider, "complete", spy)
    for p in ("/", "/api/dashboard", "/api/products", "/api/health", "/api/ai/status"):
        c.get(p)
    assert not called


def test_natural_vietnamese_commission_is_local(c, monkeypatch):
    called = []
    orig = m.AIProviderManager.complete
    def spy(self, prompt, **kw): called.append(prompt); return orig(self, prompt, **kw)
    monkeypatch.setattr(m.AIProviderManager, "complete", spy)
    r = c.post("/api/ai/chat", json={"message": "hoa hồng 12% của 500000", "contexts": []}).get_json()
    assert r["local_only"] is True and "60.000" in r["text"] and not called


def test_natural_vietnamese_profit_is_local(c, monkeypatch):
    called = []
    orig = m.AIProviderManager.complete
    def spy(self, prompt, **kw): called.append(prompt); return orig(self, prompt, **kw)
    monkeypatch.setattr(m.AIProviderManager, "complete", spy)
    r = c.post("/api/ai/chat", json={"message": "lợi nhuận 500000 với hoa hồng 12% và chi phí 20000", "contexts": []}).get_json()
    assert r["local_only"] is True and "40.000" in r["text"] and not called


def test_activation_probe_goes_through_budget_guard(c):
    from app.ai.manager import AIProviderManager, AIResult
    class P:
        name = "genzshop"
        def complete(self, prompt, max_tokens=16):
            pytest.fail("probe must be blocked by budget guard")
    mg = AIProviderManager(providers=[P()], usage_store=None,
                           daily_input_token_limit=1, max_retries=0)
    r = mg.complete_probe(P(), "hello world", max_tokens=16)
    assert r.ok is False and r.error == "daily_input_token_limit"
