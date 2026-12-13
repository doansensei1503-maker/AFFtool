"""Offline acceptance for persistent AI result storage and draft linkage."""
from __future__ import annotations

from pathlib import Path

import pytest

from app import create_app
from app.ai import manager as m

ROOT = Path(__file__).resolve().parent.parent


class NoCalls:
    def __init__(self):
        self.calls = []

    def open(self, req, timeout=None):
        self.calls.append(req)
        raise AssertionError("no outbound generation allowed while saving results")


@pytest.fixture()
def app(tmp_path, monkeypatch):
    op = NoCalls()
    monkeypatch.setattr(m, "_opener", op)
    a = create_app({"DB_PATH": str(tmp_path / "results.db")})
    a.testing = True
    a.config["TEST_OPENER"] = op
    conn = a.config["AI_MANAGER"].usage_store._conn_factory()
    conn.execute("INSERT INTO products (name,platform,price,commission_rate,collected_at,last_updated) "
                 "VALUES ('P1','shopee',100000,12.5,'2026-01-01','2026-01-01')")
    conn.commit()
    return a


def test_two_full_reports_reopen_and_create_real_draft(app):
    c = app.test_client()
    long_a = "A" * 9000
    long_b = "B" * 6000
    first = c.post("/api/ai/saved-results", json={
        "title": "Báo cáo A", "content": long_a, "conversation_id": "conv-a",
        "task_id": "task-a", "product_id": "1", "source": "ai_chat",
    }).get_json()
    second = c.post("/api/ai/saved-results", json={
        "title": "Báo cáo B", "content": long_b, "conversation_id": "conv-b",
        "task_id": "task-b", "research_id": "research-b", "source": "research_local",
        "data_version": "v-test",
    }).get_json()
    assert first["ok"] and second["ok"]

    first_id = first["result"]["result_id"]
    second_id = second["result"]["result_id"]
    listed = c.get("/api/ai/saved-results").get_json()["results"]
    assert {r["result_id"] for r in listed} == {first_id, second_id}
    assert sorted(len(r["content"]) for r in listed) == [6000, 9000]
    reopened = c.get("/api/ai/saved-results/" + first_id).get_json()["result"]
    assert reopened["content"] == long_a
    assert reopened["conversation_id"] == "conv-a" and reopened["task_id"] == "task-a"
    assert reopened["product_id"] == "1" and reopened["data_version"]
    assert reopened["created_at"]

    draft = c.post("/api/ai/saved-results/" + first_id + "/to-draft",
                   json={"product_id": "1"}).get_json()
    assert draft["ok"] and draft["product_id"] == 1
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    row = conn.execute("SELECT product_id,script,caption,title,status FROM content_drafts WHERE id=?",
                       (draft["draft_id"],)).fetchone()
    assert row["product_id"] == 1
    assert row["script"] == long_a
    assert row["caption"] == long_a[:1000]
    assert row["status"] == "draft"
    assert app.config["TEST_OPENER"].calls == []


def test_local_report_uses_real_counts_and_partial_label(app):
    c = app.test_client()
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    conn.execute("INSERT INTO reviews (product_id,rating,review_text,collected_at) VALUES (1,5,'review','2026-01-01')")
    conn.execute("INSERT INTO product_history (product_id,price,source,recorded_at) VALUES (1,100000,'capture','2026-01-01')")
    conn.commit()
    out = c.post("/api/research/local-report", json={}).get_json()
    assert out["ok"] and out["data_status"] == "PARTIAL"
    assert out["counts"]["products"] == 1
    assert out["counts"]["reviews"] == 1
    assert out["counts"]["snapshots"] == 1
    assert "PARTIAL" in out["limitation"] or "local" in out["limitation"].lower()


def test_workflow_templates_run_locally_and_persist_full_report(app):
    c = app.test_client()
    broad = c.post("/api/research/workflow", json={"goal": "tìm sản phẩm"})
    assert broad.status_code == 409
    assert broad.get_json()["error_class"] == "SCOPE_SUGGESTION"

    out = c.post("/api/research/workflow", json={
        "goal": "Tìm sản phẩm tiềm năng từ dữ liệu đã lưu",
        "scope_confirmed": True, "request_id": "wf-1"}).get_json()
    assert out["ok"] and out["template_key"] == "find_products"
    assert out["data_status"] == "PARTIAL" and out["data_version"]
    assert "Nhu cầu 25%" in out["content"] and "KHÔNG" in out["content"]
    assert app.config["TEST_OPENER"].calls == []
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    row = conn.execute("SELECT source,research_id,content FROM ai_saved_results WHERE result_id=?",
                       (out["result_id"],)).fetchone()
    assert row["source"] == "workflow:find_products"
    assert row["research_id"] == out["research_id"]
    assert row["content"] == out["content"] and len(row["content"]) > 300
    task = conn.execute("SELECT status,progress FROM agent_tasks WHERE id=?", (out["task_id"],)).fetchone()
    assert task["status"] == "done" and task["progress"] == 100
