"""Offline benchmark: prompt/payload size before vs after context optimization.

No live API calls. Uses a representative product row from the local DB copy
and the exact prompt builders (old inline analyze prompt vs new compact path).
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app.ai.manager import ai_task_key
from app.ai.task_router import compact_product, estimate_tokens, trim_context

app = create_app()
c = app.test_client()
products = c.get("/api/products").get_json()
p = products[0] if products else {"name": "Nồi chiên không dầu", "price": 990000,
    "commission_rate": 12, "rating": 4.7, "review_count": 800}

# OLD path: _enrich() + full dict in prompt (exact legacy code shape).
old_product = dict(p)  # legacy inline prompt embedded the full enriched row
old_prompt = (
    "Bạn là chuyên gia nghiên cứu thị trường affiliate cho thương hiệu Món Đáng Mua.\n"
    "Câu hỏi: hoa hồng của sản phẩm này là bao nhiêu?\n"
    f"Dữ liệu sản phẩm: {old_product}\n"
    "Chỉ kết luận dựa trên dữ liệu có sẵn. Không bịa số liệu. Trả lời bằng tiếng Việt ngắn gọn.")

# NEW path: field-level retrieval for the same question.
new_ctx = compact_product(old_product, "hoa hồng của sản phẩm này là bao nhiêu?")
new_prompt = ("Bạn là trợ lý AI của AFFtool cho thương hiệu Món Đáng Mua. "
              "Trả lời tiếng Việt, ngắn gọn, chỉ dựa trên dữ liệu được cung cấp.\n\n"
              "Dữ liệu được người dùng cho phép:\n" + json.dumps(new_ctx, ensure_ascii=False) +
              "\n\nCâu hỏi: hoa hồng của sản phẩm này là bao nhiêu?")

old_est, new_est = estimate_tokens(old_prompt), estimate_tokens(new_prompt)
old_bytes, new_bytes = len(old_prompt.encode()), len(new_prompt.encode())
print("old_prompt_bytes:", old_bytes, "estimated_input_tokens:", old_est)
print("new_prompt_bytes:", new_bytes, "estimated_input_tokens:", new_est)
print("bytes reduction: %.1f%%" % (100 * (1 - new_bytes / max(1, old_bytes))))
print("token estimate reduction: %.1f%%" % (100 * (1 - new_est / max(1, old_est))))
print("cache key stable:", ai_task_key(new_prompt) == ai_task_key(new_prompt))
# Chatty history (4 recent turns) vs hypothetical full history (40 turns).
recent = "\n".join(f"user: câu {i}\nassistant: trả lời {i}" for i in range(4))
full = "\n".join(f"user: câu {i}\nassistant: trả lời {i}" for i in range(40))
print("history recent tokens:", estimate_tokens(recent), "full tokens:", estimate_tokens(full))
