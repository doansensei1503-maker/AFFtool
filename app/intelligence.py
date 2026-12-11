"""AI-powered intelligence helpers (Gemini via the shared AI Provider Manager).

Every result is stored with provenance:
    data_status = "ai_hypothesis"  -> AI inference, never market data
    evidence JSON                  -> exactly which product fields were sent

The AI is an analysis tool, not a real-time market data source. Financial
arithmetic stays in code (app/profit.py, app/scoring.py).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# Fields that are user/AI-relevant for analysis. Only these are sent (token control).
PRODUCT_FIELDS = (
    "name", "category", "platform", "price", "discount", "commission_rate",
    "commission_amount", "sales_volume", "rating", "review_count", "return_risk",
    "competition_level", "target_customer", "pain_point", "purchase_intent",
    "content_opportunity", "seller_trust", "commission_stability", "data_status",
    "confidence", "notes",
)


def product_context(product: dict) -> dict:
    ctx = {k: product.get(k) for k in PRODUCT_FIELDS if product.get(k) is not None}
    ctx["_provenance"] = {k: product.get(k) for k in
                          ("source", "source_url", "collected_at", "data_status", "confidence")}
    return ctx


def _extract_json(text: str):
    """Parse JSON from a model reply (tolerates fenced blocks); None if invalid."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(text[start:end + 1])
    except ValueError:
        return None


def analyze(manager, conn, product: dict, kind: str, prompt: str, max_tokens: int = 1200) -> dict:
    """Run one AI analysis and persist it. Returns {ok, data|error, analysis_id}."""
    result = manager.complete(prompt, max_tokens=max_tokens)
    if not result.ok:
        return {"ok": False, "error": result.error, "error_class": result.error_class}
    data = _extract_json(result.text)
    if data is None:
        return {"ok": False, "error": "AI trả về không đúng định dạng JSON", "error_class": "server"}
    cur = conn.execute(
        """INSERT INTO ai_analyses (product_id, kind, model, content, evidence, data_status, created_at)
           VALUES (?,?,?,?,?,?,?)""",
        (product.get("id"), kind, result.model, json.dumps(data, ensure_ascii=False),
         json.dumps(product_context(product), ensure_ascii=False), "ai_hypothesis", _now()))
    conn.commit()
    return {"ok": True, "data": data, "analysis_id": cur.lastrowid,
            "model": result.model, "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens, "data_status": "ai_hypothesis"}


# ---------------- prompt builders ----------------

def consumer_prompt(p: dict) -> str:
    return (
        "Bạn là chuyên gia nghiên cứu khách hàng cho thương hiệu affiliate Món Đáng Mua.\n"
        "Dữ liệu sản phẩm (chỉ dùng dữ liệu này):\n"
        f"{json.dumps(product_context(p), ensure_ascii=False)}\n\n"
        "Hãy phân tích và trả lời CHỈ bằng JSON hợp lệ với đúng các khóa sau:\n"
        "{\n"
        '  "persona": "chân dung khách hàng",\n'
        '  "needs": ["nhu cầu"],\n'
        '  "pain_points": ["nỗi đau"],\n'
        '  "purchase_intent": "ý định mua hàng",\n'
        '  "purchase_barriers": ["rào cản mua hàng"],\n'
        '  "satisfaction_reasons": ["lý do hài lòng"],\n'
        '  "dissatisfaction_reasons": ["lý do không hài lòng"],\n'
        '  "customer_language": ["cách khách hàng nói"],\n'
        '  "faq": [{"q": "câu hỏi", "a": "trả lời"}],\n'
        '  "content_evidence": ["bằng chứng cần đưa vào nội dung"],\n'
        '  "approach": "cách tiếp cận phù hợp",\n'
        '  "hypotheses": ["giả thuyết do AI đề xuất, chưa có dữ liệu xác nhận"]\n'
        "}\n"
        "Quy tắc: mọi kết luận rút ra từ dữ liệu phải đặt ở khóa tương ứng; giả thuyết chưa có dữ liệu phải đặt trong "
        '"hypotheses". Không bịa số liệu thị trường. Trả lời bằng tiếng Việt.'
    )


def content_prompt(p: dict) -> str:
    return (
        "Bạn là chuyên gia sáng tạo nội dung video ngắn cho affiliate, phong cách faceless, trung thực.\n"
        f"Dữ liệu sản phẩm:\n{json.dumps(product_context(p), ensure_ascii=False)}\n\n"
        "Tạo chiến lược nội dung và trả lời CHỈ bằng JSON hợp lệ:\n"
        "{\n"
        '  "angles": ["5 góc tiếp cận khách hàng"],\n'
        '  "hooks": ["10 hook khác nhau"],\n'
        '  "scripts": {"10s": "...", "20s": "...", "30s": "..."},\n'
        '  "storyboard": [{"sec": "0-2", "visual": "...", "voiceover": "...", "text": "..."}],\n'
        '  "caption": "...",\n'
        '  "cta": "...",\n'
        '  "titles": ["tiêu đề"],\n'
        '  "keywords": ["từ khóa"],\n'
        '  "hashtags": ["hashtag"],\n'
        '  "platforms": {"tiktok": "...", "facebook_reels": "...", "youtube_shorts": "..."}\n'
        "}\n"
        "Quy tắc: faceless, nguyên bản. Không tạo review giả. Không minh họa công dụng chưa xác minh. "
        "Không phóng đại. Trả lời bằng tiếng Việt."
    )


def muse_prompt(p: dict) -> str:
    return (
        "Bạn là chuyên gia viết prompt cho công cụ tạo ảnh/video AI (Muse Studio).\n"
        f"Dữ liệu sản phẩm:\n{json.dumps(product_context(p), ensure_ascii=False)}\n\n"
        "Chỉ tạo PROMPT (không gọi API). Trả lời CHỈ bằng JSON hợp lệ:\n"
        "{\n"
        '  "image_prompt": "...",\n'
        '  "video_prompt": "...",\n'
        '  "negative_prompt": "...",\n'
        '  "reference_image": "mô tả hình ảnh tham chiếu",\n'
        '  "camera": {"angle": "...", "movement": "..."},\n'
        '  "lighting": "...",\n'
        '  "motion": "...",\n'
        '  "timeline": [{"sec": 0, "action": "..."}]\n'
        "}\n"
        "Quy tắc: ưu tiên video 10 giây, tỷ lệ 9:16. Giữ chính xác hình dáng, màu sắc, bao bì và logo sản phẩm. "
        "Trả lời bằng tiếng Việt, prompt có thể bằng tiếng Anh."
    )
