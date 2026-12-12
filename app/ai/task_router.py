"""Local task router + context budget (Next Generation directive §6).

Rules first, LLM second. No LLM call is made to decide whether a simple
calculation/filter needs an LLM — that decision is deterministic here.
"""
from __future__ import annotations

import json
import re

from app.ai.manager import ai_task_key

MAX_HISTORY_MESSAGES = 4          # recent turns only, never full history
EST_CHARS_PER_TOKEN = 2.5         # conservative for Vietnamese/CJK text


def estimate_tokens(text: str) -> int:
    return max(1, int(len(text or "") / EST_CHARS_PER_TOKEN) + 1)


def task_kind(message: str) -> str:
    """Deterministic classification — no extra model call."""
    m = message.strip().lower()
    if m.startswith("/calc ") or re.match(r"^\d+[\s\+\-\*\/\d\.,%()]+$", m):
        return "LOCAL_ONLY"
    if any(k in m for k in ("tính ", "tỷ lệ", "hoa hồng là", "bao nhiêu tiền", "lợi nhuận là")):
        return "HYBRID"
    return "AI_REQUIRED"


def try_local(message: str, conn, conversation_id=None, product_id=None) -> str | None:
    """Answer deterministic arithmetic/queries locally. Never bills the gateway."""
    if task_kind(message) != "LOCAL_ONLY":
        return None
    expr = message.strip()[6:].strip() if message.strip().lower().startswith("/calc ") else message.strip()
    # Whitelist characters only — no eval of arbitrary code.
    if not re.fullmatch(r"[0-9\s\+\-\*\/\.\(\)%]+", expr):
        return "Biểu thức không hợp lệ (chỉ hỗ trợ số và + - * / . % ( ))."
    try:
        # % handled as /100 prefix replacement for simple "10% của 500" patterns.
        e = expr.replace(",", ".")
        if "của" in e:
            return None
        value = eval(e, {"__builtins__": {}}, {})  # noqa: S307 - strict char whitelist above
        return f"Kết quả tính locals: {value:,.4f} (không gọi AI, không tiêu thụ token)."
    except Exception:
        return "Không tính được biểu thức. Hãy kiểm tra lại."


def recent_history(conn, conversation_id, max_messages=MAX_HISTORY_MESSAGES) -> str:
    """Only the last N messages — never the full stored history."""
    if not conversation_id:
        return ""
    try:
        rows = conn.execute(
            "SELECT role, content FROM (SELECT role, content FROM ai_messages "
            "WHERE conversation_id=? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
            (conversation_id, max_messages)).fetchall()
        return "\n".join(f"{r['role']}: {str(r['content'])[:500]}" for r in rows)
    except Exception:
        return ""


def trim_context(parts: list[str], budget: int) -> tuple[str, bool]:
    """Keep the most relevant (last) context blocks within `budget` tokens.

    Returns (joined_text, truncated). Never silently drops a block without
    flagging truncation to the caller.
    """
    kept, used, truncated = [], 0, False
    for part in reversed(parts):
        n = estimate_tokens(part)
        if used + n > budget:
            truncated = True
            continue
        kept.insert(0, part)
        used += n
    return "\n".join(kept), truncated


def compact_product(product: dict, question: str) -> dict:
    """Field-level retrieval: only fields relevant to the question."""
    q = question.lower()
    if any(k in q for k in ("hoa hồng", "commission", "giá", "price")):
        keys = ("name", "price", "commission_rate", "commission_amount", "discount")
    elif any(k in q for k in ("review", "đánh giá", "rating")):
        keys = ("name", "rating", "review_count", "return_risk", "seller_trust")
    elif any(k in q for k in ("lợi nhuận", "profit", "lãi")):
        keys = ("name", "price", "cost", "commission_rate", "commission_amount")
    else:
        keys = ("name", "category", "platform", "price", "commission_rate",
                "rating", "review_count", "data_status", "confidence")
    return {k: product[k] for k in keys if product.get(k) is not None}


def idem_key(scope: str, payload: str) -> str:
    return ai_task_key(scope + "|" + payload, version="ng1")
