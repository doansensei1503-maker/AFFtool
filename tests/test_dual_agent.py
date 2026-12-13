"""Directive 019: dual-agent registry, zero-token routing and model binding tests."""
from __future__ import annotations

import json
import tempfile

from app import create_app
from app.ai import dual_agent as dual


def test_agent_registry_is_independent_and_distinct():
    fast = dual.resolve(dual.AGENT_FAST)
    research = dual.resolve(dual.AGENT_RESEARCH)
    assert fast.agent_id != research.agent_id
    assert fast.model != research.model
    assert fast.model == dual.FAST_MODEL_DEFAULT
    assert research.model == dual.RESEARCH_MODEL_DEFAULT
    assert fast.instructions != research.instructions
    assert fast.max_output_tokens < research.max_output_tokens
    assert fast.timeout_s < research.timeout_s
    assert fast.tools != research.tools


def test_custom_model_binding_is_per_agent():
    fast = dual.resolve(dual.AGENT_FAST, {"fast_model": "gemini-3.8-flash"})
    research = dual.resolve(dual.AGENT_RESEARCH, {"research_model": "gemini-4-argon"})
    assert fast.model == "gemini-3.8-flash"
    assert research.model == "gemini-4-argon"


def test_zero_token_local_router():
    assert dual.route("/calc 12 * 5").execution == "LOCAL"
    assert dual.route("hoa hồng 12% của 500000").execution == "LOCAL"
    assert dual.route("Viết caption TikTok").agent_id == dual.AGENT_FAST
    deep = dual.route("Nghiên cứu thị trường", "deep_research")
    assert deep.agent_id == dual.AGENT_RESEARCH
    assert deep.public()["llm_calls_for_routing"] == 0
    image = dual.route("Tạo ảnh", "image")
    assert image.execution == "IMAGE" and image.agent_id is None


def test_bounded_handoff_drops_full_history():
    handoff = dual.bounded_handoff(
        goal="x" * 1000, scope={"scope": "y" * 1000}, data={"data": "z" * 1000},
        results="r" * 2000, remaining="", constraints="", budget_tokens=1200)
    # Handoff carries only selected slices, never the full history/payload.
    assert len(handoff["objective"]) == 400
    assert len(handoff["results"]) == 600
    assert len(handoff["data"]) == 600
    assert handoff["remaining_budget_tokens"] == 1200


def test_chat_route_and_model_binding_payload(monkeypatch):
    """Offline transport: fast chat must send the fast model, research the research model."""
    from app.ai import manager as m

    class Resp:
        def __init__(self, model):
            self.model = model

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return json.dumps({"content": [{"type": "text", "text": "OK"}],
                               "model": self.model,
                               "usage": {"input_tokens": 10, "output_tokens": 5}}).encode()

    class Opener:
        def __init__(self):
            self.calls = []

        def open(self, req, timeout=None):
            self.calls.append(json.loads(req.data))
            return Resp(json.loads(req.data)["model"])

    app = create_app({"DB_PATH": tempfile.mkdtemp() + "/dual.db"})
    app.testing = True
    with app.app_context():
        app.config["AI_MANAGER"].get("genzshop").set_api_key("sk-offline")
    op = Opener()
    monkeypatch.setattr(m, "_opener", op)
    client = app.test_client()
    fast = client.post("/api/ai/chat", json={
        "message": "Viết caption ngắn", "contexts": [], "request_id": "fast-1"}).get_json()
    research = client.post("/api/ai/chat", json={
        "message": "Nghiên cứu thị trường", "mode": "deep_research",
        "contexts": [], "request_id": "research-1"}).get_json()
    assert fast["ok"] and research["ok"]
    assert fast["agent_id"] == dual.AGENT_FAST
    assert research["agent_id"] == dual.AGENT_RESEARCH
    assert fast["agent_name"] == "Hỏi AI"
    assert research["agent_name"] == "Nghiên cứu sâu"
    assert fast["route"]["llm_calls_for_routing"] == 0
    assert research["route"]["execution"] == "RESEARCH"
    sent_models = [call["model"] for call in op.calls]
    assert dual.FAST_MODEL_DEFAULT in sent_models
    assert dual.RESEARCH_MODEL_DEFAULT in sent_models
    assert sent_models[0] != sent_models[1]


def test_local_routing_sends_no_paid_request(monkeypatch):
    from app.ai import manager as m

    def forbidden(*a, **k):
        raise AssertionError("local routing must not call the gateway")

    monkeypatch.setattr(m.GenzShopProvider, "complete", forbidden)
    app = create_app({"DB_PATH": tempfile.mkdtemp() + "/dual-local.db"})
    app.testing = True
    client = app.test_client()
    out = client.post("/api/ai/chat", json={
        "message": "hoa hồng 12% của 500000", "contexts": []}).get_json()
    assert out["ok"] and out["local_only"] is True
    assert out["input_tokens"] == 0 and out["output_tokens"] == 0
