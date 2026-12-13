"""Research scope parsing, evidence collection and local intelligence helpers.

All helpers are deterministic, offline and call no AI. They exist to make the
existing research_workflow endpoint filter REAL stored data instead of labelling
an arbitrary database dump with the user's requested category.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

# Keep this list aligned with the visible workspace vocabulary. Scope terms are
# matched against product name/category only, not injected into the conclusion.
CATEGORY_TERMS = (
    "đồ gia dụng", "gia dụng", "nồi chiên", "máy hút bụi", "bếp", "厨房",
    "mỹ phẩm", "skincare", "chăm sóc da", "kem", "serum", "son", "makeup",
    "thời trang", "quần áo", "áo", "giày", "túi", "fashion", "shoes",
    "điện tử", "phone", "tai nghe", "laptop", "camera",
    "thực phẩm", "food", "supplement", "sữa", "cà phê",
)
PLATFORMS = ("shopee", "tiktok", "lazada", "amazon", "other")
_TIME_WORDS = {"hôm nay": 1, "today": 1, "7 ngày": 7, "7 ngày qua": 7,
               "30 ngày": 30, "30 ngày qua": 30, "3 tháng": 90,
               "6 tháng": 180, "1 năm": 365}


def _normalise(text: str) -> str:
    return " ".join(str(text or "").lower().strip().split())


def parse_research_scope(body: dict) -> dict:
    """Return a strict, serialisable Research Scope from one request."""
    body = body or {}
    goal = str(body.get("goal") or body.get("message") or "").strip()
    text = _normalise(goal)
    provided = body.get("scope") if isinstance(body.get("scope"), dict) else {}

    keywords = [k for k in (provided.get("keywords") or body.get("keywords") or [])
                if isinstance(k, str) and k.strip()][:12]
    if not keywords:
        # Extract meaningful quoted terms; otherwise split on common connectors.
        quoted = re.findall(r'["“]([^"”]{2,60})["”]', goal)
        if not quoted:
            generic = ("tìm", "tìm sản phẩm", "sản phẩm", "tiềm năng", "dữ liệu", "dữ liệu đã lưu",
                       "đã lưu", "nghiên cứu", "phân tích", "đánh giá", "từ", "trong", "của",
                       "về", "theo", "cho", "và", "with", "from", "data", "local", "saved")
            tokens = [t.strip() for t in re.split(r"[,\-|;]+|\b(?:và|cho|trong|của|về|từ|theo)\b", text)]
            tokens = [t for t in tokens if len(t) >= 3 and t not in generic
                      and not any(t.startswith(g + " ") or t.endswith(" " + g) for g in generic)]
            keywords = tokens[:8]
        else:
            keywords = [q.strip() for q in quoted]

    category = str(provided.get("category") or body.get("category") or "").strip()
    if not category:
        category = next((t for t in CATEGORY_TERMS if t in text), "")
    platform = str(provided.get("platform") or body.get("platform") or "").strip().lower()
    if platform not in PLATFORMS:
        platform = next((p for p in PLATFORMS if p in text), "")

    product_ids = []
    for value in (provided.get("product_ids") or body.get("product_ids") or
                  ([body["product_id"]] if body.get("product_id") else [])):
        try:
            pid = int(value)
            if pid > 0:
                product_ids.append(pid)
        except (TypeError, ValueError):
            continue

    days = None
    for phrase, n in sorted(_TIME_WORDS.items(), key=lambda kv: -len(kv[0])):
        if phrase in text:
            days = n
            break
    if days is None and provided.get("days"):
        try:
            days = max(1, min(3650, int(provided["days"])))
        except (TypeError, ValueError):
            days = None

    def num(v, lo, hi):
        try:
            f = float(v)
            return f if lo <= f <= hi else None
        except (TypeError, ValueError):
            return None

    price_min = num(provided.get("price_min", body.get("price_min")), 0, 10**12)
    price_max = num(provided.get("price_max", body.get("price_max")), 0, 10**12)
    if price_min is not None and price_max is not None and price_min > price_max:
        price_min, price_max = price_max, price_min

    sources = [str(s).strip().lower() for s in
               (provided.get("sources") or body.get("sources") or []) if str(s).strip()]
    sources = [s for s in sources if s[:64] == s][:8]  # length guard, no SQL interpolation

    url = ""
    for token in re.findall(r"https?://\S+", goal):
        host = (urlparse(token).hostname or "").lower()
        if any(p in host for p in PLATFORMS[:-1]):
            url = token[:500]
            break
    return {"goal": goal, "keywords": keywords, "category": category,
            "platform": platform, "product_ids": list(dict.fromkeys(product_ids))[:30],
            "days": days, "price_min": price_min, "price_max": price_max,
            "sources": sources, "url": url}


def product_matches_scope(p: dict, scope: dict) -> bool:
    """Strict scope gate. Empty facets mean 'not constrained', never 'match all'."""
    text = _normalise(" ".join(str(p.get(k) or "") for k in
                               ("name", "category", "product_id", "product_url", "shop_name")))
    cat = _normalise(scope.get("category"))
    if cat and cat not in text:
        return False
    platform = scope.get("platform")
    if platform and _normalise(p.get("platform")) != platform:
        return False
    ids = scope.get("product_ids") or []
    if ids and p.get("id") not in ids and str(p.get("product_id")) not in {str(i) for i in ids}:
        return False
    if scope.get("price_min") is not None or scope.get("price_max") is not None:
        price = p.get("price")
        if price is None:
            return False
        if scope.get("price_min") is not None and float(price) < scope["price_min"]:
            return False
        if scope.get("price_max") is not None and float(price) > scope["price_max"]:
            return False
    sources = scope.get("sources") or []
    if sources and _normalise(p.get("source")) not in {_normalise(s) for s in sources}:
        return False
    url = _normalise(scope.get("url"))
    if url:
        p_url = _normalise(p.get("source_url") or p.get("product_url"))
        if url not in p_url and p_url not in url:
            return False
    keywords = [k for k in scope.get("keywords", []) if _normalise(k) and _normalise(k) != _normalise(scope.get("category"))]
    if keywords and not any(_normalise(k) in text for k in keywords):
        return False
    return True


def canonical_identity(p: dict) -> str:
    """Canonical product identity: marketplace ID > shop+listing ID > URL > row ID.

    Name + platform is NEVER sufficient: two sellers may list the same name.
    """
    pid = str(p.get("product_id") or "").strip()
    platform = _normalise(p.get("platform")) or "unknown"
    shop = str(p.get("shop_id") or "").strip()
    if pid and shop:
        return f"listing:{platform}:{shop}:{pid}"
    if pid:
        return f"listing:{platform}:{pid}"
    url = _normalise(p.get("source_url") or p.get("product_url"))
    if url:
        return f"url:{url}"
    if p.get("id") is not None:
        return f"row:{p['id']}"
    return f"name:{platform}:{_normalise(p.get('name'))}"  # last resort only


def dedupe_products(rows: list[dict]) -> tuple[list[dict], list[str]]:
    seen, out, dropped = {}, [], []
    for p in rows:
        key = canonical_identity(p)
        if key in seen:
            dropped.append(key)
            continue
        seen[key] = p
        out.append(p)
    return out, dropped


def classify_reviews(reviews: list[dict]) -> dict:
    """Separate mentioned themes from positive/negative/unknown sentiment."""
    themes, positive, negative, unknown, evidence = {}, [], [], [], []
    pain_terms = ("nỗi đau", "problem", "lỗi", "hỏng", "chậm", "tệ", "không", "kém", "rắc rối", "khó")
    for r in reviews:
        rating = r.get("rating")
        try:
            score = float(rating)
        except (TypeError, ValueError):
            score = None
        text = str(r.get("review_text") or "")
        low = _normalise(text)
        item = {"id": r.get("id"), "rating": rating, "text": text[:240],
                "source_url": str(r.get("source_url") or "")[:500],
                "collected_at": r.get("collected_at")}
        for term in ("giá", "chất lượng", "giao hàng", "hỗ trợ", "độ bền"):
            if term in low:
                themes[term] = themes.get(term, 0) + 1
        if score is not None and score >= 4:
            positive.append(item)
        elif score is not None and score <= 2:
            negative.append(item)
        else:
            unknown.append(item)
        if any(t in low for t in pain_terms) or (score is not None and score <= 2):
            evidence.append(item)
    return {"themes": themes, "positive": positive, "negative": negative,
            "unknown": unknown, "pain_evidence": evidence[:20],
            "counts": {"positive": len(positive), "negative": len(negative),
                       "unknown": len(unknown), "pain_evidence": len(evidence)}}


def evidence_version(products: list[dict], reviews: list[dict], history: list[dict],
                     analyses: list[dict], extra: str = "") -> str:
    """Hash CONTENT, not row counts: equal counts with edited values change version."""
    import hashlib
    def pack(rows, fields):
        return [[str(r.get(f) or "") for f in fields] for r in rows]
    payload = {
        "products": pack(products, ("id", "product_id", "name", "platform", "shop_id",
                                    "source_url", "price", "commission_rate", "rating",
                                    "last_updated")),
        "reviews": pack(reviews, ("id", "product_id", "rating", "review_text",
                                  "source_url", "collected_at")),
        "history": pack(history, ("product_id", "price", "sales_volume", "recorded_at")),
        "analyses": pack(analyses, ("product_id", "kind", "data_status", "content", "created_at")),
        "extra": extra,
    }
    return hashlib.sha256(str(payload).encode("utf-8")).hexdigest()[:24]


def evidence_snapshot(products: list[dict], reviews: list[dict], history: list[dict],
                      analyses: list[dict], limit: int = 40) -> dict:
    """Compact, source-labelled evidence for AI handoff — no raw DB dump."""
    def prod(p):
        return {"id": p.get("id"), "identity": canonical_identity(p), "name": str(p.get("name"))[:80],
                "platform": p.get("platform"), "price": p.get("price"),
                "commission_rate": p.get("commission_rate"), "source": p.get("source"),
                "source_url": str(p.get("source_url") or p.get("product_url") or "")[:300],
                "timestamp": p.get("last_updated") or p.get("collected_at")}
    def rev(r):
        return {"id": r.get("id"), "product_id": r.get("product_id"), "rating": r.get("rating"),
                "text": str(r.get("review_text") or "")[:300],
                "source_url": str(r.get("source_url") or "")[:300],
                "timestamp": r.get("collected_at")}
    def snap(r):
        return {"product_id": r.get("product_id"), "price": r.get("price"),
                "sales_volume": r.get("sales_volume"), "rating": r.get("rating"),
                "source": r.get("source"), "timestamp": r.get("recorded_at")}
    return {"products": [prod(p) for p in products[:limit]],
            "reviews": [rev(r) for r in reviews[:limit]],
            "history": [snap(r) for r in history[:limit]],
            "analyses": [{"id": a.get("id"), "product_id": a.get("product_id"),
                          "kind": a.get("kind"), "status": a.get("data_status"),
                          "timestamp": a.get("created_at")} for a in analyses[:limit]]}
