"""Milestone 3 — AI Workspace CRUD and context inspector tests."""
import pytest
from app import create_app

@pytest.fixture()
def c(tmp_path):
    a = create_app({"DB_PATH": str(tmp_path / "w.db")})
    a.testing = True
    return a.test_client()

def test_conversation_rename_search_archive_restore_delete(c):
    conv = c.post("/api/ai/conversations", json={"title": "Nghiên cứu nồi chiên"}).get_json()
    cid = conv["id"]
    r = c.post(f"/api/ai/conversations/{cid}/rename", json={"title": "Kịch bản nồi chiên"}).get_json()
    assert r["ok"] and r["title"] == "Kịch bản nồi chiên"
    found = c.get("/api/ai/conversations?q=kịch%20bản").get_json()
    assert any(x["id"] == cid for x in found)
    assert c.post(f"/api/ai/conversations/{cid}/archive", json={}).get_json()["archived"] == 1
    assert not any(x["id"] == cid for x in c.get("/api/ai/conversations").get_json())
    assert any(x["id"] == cid for x in c.get("/api/ai/conversations?archived=1").get_json())
    assert c.post(f"/api/ai/conversations/{cid}/archive", json={"restore": True}).get_json()["archived"] == 0
    assert c.delete(f"/api/ai/conversations/{cid}").status_code == 400  # no confirmation
    assert c.delete(f"/api/ai/conversations/{cid}", json={"confirm": True}).get_json()["ok"] is True
    assert all(x["id"] != cid for x in c.get("/api/ai/conversations").get_json())

def test_context_preview_has_no_generation(c, monkeypatch):
    from app.ai import manager as m
    def fail(*a, **k): pytest.fail("context preview must not call AI")
    monkeypatch.setattr(m.AIProviderManager, "complete", fail)
    r = c.post("/api/ai/context-preview", json={"message": "hoa hồng của sản phẩm", "contexts": []}).get_json()
    assert r["ok"] and r["est_input_tokens"] > 0 and "hoa hồng" in r["preview"]

def test_history_retrieval_finds_old_decision(tmp_path):
    from app.db import connect, init_db
    from app.ai.task_router import recent_history
    path = str(tmp_path / "h.db")
    init_db(path)
    conn = connect(path)
    cid = 1
    conn.execute("INSERT INTO ai_conversations (id,title) VALUES (1,'c')")
    conn.execute("INSERT INTO ai_messages (conversation_id,role,content) VALUES (1,'user','quyết định dùng hoa hồng 12%')")
    for i in range(6):
        conn.execute("INSERT INTO ai_messages (conversation_id,role,content) VALUES (1,'user',?)", (f"câu {i}",))
    conn.commit()
    hist = recent_history(conn, cid, "hoa hồng 12%")
    assert "quyết định dùng hoa hồng" in hist
