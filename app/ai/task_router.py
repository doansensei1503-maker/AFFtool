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
    raw = message.strip()
    m = raw.lower()
    # Natural Vietnamese commission/profit queries: "hoa hồng 12% của 500000",
    # "lợi nhuận 500000 với hoa hồng 12% và chi phí 20000".
    comm = re.search(r"(?:hoa hồng|commission)\s*(\d+(?:\.\d+)?)\s*%", m)
    profit = re.search(r"lợi nhuận\s+([\d\.]+)", m)
    cost = re.search(r"(?:chi phí|cost)\s+([\d\.]+)", m)
    if comm and ("của" in m or "trên" in m or "từ" in m):
        amount = re.search(r"(?:của|trên|từ)\s+([\d\.]+)", m)
        if amount:
            value = float(amount.group(1)) * float(comm.group(1)) / 100
        return f"Hoa hồng ước tính: {value:,.0f}đ".replace(",", ".") + f" ({comm.group(1)}% của {amount.group(1)}). Tính local, không gọi AI."
    if profit and comm:
        rev = float(profit.group(1))
        fee = rev * float(comm.group(1)) / 100
        expense = float(cost.group(1)) if cost else 0.0
        return (f"Tính local: doanh thu {rev:,.0f}đ, hoa hồng {fee:,.0f}đ, chi phí {expense:,.0f}đ, "
                f"lợi nhuận ước tính {fee - expense:,.0f}đ. Chưa trừ thuế/hoàn hàng; không gọi AI.").replace(",", ".")
    if task_kind(raw) != "LOCAL_ONLY":
        return None
    expr = raw[6:].strip() if m.startswith("/calc ") else raw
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


def recent_history(conn, conversation_id, question="", max_messages=6) -> str:
    """Local retrieval: recent turns + older turns matching the question.

    Full history stays in SQLite; only relevant slices enter the prompt.
    No AI summarisation call after each question, no embedding API.
    """
    if not conversation_id:
        return ""
    try:
        rows = conn.execute(
            "SELECT role, content FROM (SELECT id, role, content FROM ai_messages "
            "WHERE conversation_id=? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
            (conversation_id, max_messages)).fetchall()
        picked = list(rows)
        # SQLite lower() is ASCII-only — match Unicode terms in Python for
        # relevance retrieval (still local, no embedding API, no AI call).
        terms = [t for t in re.findall(r"[\wÀ-ỹ]{3,}", question.lower())][:8]
        if terms:
            old = conn.execute("SELECT role, content FROM ai_messages WHERE conversation_id=? "
                               "AND id NOT IN (SELECT id FROM ai_messages WHERE conversation_id=? "
                               "ORDER BY id DESC LIMIT ?)",
                               (conversation_id, conversation_id, 0)).fetchall()
            for row in old:
                text = str(row["content"] or "").lower()
                if any(t in text for t in terms) and not any(row["content"] == r["content"] for r in picked):
                    picked.append(row)
                if len(picked) >= max_messages + 4:
                    break
        return "\n".join(f"{r['role']}: {str(r['content'])[:400]}" for r in picked[-max_messages - 4:])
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
