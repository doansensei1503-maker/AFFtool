"""AFFtool NextGen — comprehensive OFFLINE token/behavior benchmark.

No live API calls. Uses the same local dataset for baseline (full enriched
product + full history + uncached) and current path (compact retrieval,
local router, idempotency ledger, activation probe guard).
Run: py scripts/benchmark_tokens.py
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app.ai import manager as m
from app.ai.task_router import compact_product, estimate_tokens, task_kind, trim_context

app = create_app({"DB_PATH": os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                          "..", "data", "affiliate.db")})
# Offline benchmark: never use real credentials from the user database.
app.config["AI_MANAGER"].get("genzshop").set_api_key("sk-offline-benchmark")
c = app.test_client()
products = c.get("/api/products").get_json()
p = products[0] if products else {"name": "Nồi chiên không dầu", "price": 990000,
    "commission_rate": 12, "rating": 4.7, "review_count": 800, "return_risk": 0.1,
    "seller_trust": 0.8, "category": "nhà bếp", "platform": "tiktok"}

SYS = "Bạn là AFFtool AI. Trả lời tiếng Việt, ngắn gọn."
SCENARIOS = [
    ("chat short", "Chào bạn", "AI_REQUIRED", ["name"]),
    ("chat multi-turn", "Như mình đã hỏi trước đó, hoa hồng là bao nhiêu?", "AI_REQUIRED", ["name", "commission_rate"]),
    ("commission calc", "hoa hồng 12% của 500000", "LOCAL_ONLY", []),
    ("profit calc", "lợi nhuận 500000 với hoa hồng 12% và chi phí 20000", "LOCAL_ONLY", []),
    ("product lookup", "tra cứu sản phẩm này", "AI_REQUIRED", ["name", "category", "platform", "price"]),
    ("product analysis", "phân tích sản phẩm", "AI_REQUIRED", ["name", "price", "commission_rate", "rating", "review_count"]),
    ("review analysis", "đánh giá review thế nào", "AI_REQUIRED", ["name", "rating", "review_count", "return_risk", "seller_trust"]),
    ("comparison", "so sánh 3 sản phẩm", "AI_REQUIRED", ["name", "price", "commission_rate", "rating"]),
    ("script writing", "viết kịch bản TikTok", "AI_REQUIRED", ["name"]),
    ("content plan", "tạo kế hoạch nội dung", "AI_REQUIRED", ["name", "category"]),
    ("multi-step", "tính hoa hồng rồi viết kịch bản", "HYBRID", ["name", "commission_rate"]),
    ("activation probe", "Reply exactly: AFFTOOL_OK", "AI_REQUIRED", []),
]

def baseline_prompt(question, turn_count):
    hist = "\n".join(f"user: câu {i}\nassistant: trả lời {i}" for i in range(turn_count))
    return (SYS + "\nCâu hỏi: " + question + "\nDữ liệu đầy đủ: " + json.dumps(p, ensure_ascii=False, default=str)
            + "\nLịch sử đầy đủ: " + hist)

def new_prompt(question, turn_count, keys):
    ctx = compact_product(p, question) if keys else {}
    hist = "\n".join(f"user: câu {i}\nassistant: trả lời {i}" for i in range(min(turn_count, 4)))
    body = SYS + "\n" + json.dumps(ctx, ensure_ascii=False, default=str) + "\n" + hist + "\nCâu hỏi: " + question
    return trim_context([body], 8000)[0]

print(f"{'scenario':22} {'old tok':>8} {'new tok':>8} {'reduce':>8} {'kind':>12}")
tot_old = tot_new = 0
for name, question, kind, keys in SCENARIOS:
    turns = 40 if name == "chat multi-turn" else 4
    old = baseline_prompt(question, turns)
    new = new_prompt(question, turns, keys)
    o, n = estimate_tokens(old), estimate_tokens(new)
    tot_old += o; tot_new += n
    print(f"{name:22} {o:8} {n:8} {100*(1-n/max(1,o)):7.1f}% {kind:>12}")

# Runtime measurements: local-only latency, cache hit, outbound count, mismatch guard.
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
orig_opener = m._opener
m._opener = Opener()

t0 = time.perf_counter()
r1 = c.post("/api/ai/chat", json={"message": "Chào", "contexts": [], "request_id": "bench-dup", "task_id": "bench-dup-task"}).get_json()
first_ms = (time.perf_counter() - t0) * 1000
t0 = time.perf_counter()
r2 = c.post("/api/ai/chat", json={"message": "Chào", "contexts": [], "request_id": "bench-dup", "task_id": "bench-dup-task"}).get_json()
second_ms = (time.perf_counter() - t0) * 1000

local_body = {"message": "hoa hồng 12% của 500000", "contexts": []}
t0 = time.perf_counter()
lr = c.post("/api/ai/chat", json=local_body).get_json()
local_ms = (time.perf_counter() - t0) * 1000
m._opener = orig_opener

print("\n--- runtime (offline, stubbed transport) ---")
print("outbound calls for 2 identical submits:", len(calls), "(expect 1)")
print("duplicate_suppressed:", bool(r2.get("duplicate_suppressed")))
print("first submit ms: %.1f | duplicate submit ms: %.1f | local preprocessing ms: %.1f" % (first_ms, second_ms, local_ms))
print("local-only answer ok:", bool(lr.get("local_only")))
print("usage_mismatch guard flags anomaly:", m.usage_mismatch(1200, {"input_tokens": 70000, "output_tokens": 30000}))
print("total estimated tokens: baseline=%d new=%d (%.1f%% reduction)" %
      (tot_old, tot_new, 100 * (1 - tot_new / max(1, tot_old))))
print("ALL METRICS OFFLINE — actual tokens/cost/latency/live quality require authorized live run.")


