import sys
sys.path.insert(0, ".")
from app import create_app
a = create_app()
c = a.test_client()
conv = c.post("/api/ai/conversations", json={"title": "Live test"}).get_json()
print("conversation id:", conv.get("id"))
r = c.post("/api/ai/chat", json={"message": "Chỉ trả lời đúng: AFFTOOL_CHAT_OK",
                                "conversation_id": conv["id"], "contexts": []})
j = r.get_json()
print("HTTP", r.status_code, "ok:", j.get("ok"), "model:", j.get("model"))
print("text:", repr(str(j.get("text"))[:80]), "tokens:", j.get("input_tokens"), j.get("output_tokens"))
print("history:", len(c.get("/api/ai/conversations/%s/messages" % conv["id"]).get_json()))
