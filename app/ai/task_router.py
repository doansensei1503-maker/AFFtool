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

# Seven pre-built workflows. Local router only: NO AI call to plan a known
# workflow. Each template is expanded into real service steps by the backend.
WORKFLOW_TEMPLATES = {
    "find_products": {
        "name": "Tìm sản phẩm tiềm năng",
        "match": ("tìm sản phẩm", "sản phẩm tiềm năng", "cơ hội sản phẩm", "tìm cơ hội"),
        "steps": ("goal", "sources", "collect", "normalize", "score", "report", "actions"),
    },
    "product_review": {
        "name": "Đánh giá sản phẩm toàn diện",
        "match": ("đánh giá sản phẩm", "đánh giá toàn diện", "review sản phẩm", "phân tích sản phẩm"),
        "steps": ("goal", "sources", "collect", "normalize", "score", "customer", "report", "actions"),
    },
    "niche_research": {
        "name": "Nghiên cứu ngành hàng",
        "match": ("ngành hàng", "thị trường", "xu hướng", "ngách"),
        "steps": ("goal", "sources", "collect", "normalize", "market", "report", "actions"),
    },
    "customer_research": {
        "name": "Nghiên cứu khách hàng",
        "match": ("khách hàng", "review", "nỗi đau", "nhu cầu mua"),
        "steps": ("goal", "sources", "collect", "normalize", "customer", "report", "actions"),
    },
    "competitor_compare": {
        "name": "So sánh đối thủ",
        "match": ("đối thủ", "so sánh đối thủ", "cạnh tranh"),
        "steps": ("goal", "sources", "collect", "normalize", "competitor", "report", "actions"),
    },
    "content_campaign": {
        "name": "Xây dựng chiến dịch nội dung",
        "match": ("chiến dịch nội dung", "kế hoạch nội dung", "content plan", "ý tưởng nội dung"),
        "steps": ("goal", "sources", "collect", "normalize", "customer", "content", "report", "actions"),
    },
    "performance_review": {
        "name": "Đánh giá và tối ưu hiệu suất",
        "match": ("hiệu suất", "tối ưu", "kpi", "roi", "doanh thu thực tế"),
        "steps": ("goal", "sources", "collect", "normalize", "performance", "report", "actions"),
    },
}

WORKFLOW_STEP_LABELS = {
    "goal": "Xác định mục tiêu", "sources": "Chọn nguồn", "collect": "Thu thập dữ liệu",
    "normalize": "Chuẩn hóa & chống trùng", "score": "Chấm điểm sản phẩm",
    "market": "Phân tích thị trường local", "customer": "Phân tích khách hàng",
    "competitor": "So sánh đối thủ", "content": "Đề xuất nội dung",
    "performance": "Tính KPI verified", "report": "Tạo báo cáo", "actions": "Đề xuất hành động",
    "ai": "Phân tích AI (tuỳ chọn)",
}


def match_workflow(goal: str) -> tuple[str, dict]:
    """Deterministic intent → template. No LLM, no paid call."""
    g = (goal or "").strip().lower()
    best = ("find_products", WORKFLOW_TEMPLATES["find_products"])
    score = 0
    for key, tpl in WORKFLOW_TEMPLATES.items():
        hits = sum(1 for k in tpl["match"] if k in g)
        if hits > score:
            best, score = (key, tpl), hits
    return best[0], best[1]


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


def local_query(message: str, conn) -> str | None:
    """Deterministic internal-data queries — no AI, no extra schema assumptions."""
    if conn is None:
        return None
    m = message.lower()
    try:
        if "trùng" in m or "dedupe" in m:
            rows = conn.execute("SELECT lower(name) n, COUNT(*) c FROM products GROUP BY n HAVING c>1 LIMIT 10").fetchall()
            return ("Sản phẩm trùng (tên, không phân biệt hoa thường): " +
                    (", ".join(f"{r['n']} ({r['c']})" for r in rows) if rows else "không có")).replace(",", ".") + " Tính local, không gọi AI."
        if "thống kê" in m or "đếm" in m:
            r = conn.execute("SELECT COUNT(*) c, AVG(price) p, AVG(commission_rate) cr FROM products").fetchone()
            return (f"Thống kê local: {r['c']} sản phẩm; giá TB {r['p'] or 0:,.0f}đ; "
                    f"hoa hồng TB {r['cr'] or 0:.1f}%. Không gọi AI.").replace(",", ".")
        q = re.search(r"(?:tìm|tra cứu|lọc|sắp xếp) sản phẩm\s*(.{0,80})", m)
        term = q.group(1).strip() if q else ""
        term = re.sub(r"(theo|giá|hoa hồng|giảm|tăng|cao|thấp|rating|đánh giá)$", "", term).strip(" :")
        sql = "SELECT name,price,commission_rate,rating FROM products"
        args = []
        if term and term not in ("theo", "giá", "hoa hồng", "cao", "thấp"):
            sql += " WHERE lower(name) LIKE ?"
            args.append(f"%{term}%")
        if "sắp xếp" in m:
            if "hoa hồng" in m:
                sql += " ORDER BY commission_rate " + ("ASC" if "thấp" in m else "DESC")
            elif "rating" in m or "đánh giá" in m:
                sql += " ORDER BY rating DESC"
            else:
                sql += " ORDER BY price " + ("ASC" if "thấp" in m else "DESC")
        sql += " LIMIT 10"
        rows = conn.execute(sql, args).fetchall()
        if not rows:
            return "Không tìm thấy sản phẩm phù hợp trong dữ liệu local. Không gọi AI."
        return "Kết quả local: " + "; ".join(
            f"{r['name']} ({r['price']:,.0f}đ, {r['commission_rate']}%)" for r in rows).replace(",", ".") + ". Không gọi AI."
    except Exception:
        return None


def local_query(message: str, conn) -> str | None:
    """Deterministic internal-data tasks: find/sort/filter/count/dedupe."""
    m = message.lower()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT id,name,price,commission_rate,rating FROM products").fetchall()]
    except Exception:
        return None
    if not rows:
        return "Chưa có sản phẩm nào trong dữ liệu local."
    if "trùng" in m or "dedupe" in m:
        seen, dupes = {}, []
        for r in rows:
            k = (r["name"] or "").strip().lower()
            if k in seen:
                dupes.append(r["name"])
            seen[k] = True
        return (f"Tính local: {len(dupes)} sản phẩm trùng tên. " +
                (", ".join(dupes[:5]) if dupes else "Không có bản trùng."))
    if "sắp xếp" in m:
        key = "commission_rate" if "hoa hồng" in m else "rating" if "đánh giá" in m else "price"
        ordered = sorted(rows, key=lambda r: float(r.get(key) or 0), reverse=True)[:5]
        return "Tính local (top 5 theo %s): " % key + "; ".join(
            f"{r['id']}:{r['name']} ({r.get(key) or 0})" for r in ordered)
    if "thống kê" in m or "đếm" in m:
        return (f"Tính local: {len(rows)} sản phẩm; "
                f"giá trung bình {sum(float(r['price'] or 0) for r in rows)/len(rows):,.0f}đ, "
                f"hoa hồng trung bình {sum(float(r['commission_rate'] or 0) for r in rows)/len(rows):.1f}%.").replace(",", ".")
    q = re.search(r"(?:tìm|tra cứu|lọc)\s+(?:sản phẩm\s*)?(.{2,60})", m)
    if q:
        term = q.group(1).strip()
        hits = [r for r in rows if term in (r["name"] or "").lower()][:5]
        return ("Tính local — kết quả khớp '" + term + "': " +
                "; ".join(f"{r['id']}:{r['name']}" for r in hits)) if hits else \
               f"Tính local: không tìm thấy sản phẩm khớp '{term}'."
    return None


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
    roi = re.search(r"(?:roi|hoàn vốn)\s+(\d+(?:\.\d+)?)\s*(%|phần trăm)?", m)
    if roi and comm:
        rate = float(roi.group(1))
        if rate <= 0:
            return "Giá trị ROI không hợp lệ."
        return f"Tính local: cần doanh thu tối thiểu {float(comm.group(1)) * 100 / rate:,.0f}đ để đạt ROI {roi.group(1)}%. Không gọi AI.".replace(",", ".")
    if any(k in m for k in ("tìm sản phẩm", "tra cứu sản phẩm", "sắp xếp sản phẩm", "lọc sản phẩm",
                            "thống kê sản phẩm", "trùng sản phẩm", "đếm sản phẩm")):
        return local_query(raw, conn)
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
