"""Flask application factory and REST API."""
from __future__ import annotations

import os
import secrets
import json
import sys
import time
import copy
import hashlib
import mimetypes
from datetime import datetime, timezone
from dataclasses import replace

from flask import Flask, g, has_app_context, jsonify, request, send_file, send_from_directory

from app import db
from app import affiliate_api
from app.ai import secrets as ai_secrets
from app.ai.manager import UsageStore, build_manager_from_env
from app.importer import export_csv, import_csv
from app.profit import break_even_point, commission_totals, metrics
from app.scoring import classify, compliance_gate, score_product

PUBLIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")

AI_SETTING_KEYS = ("base_url", "model", "protocol", "max_tokens", "daily_cost_budget",
                   "daily_request_limit", "daily_input_tokens", "daily_output_tokens",
                   "strict_usd_budget", "ai_mode",
                   "timeout", "default_provider", "auth_mode",
                   "fast_model", "research_model", "studio_model",
                   "fast_model_identity", "research_model_identity", "studio_model_identity")
AI_SETTING_DEFAULTS = {
    "base_url": "https://1gw.gwai.cloud",
    "model": "gemini-4-carbon",
    "protocol": "anthropic",
    "max_tokens": "1200",
    "daily_cost_budget": "1.0",
    "daily_request_limit": "30",
    "daily_input_tokens": "60000",
    "daily_output_tokens": "24000",
    "strict_usd_budget": "0",
    "ai_mode": "ECO",
    "timeout": "90",
    "default_provider": "",
    "auth_mode": "auth_token",
    "fast_model": "gemini-3.8-flash",
    "research_model": "gemini-4-carbon",
    "studio_model": "",
    # Compound identity = connection_id + "|" + model_id. A bare model string
    # is legacy configuration, not proof that a model exists or is verified.
    "fast_model_identity": "",
    "research_model_identity": "",
    "studio_model_identity": "",
}
AI_MODES = {
    "ECO": {"input": 4000, "output": 800},
    "BALANCED": {"input": 8000, "output": 1500},
    "DEEP": {"input": 16000, "output": 3000},
}
KNOWN_MODELS = ("gemini-4-carbon", "gemini-4-argon", "gemini-3.8-flash")
AI_ALLOWED_HOSTS = {"1gw.gwai.cloud", "gwai.cloud", "127.0.0.1", "localhost"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class _HealthProbeRollback(Exception):
    """Raised inside health()'s write probe to roll the transaction back."""
    pass


__version__ = "1.0.0-rc1"


def _norm_ts(dt) -> str:
    """Normalize a datetime to UTC ISO with offset (naive input = UTC)."""
    from app.timeutil import iso
    from datetime import timezone as _tz
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_tz.utc)
    return iso(dt)

# Analysis thresholds are CONFIG, not hidden magic numbers (Directive 017 §7.3).
GOOD_VIDEO_MIN_VIEWS = int(os.environ.get("AFFTOOL_GOOD_VIDEO_VIEWS", "1000"))
MIN_SAMPLE_ORDERS = int(os.environ.get("AFFTOOL_MIN_SAMPLE_ORDERS", "10"))


def create_app(config: dict | None = None) -> Flask:
    config = config or {}
    app = Flask(__name__, static_folder=None)
    # Media-aware upload ceiling. The route enforces a stricter per-kind cap;
    # both are configurable so installs can lower limits for constrained disks.
    def _mb_env(name, default):
        try: return max(1, min(2000, int(os.environ.get(name, default))))
        except (TypeError, ValueError): return default
    app.config["MAX_UPLOAD_MB"] = _mb_env("AFFTOOL_MAX_UPLOAD_MB", 200)
    app.config["UPLOAD_LIMITS_MB"] = {
        "image": _mb_env("AFFTOOL_MAX_IMAGE_MB", 25),
        "video": _mb_env("AFFTOOL_MAX_VIDEO_MB", 200),
        "audio": _mb_env("AFFTOOL_MAX_AUDIO_MB", 50),
        "document": _mb_env("AFFTOOL_MAX_DOCUMENT_MB", 25),
        "other": _mb_env("AFFTOOL_MAX_OTHER_UPLOAD_MB", 15),
    }
    app.config["MAX_CONTENT_LENGTH"] = app.config["MAX_UPLOAD_MB"] * 1024 * 1024
    # Source runs keep the legacy data/ path; a FROZEN build stores user data
    # in %LOCALAPPDATA%/AFFtool so reinstalling/updating never overwrites it.
    if config.get("DB_PATH") or os.environ.get("DB_PATH"):
        db_path = config.get("DB_PATH") or os.environ.get("DB_PATH")
    elif getattr(sys, "frozen", False) and sys.platform == "win32":
        data_dir = os.path.join(os.environ.get("LOCALAPPDATA",
                                              os.path.expanduser("~\\AppData\\Local")),
                                "AFFtool")
        os.makedirs(data_dir, exist_ok=True)
        db_path = os.path.join(data_dir, "affiliate.db")
    else:
        db_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "data", "affiliate.db")
    app.config["DB_PATH"] = db_path
    app.config["EXTENSION_TOKEN"] = config.get("EXTENSION_TOKEN") or os.environ.get("EXTENSION_TOKEN", "")
    db.init_db(db_path)

    # Startup recovery: any task left in a HELD state when the process died is
    # UNKNOWN, not still running. Its slot is freed, its reservation is kept
    # and marked uncertain for explicit reconciliation. No retry, no false claim
    # that the gateway stopped.
    from app.ai import task_lifecycle as _life_startup
    _boot = db.connect(db_path)
    try:
        _recovered_tasks = _life_startup.recover_startup(_boot)
    finally:
        _boot.close()

    def conn():
        # Request-scoped connection when inside an app context; a plain
        # connection otherwise (startup/config helpers, background usage store).
        if has_app_context():
            if "db" not in g:
                g.db = db.connect(app.config["DB_PATH"])
            return g.db
        return db.connect(app.config["DB_PATH"])

    def get_setting(key: str, default: str = "") -> str:
        rows = db.query(conn(), "SELECT value FROM settings WHERE key=?", (key,))
        return rows[0]["value"] if rows else default

    def set_setting(key: str, value: str) -> None:
        db.execute(conn(), """INSERT INTO settings (key, value, updated_at) VALUES (?,?,?)
                              ON CONFLICT(key) DO UPDATE SET value=excluded.value,
                              updated_at=excluded.updated_at""", (key, value, _now()))

    def secret_path() -> str:
        return os.path.join(os.path.dirname(db_path), "secrets", "genzshop_api_key.bin")

    def _ai_key_fingerprint() -> str:
        from app.ai.config_import import fingerprint
        return fingerprint(ai_secrets.load_api_key(secret_path()))

    def _current_evidence(**extra) -> "ConnectionEvidence":
        from app.ai.connection_state import ConnectionEvidence
        s = ai_settings()
        defaults = dict(base_url=s.get("base_url", ""), model=s.get("model", ""),
                        protocol=s.get("protocol", ""), auth_mode=s.get("auth_mode", ""),
                        key_fingerprint=_ai_key_fingerprint())
        defaults.update(extra)
        return ConnectionEvidence(**defaults)

    def _persist_connection_state(state) -> None:
        """Persist state + verified evidence fingerprint (never the key)."""
        set_setting("ai_state", state.status)
        set_setting("ai_last_check", state.last_check)
        set_setting("ai_last_check_ok", "1" if state.status == "VERIFIED" else "0")
        set_setting("ai_last_check_error_class", state.error_class)
        set_setting("ai_last_check_error", state.last_error)
        e = state.evidence
        for k, v in (("verified_at", e.verified_at), ("verified_model", e.reported_model),
                     ("verified_base_url", e.base_url), ("verified_model_id", e.model),
                     ("verified_protocol", e.protocol), ("verified_auth_mode", e.auth_mode),
                     ("verified_key_fp", e.key_fingerprint), ("verified_request_id", e.request_id),
                     ("verified_stop_reason", e.stop_reason),
                     ("verified_input_tokens", str(e.input_tokens)),
                     ("verified_output_tokens", str(e.output_tokens)),
                     ("verified_latency_ms", str(e.latency_ms)),
                     ("verified_cache_status", getattr(e, "cache_status", "")),
                     ("verified_thinking_tokens", str(getattr(e, "thinking_tokens", 0) or 0)),
                     ("verified_reasoning_tokens", str(getattr(e, "reasoning_tokens", 0) or 0)),
                     ("verified_cached_tokens", str(getattr(e, "cached_tokens", 0) or 0)),
                     ("verified_reservation_state", getattr(e, "reservation_state", "")),
                     ("verified_profile", getattr(e, "profile", "")),
                     ("verified_capability", getattr(e, "capability", ""))):
            set_setting(f"ai_{k}", v or "")


    def ai_settings() -> dict:
        return {k: get_setting(f"ai_{k}", AI_SETTING_DEFAULTS[k]) for k in AI_SETTING_KEYS}

    def connections():
        """Single orchestrator for all three AI surfaces (no second backend)."""
        cached = app.config.get("AI_CONNECTIONS")
        if cached is None:
            from app.ai.orchestrator import ConnectionOrchestrator
            cached = ConnectionOrchestrator(db_path, ai_settings(), secret_path())
            app.config["AI_CONNECTIONS"] = cached
        return cached

    def rebuild_ai() -> None:
        s = ai_settings()
        app.config["AI_MANAGER"] = build_manager_from_env(
            api_key=ai_secrets.load_api_key(secret_path()),
            usage_store=UsageStore(conn),
            settings=s,
        )
        from app.ai import dual_agent as _dual
        app.config["AI_AGENTS"] = {aid: _dual.resolve(aid, s) for aid in _dual.AGENT_IDS}

    if "AI_MANAGER" not in config:
        rebuild_ai()
    else:
        app.config["AI_MANAGER"] = config["AI_MANAGER"]
    from app.ai import dual_agent as _dual
    if "AI_AGENTS" not in app.config:
        app.config["AI_AGENTS"] = {aid: _dual.resolve(aid, ai_settings()) for aid in _dual.AGENT_IDS}

    def agent_settings() -> dict:
        return {aid: app.config["AI_AGENTS"][aid].public(ai_settings())
                for aid in _dual.AGENT_IDS}

    def invalidate_agent_verification() -> None:
        # Any connection/model change voids prior live proof for both agents.
        for aid in _dual.AGENT_IDS:
            a = app.config["AI_AGENTS"][aid]
            app.config["AI_AGENTS"][aid] = replace(a, verification="NOT_VERIFIED")

    if _recovered_tasks:
        try:
            app.config["AI_MANAGER"].mark_task_reservations_uncertain(_recovered_tasks)
        except Exception:  # noqa: BLE001 - recovered task state is already authoritative
            pass

    from app.ai.actions import ToolRegistry
    reg = ToolRegistry()
    def _find_products(query):
        rows = db.query(conn(), "SELECT id,name,price,commission_rate,rating FROM products "
                                "WHERE lower(name) LIKE ? LIMIT 10", (f"%{str(query).lower()}%",))
        return [dict(r) for r in rows]
    def _compare_products(ids):
        rows = [dict(r) for r in db.query(conn(), "SELECT id,name,price,commission_rate,rating FROM products "
                                                  "WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)]
        return rows
    def _calculate_profit(revenue, commission_rate, cost=0):
        fee = float(revenue) * float(commission_rate) / 100
        return {"commission": round(fee, 2), "cost": float(cost), "profit": round(fee - float(cost), 2)}
    def _analyze_reviews(product_id):
        rows = db.query(conn(), "SELECT rating,review_count,return_risk,seller_trust FROM products WHERE id=?", (product_id,))
        return [dict(r) for r in rows]
    def _draft_content(product_id, format):
        row = db.query(conn(), "SELECT name,price,commission_rate FROM products WHERE id=?", (product_id,))
        return [{"format": format, "draft": f"{format}: {row[0]['name']} — {row[0]['price']:,.0f}đ, hoa hồng {row[0]['commission_rate']}%"}] if row else []
    def _save_result(conversation_id, title, content):
        db.execute(conn(), "INSERT INTO ai_messages (conversation_id,role,content) VALUES (?,?,?)",
                   (conversation_id, "assistant", f"## {title}\n{content}"))
        return {"saved": True}
    def _add_watchlist(product_id):
        db.execute(conn(), "INSERT OR IGNORE INTO watchlist (product_id,added_at) VALUES (?,?)", (product_id, _now()))
        return {"added": True}
    def _create_tasks(titles):
        for title in titles:
            db.execute(conn(), "INSERT INTO agent_tasks (title,kind,status,created_at,updated_at) VALUES (?,'local','queued',?,?)",
                       (title, _now(), _now()))
        return {"created": len(titles)}
    reg.register("find_products", _find_products, True)
    reg.register("compare_products", _compare_products, True)
    reg.register("calculate_profit", _calculate_profit, True)
    reg.register("analyze_reviews", _analyze_reviews, True)
    reg.register("draft_content", _draft_content, True)
    reg.register("schedule_content", lambda content_id, date: {"scheduled": True}, False)
    reg.register("save_result", _save_result, False)
    reg.register("add_watchlist", _add_watchlist, False)
    reg.register("create_tasks", _create_tasks, False)
    app.config["ACTION_REGISTRY"] = reg

    @app.teardown_appcontext
    def close_db(_exc):
        c = g.pop("db", None)
        if c is not None:
            c.close()

    # ---------- local API security ----------
    ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
    ALLOWED_ORIGIN_PREFIXES = ("chrome-extension://",)

    def _host_ok(host_header: str) -> bool:
        if not host_header:
            return True  # non-browser client (tests, CLI) sends no Host check need
        host = host_header.split(":")[0].strip().lower()
        if host.startswith("[") and "]" in host:
            host = host[:host.index("]") + 1]
        return host in ALLOWED_HOSTS

    def _origin_ok(origin: str) -> bool:
        if not origin:
            return True
        if origin.startswith(ALLOWED_ORIGIN_PREFIXES):
            return True
        try:
            from urllib.parse import urlparse
            p = urlparse(origin)
            return p.hostname in ("127.0.0.1", "localhost", "::1")
        except Exception:  # noqa: BLE001
            return False

    @app.before_request
    def guard_local_api():
        # Anti DNS-rebinding: only answer for local host names.
        if not _host_ok(request.headers.get("Host", "")):
            return jsonify(error="forbidden host"), 403
        if request.path.startswith("/api/"):
            origin = request.headers.get("Origin", "")
            if not _origin_ok(origin):
                return jsonify(error="forbidden origin"), 403
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                # CSRF: JSON-only bodies except explicit file-import routes,
                # which are multipart and bound to local origins above.
                if request.get_data() and not request.is_json and \
                        not request.path.endswith(("/import", "/files")):
                    return jsonify(error="unsupported media type"), 415
            if origin and origin.startswith("chrome-extension://") and \
                    request.path not in ("/api/extension/pair", "/api/extension/pair-code"):
                # Pairing can happen once through the UI and then survive a Core
                # restart. Resolve the persisted secret on every guarded request
                # (reads included) instead of trusting only the boot-time config.
                expected = _pairing_token()
                token = request.headers.get("X-Extension-Token", "")
                if not (expected and secrets.compare_digest(token, expected)):
                    return jsonify(error="unauthorized"), 401
        return None

    # ---------- static ----------
    @app.get("/")
    def index():
        return send_from_directory(PUBLIC_DIR, "index.html")

    @app.get("/media/<int:fid>")
    def media_preview_alias(fid):
        # Stable short URL for <img>/<video> previews inside the UI.
        return preview_file(fid)

    @app.get("/<path:filename>")
    def static_files(filename):
        return send_from_directory(PUBLIC_DIR, filename)

    # ---------- health ----------
    @app.get("/api/health")
    def health():
        import os
        from app import __version__ as _v
        c = conn()
        db_ok, db_writable = True, True
        try:
            c.execute("SELECT 1").fetchone()
            # REAL main-DB write probe with rollback (no temp tables):
            # a read-only file must be reported, not hidden.
            with c:
                c.execute("INSERT INTO settings (key, value, updated_at) VALUES ('_health_probe','1',?) "
                          "ON CONFLICT(key) DO UPDATE SET value='1', updated_at=excluded.updated_at", (_now(),))
                c.execute("DELETE FROM settings WHERE key='_health_probe'")
                raise _HealthProbeRollback()
        except _HealthProbeRollback:
            pass
        except Exception:  # noqa: BLE001
            db_ok, db_writable = False, False
        manager = app.config["AI_MANAGER"]
        h = manager.health()
        return jsonify(status="ok" if db_ok else "degraded", app="afftool", version=_v, time=_now(),
                       database={"status": "ok" if db_ok else "error",
                                 "writable": bool(db_writable),
                                 "path": os.path.basename(app.config["DB_PATH"])},
                       ai={"providers": [p.get("provider") for p in h.get("providers", [])],
                           "active": app.config.get("AI_ACTIVE_PROVIDER"),
                           "mock_only": all(p.get("provider") == "mock" for p in h.get("providers", []))
                           if h.get("providers") else True},
                       extension={"pairing_token_configured": bool(app.config.get("EXTENSION_TOKEN")
                                                                  or get_setting(PAIR_KEY, ""))},
                       runtime={"platform": os.name, "pid": os.getpid()})

    # ---------- products ----------
    # P1 Database Performance: scoring cache keyed by (data version, formula
    # version, product id). A product write bumps the data version through a
    # SQLite trigger, so stale scores can never be served.
    SCORE_FORMULA_VERSION = "score-v1"
    _score_cache: dict = {}
    _score_cache_max = 20000

    def _scored(p: dict) -> dict:
        key = (db.data_version(conn(), "products"), SCORE_FORMULA_VERSION, p.get("id"))
        hit = _score_cache.get(key)
        if hit is not None:
            return hit
        s = score_product(p)
        gate = compliance_gate(p)
        result = {
            "opportunity_score": s["score"],
            "confidence": s["confidence"],
            "completeness": s.get("completeness"),
            "reliability": s.get("reliability"),
            "components": s["components"],
            "score_assumptions": s.get("assumptions", []),
            "classification": classify(s["score"], s["confidence"], s["components"]),
            "compliance": gate,
        }
        if len(_score_cache) >= _score_cache_max:
            _score_cache.clear()  # bounded memory: a full miss is never wrong
        _score_cache[key] = result
        return result

    def _scored_one(row: dict) -> dict:
        row.update(_scored(row))
        return row

    def _enrich(p: dict) -> dict:
        scored = score_product(p)
        p["opportunity_score"] = scored["score"]
        p["confidence"] = scored["confidence"]
        p["completeness"] = scored.get("completeness")
        p["reliability"] = scored.get("reliability")
        p["components"] = scored["components"]
        p["score_assumptions"] = scored.get("assumptions", [])
        p["classification"] = classify(scored["score"], scored["confidence"], scored["components"])
        p["compliance"] = compliance_gate(p)
        return p

    # Fields the list rows actually render (light projection: no notes, no
    # raw review text, no full profile). Detail loads on demand via
    # GET /api/products/<id>.
    LIST_COLUMNS = (
        "id", "product_id", "name", "category", "platform", "price",
        "commission_rate", "commission_amount", "sales_volume", "rating",
        "review_count", "return_risk", "competition_level", "purchase_intent",
        "content_opportunity", "seller_trust", "commission_stability", "source",
        "collected_at", "data_status", "confidence", "permission_status",
        "last_updated",
    )

    def _int_arg(name: str, default=None, lo: int | None = 0, hi: int | None = None):
        raw = request.args.get(name)
        if raw in (None, ""):
            return default
        try:
            v = int(raw)
        except ValueError:
            return default
        if lo is not None:
            v = max(lo, v)
        if hi is not None:
            v = min(hi, v)
        return v

    def _like(q: str) -> str:
        """Escape LIKE wildcards so a user query is matched literally."""
        return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"

    def _product_list_query(args):
        """Server-side filter + optional page for /api/products.

        Opt-in params only: q, platform, category, data_status,
        sort=id|name|price|score, min_score, page, limit. Without `limit` the
        full list is returned exactly as before, so existing callers keep
        working unchanged.
        """
        where, params = ["1=1"], []
        q = str(args.get("q") or "").strip()[:120]
        if q:
            where.append("lower(name) LIKE ? ESCAPE '\\'")
            params.append(_like(q.lower()))
        for name, col in (("platform", "platform"), ("category", "category"),
                          ("data_status", "data_status")):
            v = str(args.get(name) or "").strip()
            if v:
                where.append(f"{col} = ?")
                params.append(v)
        sort = str(args.get("sort") or "id")
        order = {"id": "id DESC", "name": "name COLLATE NOCASE ASC",
                 "price": "price IS NULL, price ASC"}.get(sort, "id DESC")
        cols = ", ".join(LIST_COLUMNS)
        clause = " AND ".join(where)
        total = db.query(conn(), f"SELECT COUNT(*) AS n FROM products WHERE {clause}",
                         params)[0]["n"]
        sql = f"SELECT {cols} FROM products WHERE {clause} ORDER BY {order}"
        page_size = _int_arg("limit", None, 1, 500)
        page = _int_arg("page", 1, 1) or 1
        paginated = page_size is not None
        if paginated:
            sql += " LIMIT ? OFFSET ?"
            params = params + [page_size, (page - 1) * page_size]
        rows = [_scored_one(r) for r in db.query(conn(), sql, params)]
        min_score = args.get("min_score")
        if min_score not in (None, ""):
            try:
                floor = float(min_score)
                rows = [r for r in rows if (r["opportunity_score"] or -1) >= floor]
            except ValueError:
                pass
        if sort == "score":
            rows.sort(key=lambda r: (r["opportunity_score"] is None, -(r["opportunity_score"] or 0)))
        if paginated:
            return {"items": rows, "total": total, "page": page, "limit": page_size,
                    "has_more": page * page_size < total}
        return rows

    @app.get("/api/products")
    def list_products():
        return jsonify(_product_list_query(request.args))

    @app.get("/api/search")
    def global_search():
        """Server-side global search across local products, conversations and
        content items. Replaces the client-side JSON.stringify filter that
        loaded three full lists. Opt-in scope/limit params with safe defaults."""
        q = str(request.args.get("q") or "").strip()[:120]
        scope = str(request.args.get("scope") or "all")
        limit = _int_arg("limit", 10, 1, 50) or 10
        like = _like(q.lower())
        c = conn()
        products, convs, items = [], [], []
        if q and scope in ("all", "products"):
            rows = db.query(c, f"""SELECT {', '.join(LIST_COLUMNS)} FROM products
                WHERE lower(name) LIKE ? ESCAPE '\\'
                   OR lower(COALESCE(platform,'')) LIKE ? ESCAPE '\\'
                   OR lower(COALESCE(category,'')) LIKE ? ESCAPE '\\'
                   OR lower(COALESCE(shop_name,'')) LIKE ? ESCAPE '\\'
                   OR lower(COALESCE(product_id,'')) LIKE ? ESCAPE '\\'
                ORDER BY id DESC LIMIT ?""", (like, like, like, like, like, limit))
            products = [_scored_one(r) for r in rows]
        if q and scope in ("all", "conversations"):
            convs = db.query(c, """SELECT id, title, updated_at, pinned FROM ai_conversations
                WHERE archived=0 AND lower(title) LIKE ? ESCAPE '\\'
                ORDER BY pinned DESC, updated_at DESC LIMIT ?""", (like, limit))
        if q and scope in ("all", "content"):
            items = db.query(c, """SELECT id, title, product_id, platform, status, publish_date
                FROM content_items WHERE lower(COALESCE(title,'')) LIKE ? ESCAPE '\\'
                ORDER BY id DESC LIMIT ?""", (like, limit))
        return jsonify(query=q, scope=scope,
                       products=products, conversations=convs, content=items,
                       counts={"products": len(products), "conversations": len(convs),
                               "content": len(items)})

    @app.post("/api/products")
    def create_product():
        from app.importer import parse_row
        payload = request.get_json(silent=True) or {}
        row, err = parse_row(payload, default_source=payload.get("source") or "manual")
        if err:
            return jsonify(error=err), 400
        cols = list(row.keys())
        placeholders = ", ".join("?" for _ in cols)
        pid = db.execute(conn(), f"INSERT INTO products ({', '.join(cols)}) VALUES ({placeholders})",
                        [row[c] for c in cols])
        return jsonify(id=pid), 201

    @app.get("/api/products/<int:pid>")
    def get_product(pid):
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (pid,))
        if not rows:
            return jsonify(error="not found"), 404
        return jsonify(_enrich(rows[0]))

    @app.delete("/api/products/<int:pid>")
    def delete_product(pid):
        db.execute(conn(), "DELETE FROM products WHERE id=?", (pid,))
        return jsonify(deleted=pid)

    @app.post("/api/products/<int:pid>/scenario")
    def product_scenario(pid):
        """Deterministic profit scenario: user supplies assumptions, code does math.

        Every output number is derived from an explicitly labelled assumption;
        we never present a projection as observed data.
        """
        from app.profit import break_even_point, metrics
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (pid,))
        if not rows:
            return jsonify(error="not found"), 404
        p = rows[0]
        data = request.get_json(silent=True) or {}
        from app.validation import InvalidNumber, parse_money
        try:
            price = parse_money(data.get("price", p["price"]), "price")
            rate = parse_money(data.get("commission_rate", p["commission_rate"]),
                               "commission_rate")
            clicks = int(data.get("clicks") or 0)
            cvr_pct = float(data.get("cvr_pct") or 0)
            refund_pct = float(data.get("refund_pct") or 0)
            fixed_cost = parse_money(data.get("fixed_cost", 0), "fixed_cost")
        except (InvalidNumber, TypeError, ValueError) as exc:
            return jsonify(error=str(exc)), 400
        if not (0 <= rate <= 100 and 0 <= cvr_pct <= 100 and 0 <= refund_pct <= 100):
            return jsonify(error="rate/cvr_pct/refund_pct phải trong 0..100"), 400
        if price is None or rate is None:
            return jsonify(error="cần price và commission_rate"), 400
        per_order = price * rate / 100 * (1 - refund_pct / 100)
        orders = clicks * cvr_pct / 100
        revenue = orders * per_order
        net = revenue - (fixed_cost or 0)
        return jsonify(
            assumptions={"price": price, "commission_rate": rate, "clicks": max(clicks, 0),
                         "cvr_pct": cvr_pct, "refund_pct": refund_pct,
                         "fixed_cost": fixed_cost or 0},
            commission_per_order=round(per_order, 2),
            expected_orders=round(orders, 2),
            expected_revenue=round(revenue, 2),
            profit_before_tax=round(net, 2),
            break_even_orders=break_even_point(fixed_cost or 0, per_order),
            epc=round(revenue / clicks, 2) if clicks > 0 else None,
            is_projection=True,
            note="Số dự phóng từ giả định bạn nhập, không phải dữ liệu đã quan sát.",
        )

    @app.post("/api/products/import")
    def import_products():
        text = request.get_data(as_text=True)
        if not text.strip():
            return jsonify(error="empty body"), 400
        return jsonify(import_csv(text, conn(), default_source=request.args.get("source", "csv")))

    @app.get("/api/products/export")
    def export_products():
        rows = db.query(conn(), "SELECT * FROM products ORDER BY id")
        return app.response_class(export_csv(rows), mimetype="text/csv",
                                  headers={"Content-Disposition": "attachment; filename=products.csv"})

    @app.get("/api/products/compare")
    def compare_products():
        ids = [int(x) for x in request.args.get("ids", "").split(",") if x.strip().isdigit()]
        if not ids:
            return jsonify(error="ids required"), 400
        marks = ",".join("?" for _ in ids)
        rows = db.query(conn(), f"SELECT * FROM products WHERE id IN ({marks})", ids)
        return jsonify([_enrich(r) for r in rows])

    # ---------- watchlist ----------
    @app.get("/api/watchlist")
    def watchlist():
        rows = db.query(conn(), """SELECT w.id AS watch_id, w.added_at, p.*
                                   FROM watchlist w JOIN products p ON p.id = w.product_id
                                   ORDER BY w.id DESC""")
        return jsonify([_enrich(r) for r in rows])

    @app.post("/api/watchlist")
    def add_watch():
        pid = (request.get_json(silent=True) or {}).get("product_id")
        if not pid:
            return jsonify(error="product_id required"), 400
        db.execute(conn(), "INSERT OR IGNORE INTO watchlist (product_id, added_at) VALUES (?, ?)",
                   (pid, _now()))
        return jsonify(ok=True), 201

    @app.delete("/api/watchlist/<int:product_id>")
    def remove_watch(product_id):
        db.execute(conn(), "DELETE FROM watchlist WHERE product_id=?", (product_id,))
        return jsonify(ok=True)

    # ---------- experiments & profit ----------
    @app.get("/api/experiments")
    def experiments():
        return jsonify(db.query(conn(), "SELECT * FROM experiments ORDER BY id DESC"))

    @app.post("/api/experiments")
    def create_experiment():
        data = request.get_json(silent=True) or {}
        if not data.get("name"):
            return jsonify(error="name required"), 400
        from app.validation import InvalidNumber, parse_count, parse_money
        try:
            clicks = parse_count(data.get("clicks", 0), "clicks")
            orders = parse_count(data.get("orders", 0), "orders")
            earned = parse_money(data.get("commission_earned", 0), "commission_earned")
            hours = parse_money(data.get("hours_spent", 0), "hours_spent")
        except InvalidNumber as exc:
            return jsonify(error=str(exc)), 400
        eid = db.execute(conn(), """INSERT INTO experiments
            (product_id, campaign_id, name, channel, content_angle, clicks, orders, commission_earned,
             hours_spent, status, started_at, notes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (
            data.get("product_id"), data.get("campaign_id"), data["name"], data.get("channel"),
            data.get("content_angle"), clicks, orders,
            earned, hours,
            data.get("status", "running"), _now(), data.get("notes")))
        return jsonify(id=eid), 201

    @app.post("/api/experiments/<int:eid>/metrics")
    def experiment_metrics(eid):
        rows = db.query(conn(), "SELECT * FROM experiments WHERE id=?", (eid,))
        if not rows:
            return jsonify(error="not found"), 404
        e = rows[0]
        ledger = db.query(conn(), "SELECT state, amount FROM commission_ledger WHERE experiment_id=? "
                                  "ORDER BY id", (eid,))
        totals = commission_totals(ledger)
        confirmed = totals["confirmed_total"]  # counted once, only confirmed+paid
        pending = totals["pending"] + totals["forecast"]
        from app.validation import InvalidNumber, parse_money
        try:
            spend = parse_money(request.args.get("spend", 0.0), "spend")
            fixed_cost = parse_money(request.args.get("fixed_cost", 0.0), "fixed_cost")
        except InvalidNumber as exc:
            return jsonify(error=str(exc)), 400
        result = metrics(e["clicks"], e["orders"], confirmed, pending,
                         hours=e["hours_spent"], spend=spend,
                         impressions=request.args.get("impressions", type=int, default=0))
        result["commission_totals"] = totals
        result["break_even_orders"] = break_even_point(
            fixed_cost, (confirmed / e["orders"]) if e["orders"] else 0.0)
        return jsonify(result)

    # ---------- AI ----------
    @app.post("/api/ai/analyze")
    def ai_analyze():
        data = request.get_json(silent=True) or {}
        product_id = data.get("product_id")
        question = data.get("question") or "Phân tích cơ hội của sản phẩm này."
        try:
            requested_out = int(data.get("max_tokens") or 0)
        except (TypeError, ValueError):
            return jsonify(ok=False, error="max_tokens không hợp lệ",
                           error_class="INVALID_REQUEST"), 400
        if requested_out < 0:
            return jsonify(ok=False, error="max_tokens không hợp lệ",
                           error_class="INVALID_REQUEST"), 400
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (product_id,)) if product_id else []
        product = rows[0] if rows else {}
        from app.ai import manager as m
        from app.ai.task_router import compact_product
        from app.ai.manager import ai_task_key
        from app.ai import task_lifecycle as life
        slim = compact_product(product, question)
        # Cache key includes data version, model, prompt version and scope —
        # never dedupe forever by product ID + question alone.
        data_version = str(product.get("last_updated") or product.get("collected_at") or "none")
        model = str(ai_settings().get("model") or "gemini-4-carbon")
        fp = life.fingerprint_payload(scope="ai_analyze", product=str(product_id), data_version=data_version,
                                      question=question, model=model, prompt_version=m.PROMPT_VERSION)
        idem = ai_task_key("analyze|" + fp)
        prior = db.query(conn(), "SELECT response FROM ai_request_ledger WHERE key=?", (idem,))
        if prior:
            out = json.loads(prior[0]["response"]); out["cached"] = False
            out["duplicate_suppressed"] = True
            return jsonify(out)
        req_id = str(data.get("request_id") or request.headers.get("X-Request-ID") or ai_task_key(fp))
        tid = "analyze-" + ai_task_key(req_id + fp)[:20]
        run, err = life.begin(conn(), task_id=tid, request_id=req_id,
                              payload={"scope": "ai_analyze", "product_id": product_id}, fingerprint=fp)
        if err == "busy":
            out = run.public(); out.update(ok=False, error="Một tác vụ AI đang xử lý.",
                                           error_class="BUSY")
            return jsonify(out), 409
        if err == "request_id_conflict":
            return jsonify(ok=False, error=life.request_id_mismatch_message(),
                           error_class="INVALID_REQUEST"), 400
        if err == "duplicate" and run.result:
            out = dict(run.result); out.update(duplicate_suppressed=True, cached=True)
            return jsonify(out)
        life.transition(conn(), tid, "PREPARING")
        s = ai_settings()
        prompt = (
            "Bạn là chuyên gia nghiên cứu affiliate của AFFtool. "
            f"Câu hỏi: {question}\nDữ liệu: {json.dumps(slim, ensure_ascii=False, default=str)}\n"
            "Chỉ kết luận từ dữ liệu này. Tiếng Việt, ngắn gọn.")
        manager = app.config["AI_MANAGER"]
        max_tokens = min(requested_out or int(s["max_tokens"]), 800)
        life.transition(conn(), tid, "QUEUED")
        life.transition(conn(), tid, "CONNECTING")
        reservation_id = "res-" + ai_task_key(f"{tid}|{req_id}")
        life.bind_reservation(conn(), tid, reservation_id)
        # Only mark generation once we are about to call the single gateway.
        if manager.will_generate(prompt, max_tokens, "genzshop"):
            life.mark_generation(conn(), tid)
        life.transition(conn(), tid, "GENERATING")
        try:
            result = manager.complete(prompt, prefer="genzshop", max_tokens=max_tokens,
                                      allow_fallback=False, max_input_tokens=3000,
                                      meta=dict(module="ai_analyze", task_id=tid, request_id=req_id,
                                                reservation_id=reservation_id))
        except Exception as exc:  # noqa: BLE001 - gateway outcome unknown
            out = {"ok": False, "error": str(exc)[:200], "error_class": "NETWORK_ERROR",
                   "state": "UNKNOWN", "task_id": tid, "request_id": req_id}
            life.reconcile_unknown(conn(), tid, error_class="NETWORK_ERROR", error=out["error"])
            return jsonify(out), 400
        payload = {"ok": result.ok, "text": result.text, "provider": result.provider,
                   "model": result.model, "cached": result.cached, "mock": result.mock,
                   "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                   "cost": result.cost, "cost_known": result.cost is not None,
                   "latency_ms": result.latency_ms, "task_id": tid, "request_id": req_id}
        if not result.ok:
            payload["error"] = result.error
            payload["error_class"] = life.ERROR_MAP.get(result.error_class, "PROVIDER_ERROR")
            if payload["error_class"] in ("TIMEOUT", "NETWORK_ERROR"):
                payload["state"] = "UNKNOWN"
                payload["risk_note"] = "Gateway outcome unknown; token có thể đã phát sinh. Không tự retry."
                life.reconcile_unknown(conn(), tid, error_class=payload["error_class"],
                                       error=result.error or payload["error_class"])
            else:
                life.finish(conn(), tid, result=payload, error_class=payload["error_class"],
                            error=result.error, state="FAILED")
            return jsonify(payload), 400
        else:
            try:
                conn().execute("INSERT OR REPLACE INTO ai_request_ledger (key,response,created_at) VALUES (?,?,?)",
                               (idem, json.dumps(payload, ensure_ascii=False), _now()))
                conn().commit()
            except Exception:  # noqa: BLE001
                pass
            life.finish(conn(), tid, result=payload, gateway_confirmed=True)
        return jsonify(payload)

    # ---------- Milestone 5 — local task queue with a real local executor ----------
    import threading as _threading
    import uuid as _uuid

    _TASK_EXEC_LOCK = _threading.Lock()   # one local step executes at a time
    _TASK_WORKERS = {}
    _TASK_WORKERS_GUARD = _threading.Lock()

    # Additive columns kept in sync with app/schema.sql. Applied here (not in
    # app/db.py) so an existing database upgrades in place without data loss.
    _TASK_COLUMNS = (
        ("job_state", "TEXT NOT NULL DEFAULT 'queued'"),
        ("executor", "TEXT"),
        ("step_state", "TEXT"),
        ("generation", "INTEGER NOT NULL DEFAULT 0"),
        ("attempt_token", "TEXT"),
        ("checkpoint", "INTEGER NOT NULL DEFAULT 0"),
        ("pause_requested", "INTEGER NOT NULL DEFAULT 0"),
        ("cancel_requested", "INTEGER NOT NULL DEFAULT 0"),
        ("error_class", "TEXT"),
        ("heartbeat_at", "TEXT"),
    )
    _TASK_LOG_COLUMNS = (("step", "TEXT"), ("attempt", "INTEGER"), ("generation", "INTEGER"))

    def _task_migrate(c):
        for table, columns in (("agent_tasks", _TASK_COLUMNS), ("agent_task_log", _TASK_LOG_COLUMNS)):
            cols = {r["name"] for r in db.query(c, f"PRAGMA table_info({table})")}
            for name, decl in columns:
                if name not in cols:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
        c.commit()

    def _task_row(c, tid):
        rows = db.query(c, "SELECT * FROM agent_tasks WHERE id=?", (tid,))
        return rows[0] if rows else None

    def _task_log(c, tid, level, message, step=None, attempt=None, generation=None):
        db.execute(c, "INSERT INTO agent_task_log (task_id,ts,level,message,step,attempt,generation) "
                      "VALUES (?,?,?,?,?,?,?)",
                   (tid, _now(), level, message, step, attempt, generation))

    def _task_steps(row):
        """Return (steps, cursor) from the persisted step_state or the payload."""
        try:
            state = json.loads(row.get("step_state") or "{}")
        except (TypeError, ValueError):
            state = {}
        steps = state.get("steps") if isinstance(state, dict) else None
        if not isinstance(steps, list) or not steps:
            try:
                payload = json.loads(row.get("payload") or "{}")
            except (TypeError, ValueError):
                payload = {}
            raw = payload.get("steps") if isinstance(payload, dict) else None
            steps = raw if isinstance(raw, list) else []
        norm = []
        for i, item in enumerate(steps):
            item = item if isinstance(item, dict) else {"name": str(item)}
            norm.append({"name": str(item.get("name") or f"step-{i+1}"),
                         "action": str(item.get("action") or "noop"),
                         "seconds": item.get("seconds"),
                         "detail": item.get("detail"),
                         "state": str(item.get("state") or "pending")})
        try:
            cursor = int((state or {}).get("cursor") or 0)
        except (TypeError, ValueError):
            cursor = 0
        return {"steps": norm, "cursor": max(0, min(cursor, len(norm)))}

    def _task_progress(state):
        total = len(state["steps"])
        return 0 if not total else int(round(100 * state["cursor"] / total))

    def _task_dependency_error(c, row):
        raw = str(row.get("depends_on") or "").strip()
        if not raw:
            return None
        ids = []
        for part in raw.replace(";", ",").replace(" ", ",").split(","):
            part = part.strip()
            if not part:
                continue
            try:
                ids.append(int(part))
            except ValueError:
                return f"invalid dependency: {part}"
        for dep in ids:
            drow = _task_row(c, dep)
            if not drow:
                return f"dependency {dep} not found"
            if str(drow.get("status") or "") not in ("done", "completed"):
                return f"dependency {dep} is {drow.get('status')}"
        return None

    def _task_spawn(tid, generation, token):
        t = _threading.Thread(target=_task_worker, args=(tid, generation, token),
                              daemon=True, name=f"afftool-task-{tid}")
        with _TASK_WORKERS_GUARD:
            _TASK_WORKERS[tid] = t
        t.start()

    def _task_sleep(c, tid, generation, token, seconds):
        """Cooperative sleep: returns True when pause/cancel/stale interrupted it."""
        try:
            remaining = max(0.0, min(float(seconds or 0), 5.0))
        except (TypeError, ValueError):
            remaining = 0.0
        end = time.monotonic() + remaining
        while time.monotonic() < end:
            row = _task_row(c, tid)
            if (not row or int(row["generation"] or 0) != generation
                    or (row["attempt_token"] or "") != token
                    or row["cancel_requested"] or row["pause_requested"]):
                return True
            time.sleep(min(0.02, max(0.0, end - time.monotonic())))
        return False

    def _task_worker(tid, generation, token):
        """Local executor: runs offline steps one at a time, persisting each step."""
        c = db.connect(app.config["DB_PATH"])
        try:
            while True:
                row = _task_row(c, tid)
                if (not row or int(row["generation"] or 0) != generation
                        or (row["attempt_token"] or "") != token):
                    return  # stale worker: a newer generation owns the task
                if row["cancel_requested"] or row["job_state"] == "cancelled":
                    return
                if row["job_state"] in ("queued_resume", "queued_retry"):
                    db.execute(c, "UPDATE agent_tasks SET status='running', job_state='running', updated_at=? "
                                  "WHERE id=? AND generation=? AND attempt_token=?",
                               (_now(), tid, generation, token))
                    continue
                if row["pause_requested"] and row["job_state"] != "paused":
                    db.execute(c, "UPDATE agent_tasks SET status='paused', job_state='paused', "
                                  "heartbeat_at=?, updated_at=? WHERE id=? AND generation=? AND attempt_token=?",
                               (_now(), _now(), tid, generation, token))
                    _task_log(c, tid, "info", "pause", generation=generation)
                    continue
                if row["job_state"] == "paused":
                    time.sleep(0.05)
                    continue
                state = _task_steps(row)
                steps, cursor = state["steps"], state["cursor"]
                if cursor >= len(steps):
                    if steps:
                        db.execute(c, "UPDATE agent_tasks SET status='done', job_state='completed', progress=100, "
                                      "checkpoint=?, heartbeat_at=?, updated_at=? "
                                      "WHERE id=? AND generation=? AND attempt_token=?",
                                   (cursor, _now(), _now(), tid, generation, token))
                        _task_log(c, tid, "info", "completed", generation=generation)
                        return
                    time.sleep(0.1)  # no steps yet: keep the executor alive for pause/cancel
                    continue
                step = steps[cursor]
                with _TASK_EXEC_LOCK:
                    row = _task_row(c, tid)
                    if (not row or int(row["generation"] or 0) != generation
                            or (row["attempt_token"] or "") != token
                            or row["cancel_requested"] or row["pause_requested"]):
                        continue
                    try:
                        action = step["action"]
                        if action == "noop":
                            pass
                        elif action == "sleep":
                            if _task_sleep(c, tid, generation, token, step.get("seconds") or 0.5):
                                continue  # pause/cancel: step stays pending, checkpoint unchanged
                        elif action == "fail":
                            raise RuntimeError(step.get("detail") or "step failed")
                        else:
                            raise ValueError(f"unsupported step action: {action}")
                        step["state"] = "done"
                    except Exception as exc:  # noqa: BLE001 - a step failure fails the task
                        step["state"] = "failed"
                        step["detail"] = str(exc)[:200]
                        state["steps"] = steps
                        db.execute(c, "UPDATE agent_tasks SET step_state=?, status='failed', job_state='failed', "
                                      "error=?, error_class='STEP_ERROR', progress=?, heartbeat_at=?, updated_at=? "
                                      "WHERE id=? AND generation=? AND attempt_token=?",
                                   (json.dumps(state, ensure_ascii=False), str(exc)[:300], _task_progress(state),
                                    _now(), _now(), tid, generation, token))
                        _task_log(c, tid, "error", f"step failed: {step['name']}: {exc}",
                                  step=step["name"], generation=generation)
                        return
                    state["steps"] = steps
                    state["cursor"] = cursor + 1
                    db.execute(c, "UPDATE agent_tasks SET step_state=?, checkpoint=?, progress=?, heartbeat_at=?, updated_at=? "
                                  "WHERE id=? AND generation=? AND attempt_token=?",
                               (json.dumps(state, ensure_ascii=False), state["cursor"], _task_progress(state),
                                _now(), _now(), tid, generation, token))
                    _task_log(c, tid, "info", f"step done: {step['name']}",
                              step=step["name"], generation=generation)
                time.sleep(0.01)
        finally:
            c.close()
            with _TASK_WORKERS_GUARD:
                if _TASK_WORKERS.get(tid) is _threading.current_thread():
                    _TASK_WORKERS.pop(tid, None)

    # Startup crash recovery: a task left "running" has no live worker in this
    # process. Requeue it from its persisted checkpoint instead of duplicating
    # finished steps; generation+1 invalidates any stale executor callback.
    _task_boot = db.connect(app.config["DB_PATH"])
    try:
        _task_migrate(_task_boot)
        for _r in db.query(_task_boot, "SELECT * FROM agent_tasks WHERE job_state='running'"):
            _gen = int(_r["generation"] or 0) + 1
            db.execute(_task_boot, "UPDATE agent_tasks SET status='queued', job_state='queued_resume', "
                                  "generation=?, attempt_token=NULL, pause_requested=0, updated_at=? WHERE id=?",
                       (_gen, _now(), _r["id"]))
            _task_log(_task_boot, _r["id"], "warn",
                      f"recovered after crash; resume from checkpoint {_r['checkpoint']}", generation=_gen)
    finally:
        _task_boot.close()

    @app.get("/api/tasks")
    def tasks_list():
        return jsonify(db.query(conn(), "SELECT * FROM agent_tasks ORDER BY priority DESC,id"))

    @app.post("/api/tasks")
    def tasks_create():
        d = request.get_json(silent=True) or {}
        title = str(d.get("title") or "").strip()[:200]
        if not title:
            return jsonify(error="title required"), 400
        kind = str(d.get("kind") or "local")
        if kind not in ("local", "network", "ai"):
            return jsonify(error="invalid kind"), 400
        priority = max(-10, min(10, int(d.get("priority") or 0)))
        depends = str(d.get("depends_on") or "")[:200]
        c = conn()
        db.execute(c, "INSERT INTO agent_tasks (title,kind,priority,depends_on,payload,max_attempts,created_at,updated_at) "
                      "VALUES (?,?,?,?,?,?,?,?)",
                   (title, kind, priority, depends,
                    json.dumps(d.get("payload") or {}, ensure_ascii=False),
                    max(1, min(5, int(d.get("max_attempts") or 1))), _now(), _now()))
        row = db.query(c, "SELECT * FROM agent_tasks ORDER BY id DESC LIMIT 1")[0]
        db.execute(c, "INSERT INTO agent_task_log (task_id,ts,level,message) VALUES (?,?,'info','queued')", (row["id"], _now()))
        return jsonify(row), 201

    @app.post("/api/tasks/<int:tid>/status")
    def tasks_status(tid):
        d = request.get_json(silent=True) or {}
        action = str(d.get("status") or "")
        if action not in ("start", "pause", "resume", "cancel", "retry", "done"):
            return jsonify(error="invalid status action"), 400
        c = conn()
        row = _task_row(c, tid)
        if not row:
            return jsonify(error="not found"), 404

        if action == "start":
            if row["status"] == "running" and row["job_state"] == "running":
                return jsonify(ok=True, status="running")
            if row["status"] not in ("queued", "running"):
                return jsonify(error=f"cannot start from {row['status']}"), 409
            if row["kind"] != "local":
                return jsonify(error=f"unsupported task kind for local executor: {row['kind']}"), 409
            dep = _task_dependency_error(c, row)
            if dep:
                return jsonify(error=dep), 409
            if int(row["attempts"] or 0) >= int(row["max_attempts"] or 1):
                return jsonify(error="max attempts reached"), 409
            state = _task_steps(row)
            for s in state["steps"]:
                if s["state"] == "failed":
                    s["state"] = "pending"
            generation = int(row["generation"] or 0) + 1
            token = _uuid.uuid4().hex
            attempts = int(row["attempts"] or 0) + 1
            db.execute(c, "UPDATE agent_tasks SET status='running', job_state='running', executor='local_steps', "
                          "step_state=?, generation=?, attempt_token=?, attempts=?, checkpoint=?, progress=?, "
                          "pause_requested=0, cancel_requested=0, error=NULL, error_class=NULL, heartbeat_at=?, updated_at=? "
                          "WHERE id=?",
                       (json.dumps(state, ensure_ascii=False), generation, token, attempts, state["cursor"],
                        _task_progress(state), _now(), _now(), tid))
            _task_log(c, tid, "info", f"started attempt {attempts}", generation=generation)
            _task_spawn(tid, generation, token)
            return jsonify(ok=True, status="running")

        if action == "pause":
            if row["status"] != "running" or row["job_state"] != "running" or not row["executor"]:
                return jsonify(error=f"cannot pause from {row['status']}"), 409
            db.execute(c, "UPDATE agent_tasks SET pause_requested=1, updated_at=? WHERE id=?", (_now(), tid))
            confirmed = False
            deadline = time.monotonic() + 2.0
            pc = db.connect(app.config["DB_PATH"])
            try:
                while time.monotonic() < deadline:
                    cur = _task_row(pc, tid)
                    if cur and cur["job_state"] == "paused":
                        confirmed = True
                        break
                    time.sleep(0.02)
            finally:
                pc.close()
            if not confirmed:
                return jsonify(error="executor did not confirm pause"), 409
            return jsonify(ok=True, status="paused")

        if action == "resume":
            if row["status"] != "paused":
                return jsonify(error=f"cannot resume from {row['status']}"), 409
            state = _task_steps(row)
            if any(s["state"] != "done" for s in state["steps"][:state["cursor"]]):
                return jsonify(error="invalid checkpoint"), 409
            dep = _task_dependency_error(c, row)
            if dep:
                return jsonify(error=dep), 409
            generation = int(row["generation"] or 0) + 1
            token = _uuid.uuid4().hex
            db.execute(c, "UPDATE agent_tasks SET status='queued', job_state='queued_resume', generation=?, "
                          "attempt_token=?, pause_requested=0, checkpoint=?, updated_at=? WHERE id=?",
                       (generation, token, state["cursor"], _now(), tid))
            _task_log(c, tid, "info", f"resume from checkpoint {state['cursor']}", generation=generation)
            _task_spawn(tid, generation, token)
            return jsonify(ok=True, status="queued")

        if action == "retry":
            if row["status"] != "failed":
                return jsonify(error=f"cannot retry from {row['status']}"), 409
            if int(row["attempts"] or 0) >= int(row["max_attempts"] or 1):
                return jsonify(error="max attempts reached"), 409
            generation = int(row["generation"] or 0) + 1
            db.execute(c, "UPDATE agent_tasks SET status='queued', job_state='queued_retry', generation=?, "
                          "attempt_token=NULL, pause_requested=0, cancel_requested=0, error=NULL, error_class=NULL, "
                          "updated_at=? WHERE id=?", (generation, _now(), tid))
            _task_log(c, tid, "info", "retry queued", generation=generation)
            return jsonify(ok=True, status="queued")

        if action == "cancel":
            generation = int(row["generation"] or 0) + 1
            db.execute(c, "UPDATE agent_tasks SET status='cancelled', job_state='cancelled', cancel_requested=1, "
                          "pause_requested=0, generation=?, updated_at=? WHERE id=?",
                       (generation, _now(), tid))
            _task_log(c, tid, "info", "cancel", generation=generation)
            return jsonify(ok=True, status="cancelled")

        # done: only a genuinely completed executor may be marked done.
        if row["status"] != "running" or row["job_state"] != "completed":
            return jsonify(error="executor has not completed"), 409
        db.execute(c, "UPDATE agent_tasks SET status='done', job_state='completed', progress=100, updated_at=? WHERE id=?",
                   (_now(), tid))
        _task_log(c, tid, "info", "done")
        return jsonify(ok=True, status="done")

    @app.post("/api/tasks/<int:tid>/callback")
    def tasks_callback(tid):
        """Executor callback. Rejected once the generation/attempt token is stale."""
        d = request.get_json(silent=True) or {}
        try:
            generation = int(d.get("generation"))
        except (TypeError, ValueError):
            return jsonify(error="generation required"), 400
        token = str(d.get("attempt_token") or "")
        if not token:
            return jsonify(error="attempt_token required"), 400
        c = conn()
        row = _task_row(c, tid)
        if not row:
            return jsonify(error="not found"), 404
        if row["status"] == "cancelled" or row["cancel_requested"] or row["job_state"] == "cancelled":
            return jsonify(error="stale callback: task cancelled", accepted=False), 409
        if int(row["generation"] or 0) != generation or (row["attempt_token"] or "") != token:
            return jsonify(error="stale callback: generation/attempt mismatch", accepted=False), 409
        event = str(d.get("event") or "progress")
        if event == "failed":
            cur = c.execute("UPDATE agent_tasks SET status='failed', job_state='failed', error=?, "
                            "error_class='CALLBACK_ERROR', updated_at=? WHERE id=? AND generation=? "
                            "AND attempt_token=? AND status!='cancelled'",
                            (str(d.get("error") or "callback failure")[:300], _now(), tid, generation, token))
            c.commit()
            if cur.rowcount == 0:
                return jsonify(error="stale callback", accepted=False), 409
            _task_log(c, tid, "error", "callback failed", generation=generation)
            return jsonify(ok=True, accepted=True, status="failed")
        try:
            progress = max(0, min(100, int(d.get("progress"))))
        except (TypeError, ValueError):
            return jsonify(error="progress required"), 400
        cur = c.execute("UPDATE agent_tasks SET progress=?, heartbeat_at=?, updated_at=? WHERE id=? AND generation=? "
                        "AND attempt_token=? AND status!='cancelled' AND cancel_requested=0",
                        (progress, _now(), _now(), tid, generation, token))
        c.commit()
        if cur.rowcount == 0:
            return jsonify(error="stale callback", accepted=False), 409
        _task_log(c, tid, "info", f"callback progress {progress}", generation=generation)
        return jsonify(ok=True, accepted=True, progress=progress)

    @app.get("/api/tasks/<int:tid>/log")
    def tasks_log(tid):
        return jsonify(db.query(conn(), "SELECT * FROM agent_task_log WHERE task_id=? ORDER BY id", (tid,)))

    # ---------- AI Assistant chat (Directive 018 Addendum §XII) ----------
    @app.get("/api/ai/conversations")
    def ai_conversations():
        q = str(request.args.get("q") or "").strip()[:120]
        archived = request.args.get("archived") == "1"
        rows = db.query(conn(), """SELECT id, title, created_at, updated_at, archived, pinned
            FROM ai_conversations WHERE archived=? AND (?='' OR lower(title) LIKE ?)
            ORDER BY pinned DESC, updated_at DESC LIMIT 100""",
            (1 if archived else 0, q, f"%{q.lower()}%"))
        return jsonify(rows)

    @app.post("/api/ai/conversations/<int:cid>/rename")
    def ai_conversation_rename(cid):
        title = str((request.get_json(silent=True) or {}).get("title") or "").strip()[:120]
        if not title:
            return jsonify(error="title required"), 400
        c = conn()
        if not db.query(c, "SELECT id FROM ai_conversations WHERE id=?", (cid,)):
            return jsonify(error="not found"), 404
        db.execute(c, "UPDATE ai_conversations SET title=?, updated_at=? WHERE id=?", (title, _now(), cid))
        return jsonify(ok=True, title=title)

    @app.post("/api/ai/conversations/<int:cid>/pin")
    def ai_conversation_pin(cid):
        c = conn()
        row = db.query(c, "SELECT pinned FROM ai_conversations WHERE id=?", (cid,))
        if not row:
            return jsonify(ok=False, error="not found"), 404
        value = 0 if row[0].get("pinned") else 1
        db.execute(c, "UPDATE ai_conversations SET pinned=?, updated_at=? WHERE id=?", (value, _now(), cid))
        return jsonify(ok=True, pinned=value)

    @app.post("/api/ai/conversations/<int:cid>/archive")
    def ai_conversation_archive(cid):
        d = request.get_json(silent=True) or {}
        value = 0 if d.get("restore") else 1
        c = conn()
        if not db.query(c, "SELECT id FROM ai_conversations WHERE id=?", (cid,)):
            return jsonify(error="not found"), 404
        db.execute(c, "UPDATE ai_conversations SET archived=?, updated_at=? WHERE id=?", (value, _now(), cid))
        return jsonify(ok=True, archived=value)

    @app.delete("/api/ai/conversations/<int:cid>")
    def ai_conversation_delete(cid):
        d = request.get_json(silent=True) or {}
        if d.get("confirm") is not True:
            return jsonify(error="confirmation required"), 400
        c = conn()
        if not db.query(c, "SELECT id FROM ai_conversations WHERE id=?", (cid,)):
            return jsonify(error="not found"), 404
        db.execute(c, "DELETE FROM ai_messages WHERE conversation_id=?", (cid,))
        db.execute(c, "DELETE FROM ai_conversations WHERE id=?", (cid,))
        return jsonify(ok=True)

    @app.post("/api/ai/conversations")
    def ai_conversation_new():
        title = str((request.get_json(silent=True) or {}).get("title") or "Cuộc trò chuyện mới")[:120]
        cur = conn()
        db.execute(cur, "INSERT INTO ai_conversations (title, created_at, updated_at) VALUES (?,?,?)",
                   (title, _now(), _now()))
        row = db.query(cur, "SELECT id, title, created_at, updated_at FROM ai_conversations ORDER BY id DESC LIMIT 1")
        return jsonify(row[0])

    @app.get("/api/ai/actions")
    def ai_actions_list():
        return jsonify(app.config["ACTION_REGISTRY"].list())

    @app.post("/api/ai/actions/run")
    def ai_actions_run():
        d = request.get_json(silent=True) or {}
        results = app.config["ACTION_REGISTRY"].run_proposal(
            d, confirmed=d.get("confirm") is True, max_steps=4)
        return jsonify(ok=all(r.ok for r in results),
                       results=[{"tool": r.tool, "ok": r.ok, "data": r.data, "error": r.error} for r in results])

    @app.get("/api/ai/capabilities")
    def ai_capabilities_registry():
        """Machine-readable AFFtool capability contracts (P1). No model IDs."""
        from app.ai.capabilities import list_capabilities, navigation_target
        return jsonify(ok=True, capabilities=list_capabilities(),
                       navigation_targets=navigation_target("product", 0) is not None,
                       hardcoded_models=False)

    @app.post("/api/ai/context")
    def ai_context_compile():
        """Bounded internal retrieval package — zero generation, zero billing."""
        d = request.get_json(silent=True) or {}
        from app.ai.retrieval import compile_context
        try:
            cid = int(d.get("conversation_id") or 0) or None
            pid = int(d.get("product_id") or 0) or None
            budget = int(d.get("budget") or 2000)
        except (TypeError, ValueError):
            return jsonify(ok=False, error="invalid context request"), 400
        scopes = [str(x) for x in (d.get("scopes") or [])][:6]
        out = compile_context(conn(), message=str(d.get("message") or "")[:4000],
                              scopes=scopes, conversation_id=cid, product_id=pid,
                              budget=max(200, min(budget, 12000)))
        return jsonify(ok=True, **out)

    @app.post("/api/ai/context-preview")
    def ai_context_preview():
        """Show exactly what would enter the prompt — no generation, no billing."""
        d = request.get_json(silent=True) or {}
        from app.ai.task_router import compact_product, recent_history, trim_context, estimate_tokens
        message = str(d.get("message") or "")[:2000]
        try:
            cid = int(d.get("conversation_id") or 0)
        except (TypeError, ValueError):
            return jsonify(ok=False, error="conversation_id không hợp lệ",
                           error_class="INVALID_REQUEST"), 400
        contexts = [str(x) for x in (d.get("contexts") or []) if str(x) in ("product", "document")]
        parts = []
        product = None
        if "product" in contexts and d.get("product_id"):
            row = db.query(conn(), "SELECT * FROM products WHERE id=?", (d["product_id"],))
            if row:
                product = compact_product(row[0], message)
                parts.append("Sản phẩm: " + json.dumps(product, ensure_ascii=False, default=str))
        hist = recent_history(conn(), cid, message)
        if hist:
            parts.append("Lịch sử liên quan: " + hist)
        parts.append("Câu hỏi: " + message)
        s = ai_settings()
        text, truncated = trim_context(parts, 8000 if s.get("ai_mode") != "ECO" else 4000)
        return jsonify(ok=True, product=product, history=hist, preview=text,
                       truncated=truncated, est_input_tokens=estimate_tokens(text))

    @app.get("/api/ai/conversations/<int:cid>/messages")
    def ai_conversation_messages(cid):
        rows = db.query(conn(), """SELECT role, content, model, input_tokens, output_tokens, metadata_json, created_at
            FROM ai_messages WHERE conversation_id=? ORDER BY id""", (cid,))
        for row in rows:
            raw = row.pop("metadata_json", None)
            if raw:
                try:
                    row["execution"] = json.loads(raw)
                except (ValueError, TypeError):
                    row["execution"] = None
            else:
                row["execution"] = None
                if row.get("role") == "assistant" and row.get("model"):
                    # Legacy rows predating execution metadata: expose only
                    # what was recorded at the time, never current defaults.
                    row["execution"] = {"model_id": row["model"], "model": row["model"],
                                        "connection_id": "", "provider": "", "status": "RECORDED"}
        return jsonify(rows)

    @app.get("/api/research/intent")
    def research_intent_preview():
        """Zero-AI scope preview for editable chips."""
        message = str(request.args.get("q") or request.args.get("goal") or "").strip()[:2000]
        from app import research_scope as rs
        scope = rs.parse_research_scope({"goal": message})
        return jsonify(ok=True, scope=scope, chips=rs.scope_chips(scope),
                       ai_calls=0, generated_at=_now())

    @app.post("/api/ai/chat")
    def ai_chat():
        """Context-scoped assistant chat. Only user-selected data is attached."""
        data = request.get_json(silent=True) or {}
        message = str(data.get("message") or "").strip()
        if len(message) > 4000:
            out = {"ok": False, "error": "Tin nhắn không hợp lệ", "state": "FAILED"}
            return jsonify(out), 400
        # Validate EVERY request field BEFORE claiming the single AI slot; a
        # malformed value must never wedge the lifecycle in PREPARING (D2).
        try:
            requested_out = int(data.get("max_tokens") or 0)
        except (TypeError, ValueError):
            return jsonify(ok=False, error="max_tokens không hợp lệ",
                           error_class="INVALID_REQUEST"), 400
        if requested_out < 0:
            return jsonify(ok=False, error="max_tokens không hợp lệ",
                           error_class="INVALID_REQUEST"), 400
        try:
            cid = int(data["conversation_id"]) if data.get("conversation_id") not in (None, "") else None
        except (TypeError, ValueError):
            return jsonify(ok=False, error="conversation_id không hợp lệ",
                           error_class="INVALID_REQUEST"), 400
        request_mode = str(data.get("mode") or "chat")
        if request_mode not in ("chat", "deep_research"):
            request_mode = "chat"
        contexts = data.get("contexts") or []
        if not isinstance(contexts, list):
            contexts = []
        allowed_ctx = {"product", "customer", "campaign", "content", "performance", "finance", "experiment"}
        contexts = [c for c in contexts if c in allowed_ctx][:7]
        product_id = data.get("product_id")

        # Authoritative lifecycle: claim the global AI slot BEFORE any work.
        from app.ai import task_lifecycle as life
        from app.ai.manager import ai_task_key
        fp = life.fingerprint_payload(
            message=message, cid=str(cid or ""), contexts=sorted(contexts),
            product_id=str(product_id or ""), request_mode=request_mode,
            max_tokens=str(data.get("max_tokens") or ""))
        task_id = str(data.get("task_id") or "")
        req_id = str(data.get("request_id") or request.headers.get("X-Request-ID") or
                     request.headers.get("Idempotency-Key") or "")
        if not req_id:
            req_id = ai_task_key(fp + "|" + str(time.time()))
        if not task_id:
            task_id = "run-" + ai_task_key(req_id + "|" + fp)[:20]
        run, claim_error = life.begin(conn(), task_id=task_id, request_id=req_id,
                                      payload={"message": message, "conversation_id": cid,
                                               "contexts": contexts}, fingerprint=fp)
        if claim_error == "busy":
            out = run.public()
            out.update(ok=False, error="Một tác vụ AI đang xử lý. Chờ tác vụ hiện tại kết thúc.",
                       error_class="BUSY", duplicate_suppressed=True)
            return jsonify(out), 409
        if run and run.state in ("CANCELLING", "CANCELLED", "RECONCILING", "UNKNOWN"):
            out = run.public()
            out.update(ok=False, error="Tác vụ đã được hủy hoặc đang đối soát.",
                       error_class="CANCELLED", duplicate_suppressed=True,
                       request_id=req_id)
            return jsonify(out), 409
        if claim_error == "request_id_conflict":
            return jsonify(ok=False, error=life.request_id_mismatch_message(),
                           error_class="INVALID_REQUEST", task_id=task_id), 400
        if claim_error == "duplicate":
            prior_ledger = db.query(conn(), "SELECT response FROM ai_request_ledger WHERE key=?",
                                    (ai_task_key("task|" + req_id),))
            out = json.loads(prior_ledger[0]["response"]) if prior_ledger else dict(run.result or {})
            # A replay must reproduce the prior outcome. Never invent success
            # when no completed result exists (audit: fake ok:true without text).
            if not out or (out.get("ok") and not str(out.get("text") or "").strip()):
                out = {"ok": False, "error": "Yêu cầu trước đó chưa có kết quả hợp lệ.",
                       "error_class": out.get("error_class") or "INVALID_REQUEST",
                       "state": run.state or "FAILED"}
            out.update(cached=True, duplicate_suppressed=True, task_id=task_id,
                       state=run.state, request_id=req_id)
            return jsonify(out)

        # Build ONLY the context the user explicitly opted into. No full DB dump.
        parts = []
        if "product" in contexts:
            rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (product_id,)) if product_id else []
            if rows:
                from app.ai.task_router import compact_product
                p = _enrich(rows[0])
                keep = compact_product(p, message)
                parts.append("Sản phẩm (do người dùng chọn): " + json.dumps(keep, ensure_ascii=False, default=str))
        page_snapshot = data.get("page_snapshot")
        if isinstance(page_snapshot, dict):
            keep = {k: page_snapshot.get(k) for k in
                    ("name", "price", "currency", "rating", "platform", "source_url",
                     "captured_at", "snapshot_signature", "saved_product_id") if page_snapshot.get(k) is not None}
            parts.append("Snapshot trang người dùng đang xem (CHƯA chắc đã lưu; KHÔNG phải dữ liệu marketplace verified): "
                         + json.dumps(keep, ensure_ascii=False, default=str)[:1200])
        if "finance" in contexts:
            try:
                from app.finance import portfolio_finance
                f = portfolio_finance(conn())
                keep = {k: f.get(k) for k in ("revenue", "verified_revenue", "profit", "orders") if k in f}
                parts.append("Tài chính (tổng hợp, do người dùng chọn): " + json.dumps(keep, ensure_ascii=False, default=str))
            except Exception:  # noqa: BLE001
                pass
        for ctx in ("customer", "campaign", "content", "performance", "experiment"):
            if ctx in contexts:
                parts.append(f"[Ngữ cảnh {ctx}: người dùng đã chọn nhưng chưa có bộ lọc dữ liệu cụ thể — không suy diện.]")
        research_version = ""
        if request_mode == "deep_research":
            # Local-first deep research: compact evidence from REAL saved sources.
            # No market-size/search-volume invention; missing sources stay explicit.
            from app import research_scope as rs
            scope_input = {**(data.get("parsed_scope") if isinstance(data.get("parsed_scope"), dict) else {}),
                           **(data.get("scope") if isinstance(data.get("scope"), dict) else {})}
            research_id = str(data.get("research_id") or scope_input.get("research_id") or "")
            if not product_id and research_id:
                saved = db.query(conn(), "SELECT scope_json,source FROM ai_saved_results WHERE research_id=? "
                                 "OR result_id=? ORDER BY created_at DESC LIMIT 1",
                                 (research_id, research_id))
                if saved:
                    try:
                        scope_input = json.loads(saved[0]["scope_json"] or "{}") if saved[0].get("scope_json") else scope_input
                    except (ValueError, TypeError):
                        pass
            scope = rs.parse_research_scope({**data, **scope_input, "goal": scope_input.get("goal") or message})
            all_products = db.query(conn(), "SELECT id,product_id,name,platform,price,commission_rate,"
                                    "rating,review_count,collected_at,last_updated,shop_id,source,"
                                    "source_url,product_url,category,shop_name FROM products")
            rp = [p for p in all_products if rs.product_matches_scope(p, scope)]
            if product_id:
                rp = [p for p in rp if p["id"] == product_id]
            # Product-list mode is only allowed when the MESSAGE actually asks
            # for a product catalogue; otherwise scope stays empty and the AI
            # must not receive an unrelated newest-10 dump.
            wants_catalogue = any(t in message.lower() for t in
                                  ("sản phẩm", "danh sách", "so sánh", "đề xuất", "top", "cơ hội"))
            if not rp and wants_catalogue and product_id:
                rp = [p for p in all_products if p["id"] == product_id]
            rp = rp[:10]
            ids = [p["id"] for p in rp]
            ph = ",".join("?" for _ in ids)
            rr = db.query(conn(), f"SELECT id,product_id,rating,review_text,source_url,collected_at "
                                  f"FROM reviews WHERE product_id IN ({ph}) ORDER BY collected_at DESC LIMIT 20", ids) if ids else []
            hh = db.query(conn(), f"SELECT id,product_id,price,sales_volume,rating,review_count,source,recorded_at "
                                  f"FROM product_history WHERE product_id IN ({ph}) "
                                  f"ORDER BY recorded_at DESC LIMIT 20", ids) if ids else []
            aa = db.query(conn(), f"SELECT id,product_id,kind,content,data_status,created_at FROM ai_analyses "
                                  f"WHERE product_id IN ({ph}) ORDER BY created_at DESC LIMIT 8", ids) if ids else []
            saved_reports = db.query(conn(), "SELECT result_id,title,source,data_version,created_at,content "
                                     "FROM ai_saved_results WHERE research_id=? OR result_id=? "
                                     "ORDER BY created_at DESC LIMIT 3", (research_id, research_id)) if research_id else []
            handed = data.get("snapshot") if isinstance(data.get("snapshot"), dict) else None
            snap = handed or rs.evidence_snapshot(rp, rr, hh, aa)
            research_version = rs.evidence_version(rp, rr, hh, aa, extra=str(research_id) + json.dumps(scope, sort_keys=True))
            parts.append("CHẾ ĐỘ NGHIÊN CỨU SÂU (local-first): chỉ dùng dữ liệu AFFtool đã lưu/capture/import "
                         "khớp Research Scope; không suy ra quy mô thị trường, search volume hay conversion khi không có nguồn.")
            parts.append("Research Scope: " + json.dumps(scope, ensure_ascii=False))
            if research_id:
                parts.append(f"Research ID: {research_id}")
            parts.append("EVIDENCE IDS: " + json.dumps({
                "products": [p["id"] for p in rp],
                "reviews": [r["id"] for r in rr],
                "history": [h["id"] for h in hh],
                "analyses": [a["id"] for a in aa]}, ensure_ascii=False))
            parts.append("EVIDENCE SNAPSHOT (compact, có source_url/timestamp): " +
                         json.dumps(snap, ensure_ascii=False))
            parts.append("SAVED REPORTS (tiêu đề/trích đoạn ngắn): " + json.dumps([
                {"result_id": s["result_id"], "title": s["title"], "source": s["source"],
                 "data_version": s["data_version"], "created_at": s["created_at"],
                 "excerpt": str(s["content"])[:400]} for s in saved_reports], ensure_ascii=False))
            gaps = []
            if not rp:
                gaps.append("không có sản phẩm nào khớp Research Scope")
            if not rr:
                gaps.append("không có review của đúng sản phẩm trong scope")
            if not hh:
                gaps.append("không có lịch sử giá trong scope")
            if not saved_reports:
                gaps.append("không có báo cáo đã lưu cho Research ID")
            parts.append("MISSING/PARTIAL: " + ("; ".join(gaps) if gaps else "không phát hiện thiếu trong scope")
                         + "; cố định: market_api/search_volume/competitor_live")
            parts.append(f"DATA_VERSION={research_version}; scope_products={len(rp)}; "
                         f"reviews={len(rr)}; coverage=local_only")

        life.transition(conn(), task_id, "PREPARING")
        import re
        from app.ai.task_router import recent_history, trim_context, estimate_tokens, task_kind, try_local
        hist = recent_history(conn(), cid, message)
        if hist:
            parts.append("Hội thoại gần đây:\n" + hist)
        idem_key = ai_task_key("task|" + req_id)
        # Deterministic local work is resolved BEFORE model verification: a
        # zero-token arithmetic/data query must never depend on a model catalog.
        local_hint = bool(re.search(
            r"(?:hoa hồng|commission)\s*\d+(?:\.\d+)?\s*%|lợi nhuận\s+\d|roi|hoàn vốn|"
            r"tìm sản phẩm|tra cứu sản phẩm|sắp xếp sản phẩm|lọc sản phẩm|thống kê sản phẩm|"
            r"trùng sản phẩm|đếm sản phẩm", message.lower()))
        if message.startswith("/calc ") or task_kind(message) == "LOCAL_ONLY" or local_hint:
            local = try_local(message, conn(), cid, product_id if "product" in contexts else None)
            if local is not None:
                payload = {"ok": True, "text": local, "provider": "local",
                           "model": "local-rule-engine", "local_only": True,
                           "input_tokens": 0, "output_tokens": 0, "latency_ms": 0,
                           "state": "COMPLETED", "task_id": task_id, "request_id": req_id,
                           "request_mode": request_mode, "data_version": research_version}
                try:
                    conn().execute("INSERT OR REPLACE INTO ai_request_ledger (key,response,created_at) VALUES (?,?,?)",
                                   (idem_key, json.dumps(payload, ensure_ascii=False), _now()))
                    conn().commit()
                except Exception:  # noqa: BLE001
                    pass
                if cid:
                    try:
                        db.execute(conn(), "INSERT INTO ai_messages (conversation_id,role,content,created_at) VALUES (?,?,?,?)",
                                   (cid, "user", message, _now()))
                        db.execute(conn(), "INSERT INTO ai_messages (conversation_id,role,content,created_at) VALUES (?,?,?,?)",
                                   (cid, "assistant", local, _now()))
                    except Exception:  # noqa: BLE001
                        pass
                life.finish(conn(), task_id, result=payload)
                return jsonify(payload)

        s = ai_settings()
        # Deterministic local pre-router: arithmetic and internal lookups
        # never need a generation call, so never escalate them to an agent.
        import re
        from app.ai.task_router import task_kind
        local_hint = bool(re.search(
            r"(?:hoa hồng|commission)\s*\d+(?:\.\d+)?\s*%|lợi nhuận\s+\d|roi|hoàn vốn|"
            r"tìm sản phẩm|tra cứu sản phẩm|sắp xếp sản phẩm|lọc sản phẩm|thống kê sản phẩm|"
            r"trùng sản phẩm|đếm sản phẩm", message.lower()))
        from app.ai import dual_agent as dual
        from app.ai.model_selection import normalize_entries, resolve_role, select_models
        from app.ai.connection_store import composite_model_key as _cmk
        preferred_agent = str(data.get("agent_id") or "") or None
        route_decision = dual.route(message, request_mode,
                                    local_hint=bool(local_hint),
                                    preferred_agent=preferred_agent)
        agent_id = route_decision.agent_id or dual.AGENT_FAST
        surface = str(data.get("surface") or "").strip().lower()
        role = "studio" if surface == "studio" else (
            "research" if agent_id == dual.AGENT_RESEARCH else "fast")
        instr_agent_id = dual.AGENT_FAST if role == "studio" else agent_id
        # Model identity is (connection_id, model_id). Only catalogue entries
        # (discovered or manually registered) may back a generation; a bare
        # configured string is never proof and never silently rerouted.
        orch = connections()
        try:
            registry_rows = registry_entries()
        except Exception:  # noqa: BLE001 - fall back to raw registry rows
            registry_rows = [m for c in orch.active_connections()
                             for m in orch.store.list_models(c.connection_id, recent_only=True)]
        entries = normalize_entries(registry_rows)
        by_key = {e["key"]: e for e in entries}
        routing_mode = "role_binding"
        bound_model = None
        manual_key = str(data.get("model_key") or "").strip()
        if not manual_key and data.get("connection_id") and data.get("model_id"):
            manual_key = _cmk(str(data.get("connection_id")), str(data.get("model_id")))
        elif not manual_key and data.get("model_id") and data.get("connection_id") is None \
                and data.get("manual_model") is True:
            manual_key = str(data.get("model_id"))
        if manual_key:
            if "|" in manual_key:
                bound_model = by_key.get(manual_key)
            else:  # bare manual ID: only unambiguous across connections
                hits = [e for e in entries if e["model_id"] == manual_key]
                bound_model = hits[0] if len(hits) == 1 else None
            if not bound_model:
                out = {"ok": False, "error": "Model đã chọn không có trong danh mục đã khám phá.",
                       "error_class": "MODEL_NOT_REGISTERED", "state": "FAILED",
                       "task_id": task_id, "request_id": req_id, "hardcoded": False}
                life.finish(conn(), task_id, result=out, error_class="MODEL_NOT_REGISTERED",
                            error=out["error"], state="FAILED")
                return jsonify(out), 400
            routing_mode = "manual"
        else:
            bound_model = resolve_role(entries, s, role)
            if not bound_model:
                # Automatic routing (Desktop/Studio picker "Tự động" and the
                # Extension): deterministic heuristic over the live catalogue.
                auto = select_models(entries, settings=None)
                bound_model = auto.research if role == "research" else auto.fast
                routing_mode = "auto"
        if not bound_model or not bound_model.get("model_id"):
            out = {"ok": False, "error": "Chưa có model khả dụng. Kết nối API và tải danh sách model thực tế.",
                   "error_class": "NO_MODEL", "state": "FAILED", "task_id": task_id,
                   "request_id": req_id, "hardcoded": False}
            life.finish(conn(), task_id, result=out, error_class="NO_MODEL",
                        error=out["error"], state="FAILED")
            return jsonify(out), 503
        agent = app.config["AI_AGENTS"][instr_agent_id]
        if bound_model and bound_model.get("model_id"):
            agent = replace(agent, model=bound_model["model_id"])
        # The route is local/deterministic (zero LLM calls); the selected policy
        # must shape both the context budget and the outbound model binding.
        mode = AI_MODES.get(s.get("ai_mode", "ECO"), AI_MODES["ECO"])
        # Task-specific ceilings: never spend the full mode budget by default.
        low = message.lower()
        TASK_CAPS = {"chat": (1000, 500), "product": (2000, 800), "review": (3000, 800),
                     "content": (2000, 1200), "compare": (3000, 1000)}
        cap_in, cap_out = TASK_CAPS["product"] if "phân tích sản phẩm" in low else \
                          TASK_CAPS["review"] if any(k in low for k in ("review", "đánh giá")) else \
                          TASK_CAPS["content"] if any(k in low for k in ("viết", "kịch bản", "nội dung")) else \
                          TASK_CAPS["compare"] if "so sánh" in low else TASK_CAPS["chat"]
        parts.append(f"Ngân sách ngữ cảnh: {min(mode['input'], cap_in)} tokens (chế độ {s.get('ai_mode','ECO')}).")
        ctx_text, truncated = trim_context(parts, min(mode["input"], cap_in))
        if truncated:
            ctx_text += "\n[CẢNH BÁO: ngữ cảnh đã được cắt gọn để giữ ngân sách. Không kết luận chắc chắn khi thiếu dữ liệu.]"
        max_out = min(requested_out or int(s["max_tokens"]), mode["output"],
                      cap_out, agent.max_output_tokens)
        cap_in = min(cap_in, agent.max_input_tokens)
        system = agent.instructions
        if data.get("confirm_deep") is not True and s.get("ai_mode") == "DEEP" and mode["output"] > 1500:
            max_out = min(max_out, 1500)  # DEEP needs explicit confirmation for larger output

        user_text = message
        if ctx_text:
            user_text = "Dữ liệu được người dùng cho phép:\n" + ctx_text + "\n\nCâu hỏi: " + message
        # Enforce the cap on the FULL outbound payload (system + question + context).
        # estimate_tokens is conservative; this is an estimate, not an exact tokenizer.
        prompt = system + "\n\n" + user_text
        est_total = estimate_tokens(prompt)
        if est_total > min(mode["input"], cap_in):
            out = {"ok": False, "error": f"Tổng payload ước tính {est_total} tokens vượt hạn mức tác vụ "
                   f"{min(mode['input'], cap_in)}. Hãy ngắn gọn hơn hoặc chọn ít dữ liệu hơn.",
                   "error_class": "TOKEN_LIMIT", "state": "FAILED", "task_id": task_id,
                   "request_id": req_id, "estimated_input_tokens": est_total}
            life.finish(conn(), task_id, result=out, error_class="TOKEN_LIMIT",
                        error=out["error"], state="FAILED")
            return jsonify(out), 400
        manager = app.config["AI_MANAGER"]
        life.transition(conn(), task_id, "QUEUED")
        life.transition(conn(), task_id, "CONNECTING")
        reservation_id = "res-" + ai_task_key(f"{task_id}|{req_id}")
        life.bind_reservation(conn(), task_id, reservation_id)
        # Execute through the EXACT connection bound to the resolved model.
        # Legacy conn-legacy shares the manager's genzshop provider (possibly
        # mutated only for this call); any other connection uses a per-request
        # provider view built by the orchestrator — shared providers are never
        # mutated and the manager never falls back to a different provider.
        bound = app.config["AI_AGENTS"][agent_id]
        selected_connection = str(bound_model.get("connection_id") or "")
        selected_model = str(bound_model.get("model_id") or "")
        selected_provider_type = str(bound_model.get("provider_type") or "")
        selected_provider_name = str(bound_model.get("provider_name") or "")
        reasoning_level = str(data.get("reasoning_level") or "auto").strip().lower()
        if reasoning_level not in ("auto", "low", "medium", "high", "extra_high"):
            reasoning_level = "auto"
        gateway_provider = None
        original_model = None
        view_name = None
        try:
            particular_provider, particular_record = orch.provider(
                selected_connection, model=selected_model)
        except Exception:  # noqa: BLE001 - resolve_provider failure is fail-closed below
            particular_provider, particular_record = None, None
        if selected_connection == "conn-legacy":
            gateway_provider = manager.get("genzshop") or (
                manager.providers[0] if getattr(manager, "providers", None) else None)
            # Keep the exact provider the tests/manager registered; only bind
            # its model for this call and restore afterwards.
            original_model = getattr(gateway_provider, "model", "") if gateway_provider is not None else None
            if gateway_provider is not None:
                gateway_provider.model = selected_model
            if particular_record is not None:
                selected_provider_type = selected_provider_type or particular_record.provider_type
        elif particular_provider is not None:
            gateway_provider = particular_provider
            # UniversalProvider.name is always "genzshop"; give the view a
            # unique name so the manager selects ONLY this connection and the
            # cache key (provider name + model + identity) stays distinct.
            view_name = f"conn:{selected_connection}"
            gateway_provider.name = view_name
            manager.register_view(gateway_provider)
        else:
            out = {"ok": False, "error": "Connection đã bind không khả dụng; không tự chuyển provider.",
                   "error_class": "CONNECTION_UNAVAILABLE", "state": "FAILED",
                   "task_id": task_id, "request_id": req_id,
                   "connection_id": selected_connection, "model_id": selected_model,
                   "provider_type": selected_provider_type}
            life.finish(conn(), task_id, result=out, error_class="CONNECTION_UNAVAILABLE",
                        error=out["error"], state="FAILED")
            return jsonify(out), 503
        exec_provider_name = getattr(gateway_provider, "name", "") if gateway_provider is not None else ""
        if gateway_provider is not None:
            try:
                advance_gateway = manager.will_generate(prompt, max_out, exec_provider_name)
            except Exception:  # noqa: BLE001
                advance_gateway = False
            if advance_gateway:
                life.mark_generation(conn(), task_id)
        life.transition(conn(), task_id, "GENERATING")
        try:
            # Provider name/type for usage ledger comes from the BOUND
            # connection (never inferred from another provider).
            if not selected_provider_name:
                from app.ai.connections import PROVIDER_TYPES as _PT
                _spec = _PT.get(selected_provider_type)
                selected_provider_name = _spec.label if _spec else (selected_provider_type or "genzshop")
            result = manager.complete(
                prompt, prefer=exec_provider_name, max_tokens=max_out,
                allow_fallback=False, use_cache=True,
                max_input_tokens=min(mode["input"], cap_in),
                meta=dict(task_id=task_id, request_id=req_id,
                          reservation_id=reservation_id,
                          conversation_id=str(cid or ""), module="ai_chat",
                          agent_id=agent_id, role=role,
                          agent_model=selected_model,
                          connection_id=selected_connection,
                          provider_type=selected_provider_type,
                          protocol=selected_provider_type or "anthropic",
                          provider_name=selected_provider_name,
                          reasoning_level=reasoning_level))
        except Exception as exc:  # noqa: BLE001 - never leave the task stuck
            out = {"ok": False, "error": str(exc)[:200], "error_class": "NETWORK_ERROR",
                   "state": "UNKNOWN", "task_id": task_id, "request_id": req_id,
                   "connection_id": selected_connection, "model_id": selected_model,
                   "provider": selected_provider_name, "provider_type": selected_provider_type,
                   "risk_note": "Gateway outcome unknown; token có thể đã phát sinh."}
            life.reconcile_unknown(conn(), task_id, error_class="NETWORK_ERROR", error=out["error"])
            return jsonify(out), 400
        finally:
            if view_name:
                manager.unregister_view(view_name)
            elif selected_connection == "conn-legacy" and gateway_provider is not None:
                gateway_provider.model = original_model
        reported_model = str(getattr(result, "model", "") or selected_model)
        exec_provider_display = selected_provider_name or result.provider or exec_provider_name
        execution = {
            "connection_id": selected_connection,
            "provider": exec_provider_display,
            "provider_name": exec_provider_display,
            "provider_type": selected_provider_type,
            "model": reported_model,
            "model_id": reported_model,
            "agent_id": agent_id,
            "agent_name": agent.display_name if role != "studio" else "Multimodal Studio",
            "role": role,
            "routing_mode": routing_mode,
            "reasoning_level": reasoning_level,
            "reasoning_tokens": int(getattr(result, "reasoning_tokens", 0) or 0),
            "input_tokens": int(result.input_tokens or 0),
            "output_tokens": int(result.output_tokens or 0),
            "cached_tokens": int(getattr(result, "cached_tokens", 0) or 0),
            "cost": getattr(result, "cost", None),
            "status": "COMPLETED" if result.ok and not result.mock else "FAILED",
            "latency_ms": int(result.latency_ms or 0),
            "cached": bool(result.cached),
            "request_id": result.request_id or req_id,
            "model_key": f"{selected_connection}|{selected_model}",
        }
        payload = {"ok": result.ok and not result.mock, "text": result.text,
                   "model": reported_model, "model_id": reported_model,
                   "provider": exec_provider_display, "provider_name": exec_provider_display,
                   "provider_type": selected_provider_type,
                   "connection_id": selected_connection,
                   "model_key": execution["model_key"],
                   "execution": execution,
                   "reasoning_level": reasoning_level,
                   "reasoning_tokens": execution["reasoning_tokens"],
                   "cached": result.cached, "mock": result.mock,
                   "agent_id": agent_id, "agent_name": execution["agent_name"],
                   "role": role,
                   "route": route_decision.public(),
                   "max_tokens": max_out, "mode": s.get("ai_mode", "ECO"),
                   "request_mode": request_mode, "data_version": research_version,
                   "source": "deep_research" if request_mode == "deep_research" else "ai_chat",
                   "context_truncated": truncated, "task_id": task_id, "request_id": req_id,
                   "state": "COMPLETED" if result.ok and not result.mock else "FAILED",
                   "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                   "latency_ms": result.latency_ms}
        if not result.ok:
            eclass = life.ERROR_MAP.get(result.error_class, "PROVIDER_ERROR")
            if "mismatch" in (result.error or "").lower():
                eclass = "USAGE_MISMATCH"
            if result.error_class == "budget" and "input" in result.error:
                eclass = "TOKEN_LIMIT"
            uncertain = eclass in ("TIMEOUT", "NETWORK_ERROR")
            state = "UNKNOWN" if uncertain else "FAILED"
            risk = ("Không thể xác định gateway đã xử lý hay chưa; token có thể đã phát sinh. "
                    "Không tự retry.") if uncertain else ""
            payload.update(error=result.error, error_class=eclass, status=result.status,
                           state=state, risk_note=risk)
            if uncertain:
                life.reconcile_unknown(conn(), task_id, error_class=eclass, error=result.error)
            else:
                life.finish(conn(), task_id, result=payload, error_class=eclass,
                            error=result.error or eclass, state=state,
                            gateway_confirmed=(result.status or 0) >= 400)
            return jsonify(payload), 400
        # Validate response: empty or mock output is not a valid final answer.
        if not result.text.strip() or result.mock:
            payload.update(ok=False, error="Phản hồi từ nhà cung cấp không đúng định dạng.",
                           error_class="INVALID_RESPONSE", state="FAILED")
            life.finish(conn(), task_id, result=payload, error_class="INVALID_RESPONSE",
                        error=payload["error"], state="FAILED")
            return jsonify(payload), 400
        # Late provider response after cancellation must not create a final message.
        current = life.get_run(conn(), task_id)
        if current and current.cancellation_requested:
            life.mark_transport_cancelled(conn(), task_id)
            out = {"ok": False, "error": "Đã hủy trước khi phản hồi đến; gateway có thể đã hoàn tất.",
                   "error_class": "CANCELLED", "state": "UNKNOWN", "task_id": task_id,
                   "request_id": req_id, "execution": execution,
                   "risk_note": "Phản hồi đến muộn sau cancel; không lưu final message."}
            life.finish(conn(), task_id, result=out, error_class="CANCELLED",
                        error=out["error"], state="UNKNOWN")
            return jsonify(out), 409
        if cid:
            try:
                c = conn()
                db.execute(c, "INSERT INTO ai_messages (conversation_id, role, content, model, input_tokens, output_tokens, created_at) VALUES (?,?,?,?,?,?,?)",
                           (cid, "user", message, "", 0, 0, _now()))
                db.execute(c, "INSERT INTO ai_messages (conversation_id, role, content, model, input_tokens, output_tokens, metadata_json, created_at) VALUES (?,?,?,?,?,?,?,?)",
                           (cid, "assistant", result.text, reported_model, result.input_tokens, result.output_tokens,
                            json.dumps(execution, ensure_ascii=False), _now()))
                db.execute(c, "UPDATE ai_conversations SET updated_at=? WHERE id=?", (_now(), cid))
            except Exception as exc:  # noqa: BLE001
                app.logger.warning("chat history write failed: %s", type(exc).__name__)
        try:
            conn().execute("INSERT OR REPLACE INTO ai_request_ledger (key,response,created_at) VALUES (?,?,?)",
                           (idem_key, json.dumps(payload, ensure_ascii=False), _now()))
            conn().commit()
        except Exception:  # noqa: BLE001
            pass
        life.finish(conn(), task_id, result=payload, gateway_confirmed=True)
        # Backend is the single source of truth: a fresh, real (non-cache,
        # non-mock) chat response against the CURRENT configuration is valid
        # proof of a live connection. Persist it with the same fingerprint the
        # status endpoint checks so every UI surface synchronizes immediately.
        if not getattr(result, "mock", False) and not getattr(result, "cached", False):
            try:
                from app.ai.connection_state import state_from_probe
                live_state = state_from_probe(
                    result, _current_evidence(reported_model=result.model or s.get("model", ""),
                                              request_id=result.request_id or "",
                                              stop_reason=result.stop_reason or "",
                                              input_tokens=result.input_tokens,
                                              output_tokens=result.output_tokens,
                                              latency_ms=result.latency_ms),
                    key_configured=True, active=True)
                if live_state.status == "VERIFIED":
                    _persist_connection_state(live_state)
            except Exception as exc:  # noqa: BLE001 - never fail a completed chat
                app.logger.warning("connection state sync failed: %s", type(exc).__name__)
        return jsonify(payload)

    def dashboard_read_model(c, since=None, until=None):
        """Small SQL aggregates for dashboard KPIs.

        Totals are computed in SQL over full tables; previews are separate
        bounded lists. This never loads whole products/tasks/analyses tables.
        """
        def one(sql, args=()):
            return db.query(c, sql, args)[0]
        aggregates = one("""
            SELECT
              (SELECT COUNT(*) FROM products) AS products_total,
              (SELECT COUNT(DISTINCT product_id) FROM watchlist) AS watched_total,
              (SELECT COUNT(*) FROM agent_tasks WHERE COALESCE(LOWER(status),'') NOT IN ('done','completed','cancelled','canceled')) AS open_tasks_total,
              (SELECT COUNT(*) FROM ai_analyses) AS analyses_total,
              (SELECT COUNT(*) FROM ai_saved_results) AS saved_results_total
        """)
        open_preview = db.query(c, """SELECT id,title,status,created_at FROM agent_tasks
            WHERE COALESCE(LOWER(status),'') NOT IN ('done','completed','cancelled','canceled')
            ORDER BY COALESCE(created_at,'') DESC LIMIT 5""")
        analysis_preview = db.query(c, """SELECT a.id,a.product_id,a.kind,a.data_status,a.created_at,p.name
            FROM ai_analyses a LEFT JOIN products p ON p.id=a.product_id
            ORDER BY a.id DESC LIMIT 5""")
        return {**aggregates, "open_tasks_preview": open_preview,
                "analyses_preview": analysis_preview, "window": {"since": since, "until": until}}

    @app.get("/api/research/summary")
    def research_summary():
        """Read-only research index. NEVER triggers generation on view open."""
        products = db.query(conn(), "SELECT id,name,platform,price,commission_rate,collected_at AS updated_at FROM products ORDER BY collected_at DESC LIMIT 50")
        analyses = db.query(conn(), "SELECT id,product_id,kind,data_status,created_at FROM ai_analyses ORDER BY id DESC LIMIT 50")
        reviews = db.query(conn(), "SELECT product_id,COUNT(*) AS n FROM reviews GROUP BY product_id ORDER BY n DESC LIMIT 20")
        snapshots = db.query(conn(), "SELECT product_id,COUNT(*) AS n FROM product_history GROUP BY product_id ORDER BY n DESC LIMIT 20")
        return jsonify(ok=True, products=products, analyses=analyses,
                       review_counts={r["product_id"]: r["n"] for r in reviews},
                       snapshot_counts={r["product_id"]: r["n"] for r in snapshots},
                       generated_at=_now())

    @app.get("/api/ai/saved-results")
    def ai_saved_results_list():
        """Full AI results persisted in SQLite. Rendering this never calls AI."""
        rows = db.query(conn(), """SELECT result_id,conversation_id,task_id,request_id,
                                   product_id,research_id,content_id,title,content,source,
                                   data_version,created_at
                                   FROM ai_saved_results ORDER BY created_at DESC LIMIT 100""")
        return jsonify(ok=True, results=rows)

    @app.get("/api/ai/saved-results/<result_id>")
    def ai_saved_result_get(result_id):
        rows = db.query(conn(), "SELECT * FROM ai_saved_results WHERE result_id=?", (result_id,))
        if not rows:
            return jsonify(ok=False, error="not found"), 404
        return jsonify(ok=True, result=rows[0])

    @app.post("/api/ai/saved-results")
    def ai_saved_result_save():
        """Save the exact full report text. Zero generation calls on this path."""
        from app.ai.manager import ai_task_key, PROMPT_VERSION
        d = request.get_json(silent=True) or {}
        content = str(d.get("content") or "")
        if not content.strip() or len(content) > 200_000:
            return jsonify(ok=False, error="Nội dung báo cáo không hợp lệ"), 400
        result_id = str(d.get("result_id") or "").strip() or \
            "result-" + ai_task_key(f"{time.time()}|{content[:200]}")
        exists = db.query(conn(), "SELECT result_id FROM ai_saved_results WHERE result_id=?",
                          (result_id,))
        data_version = str(d.get("data_version") or
                           f"{PROMPT_VERSION}|{ai_settings().get('model', '')}")
        record = dict(
            result_id=result_id,
            conversation_id=str(d.get("conversation_id") or "")[:64],
            task_id=str(d.get("task_id") or "")[:64],
            request_id=str(d.get("request_id") or "")[:64],
            product_id=str(d.get("product_id") or "")[:64],
            research_id=str(d.get("research_id") or "")[:64],
            content_id=str(d.get("content_id") or "")[:64],
            title=str(d.get("title") or "Báo cáo AFFtool AI")[:300],
            content=content,
            source=str(d.get("source") or "ai_chat")[:120],
            data_version=data_version[:120],
            created_at=_now(),
        )
        if exists:
            conn().execute("""UPDATE ai_saved_results SET conversation_id=:conversation_id,
                task_id=:task_id,request_id=:request_id,product_id=:product_id,
                research_id=:research_id,content_id=:content_id,title=:title,content=:content,
                source=:source,data_version=:data_version,created_at=:created_at
                WHERE result_id=:result_id""", record)
        else:
            conn().execute("""INSERT INTO ai_saved_results
                (result_id,conversation_id,task_id,request_id,product_id,research_id,content_id,
                 title,content,source,data_version,created_at)
                VALUES (:result_id,:conversation_id,:task_id,:request_id,:product_id,
                        :research_id,:content_id,:title,:content,:source,:data_version,:created_at)""",
                           record)
        conn().commit()
        return jsonify(ok=True, result=record, updated=bool(exists))

    @app.post("/api/ai/saved-results/<result_id>/to-draft")
    def ai_saved_result_to_draft(result_id):
        """Create a REAL content draft from a saved result. No AI call."""
        d = request.get_json(silent=True) or {}
        rows = db.query(conn(), "SELECT * FROM ai_saved_results WHERE result_id=?", (result_id,))
        if not rows:
            return jsonify(ok=False, error="not found"), 404
        row = rows[0]
        content = str(d.get("content") or row["content"])
        if not content.strip():
            return jsonify(ok=False, error="Nội dung bản nháp trống"), 400
        product_ref = str(d.get("product_id") or row["product_id"] or "")
        product_id = None
        if product_ref.isdigit():
            found = db.query(conn(), "SELECT id FROM products WHERE id=?", (int(product_ref),))
            product_id = int(product_ref) if found else None
        draft_id = db.execute(conn(), """INSERT INTO content_drafts
            (product_id,platform,angle,hook,script,caption,cta,title,keywords,hashtags,status,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,'draft',?)""",
            (product_id, str(d.get("platform") or "ai_result"), "ai_result", "",
             content, content[:1000], "", str(d.get("title") or row["title"])[:300],
             "", "", _now()))
        return jsonify(ok=True, draft_id=draft_id, product_id=product_id)

    @app.route("/api/research/local-report", methods=["GET", "POST"])
    def research_local_report():
        """Local-only aggregation from real captured data. Never calls AI."""
        products = db.query(conn(), """SELECT id,product_id,name,platform,price,commission_rate,rating,
                                       review_count,collected_at,shop_id,source_url,product_url
                                       FROM products ORDER BY collected_at DESC""")
        reviews = db.query(conn(), "SELECT product_id,rating,review_text,source_url,collected_at FROM reviews")
        snapshots = db.query(conn(), "SELECT product_id,price,sales_volume,rating,review_count,source,recorded_at "
                                     "FROM product_history ORDER BY recorded_at DESC")
        analyses = db.query(conn(), "SELECT product_id,kind,data_status,created_at FROM ai_analyses "
                                    "ORDER BY created_at DESC")
        ids = {p["id"] for p in products}
        from app import research_scope as _rs
        deduped, _ = _rs.dedupe_products(products)
        return jsonify(ok=True, data_status="PARTIAL", generated_at=_now(),
                       sources=["browser_capture", "products", "reviews", "product_history",
                                "ai_analyses", "file_import_if_available"],
                       counts={"products": len(products), "unique_products": len(deduped),
                               "reviews": len(reviews), "snapshots": len(snapshots),
                               "analyses": len(analyses),
                               "products_with_reviews": len({r["product_id"] for r in reviews if r["product_id"] in ids})},
                       products=deduped[:50],
                       limitation="Chưa có nguồn dữ liệu thị trường tự động được cấp quyền; "
                                  "báo cáo chỉ dùng dữ liệu local thực đã thu thập/import.")

    @app.post("/api/research/workflow")
    def research_workflow():
        """Goal → local steps → saved report. No AI call, no second engine.

        The seven templates use the existing agent_tasks queue for progress and
        reuse products/reviews/history/analyses/finance services. AI analysis is
        explicitly skipped here; users can escalate once via AFFtool AI.
        """
        from concurrent.futures import ThreadPoolExecutor
        from app.ai.manager import ai_task_key
        from app.ai.task_router import match_workflow, WORKFLOW_STEP_LABELS
        from app.finance import portfolio_finance

        d = request.get_json(silent=True) or {}
        goal = str(d.get("goal") or d.get("message") or "").strip()
        from app import research_scope as rs
        scope = rs.parse_research_scope(d)
        if scope.get("platforms") and not scope.get("platform"):
            scope["platform"] = scope["platforms"][0]
        if d.get("scope") and isinstance(d["scope"], dict):
            goal = goal or str((d["scope"].get("goal") or "")).strip()
        if len(goal) < 3:
            return jsonify(ok=False, error_class="INVALID_REQUEST",
                           error="Mô tả mục tiêu quá ngắn."), 400
        key, tpl = match_workflow(goal)
        broad = len(goal.split()) < 4 and "http" not in goal.lower() and not str(d.get("product_id") or "")
        if broad and not d.get("scope_confirmed"):
            return jsonify(ok=False, error_class="SCOPE_SUGGESTION", template=tpl["name"],
                           scope="Phạm vi đề xuất: sản phẩm đã lưu, review và lịch sử giá trong AFFtool. "
                                 "Không dùng dữ liệu thị trường bên ngoài khi chưa có nguồn hợp lệ.",
                           error="Yêu cầu còn rộng. Xác nhận phạm vi đề xuất để tiếp tục."), 409
        research_id = str(d.get("research_id") or f"research-{time.time_ns()}")
        db_path = app.config["DB_PATH"]
        now = _now()
        task_row_id = db.execute(conn(), """INSERT INTO agent_tasks
            (title,kind,status,priority,progress,payload,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?)""",
            (tpl["name"], "local", "running", 1, 0,
             json.dumps({"goal": goal, "research_id": research_id, "steps": [],
                         "scope": scope}, ensure_ascii=False),
             now, now))

        def mark(step: str, pct: int, state: str = "done", detail: str = ""):
            payload = {"goal": goal, "research_id": research_id, "template": tpl["name"],
                       "step": step, "steps_done": [], "detail": detail, "scope": scope}
            db.execute(conn(), "UPDATE agent_tasks SET status=?,progress=?,payload=?,updated_at=? WHERE id=?",
                       (state, pct, json.dumps(payload, ensure_ascii=False), _now(), task_row_id))
            db.execute(conn(), "INSERT INTO agent_task_log (task_id,ts,level,message) VALUES (?,?,?,?)",
                       (task_row_id, _now(), "info" if state == "done" else "warn",
                        f"{WORKFLOW_STEP_LABELS.get(step, step)}: {detail or state}"))

        def read(sql: str) -> list[dict]:
            c = db.connect(db_path)
            try:
                return [dict(r) for r in db.query(c, sql)]
            finally:
                c.close()

        mark("goal", 6, detail=goal[:160])
        # Scope first: only IDs that pass the strict gate are queried in detail.
        # Never SELECT the whole catalogue and relabel it with the user's sector.
        def read(sql: str, params=()):
            c = db.connect(db_path)
            try:
                return [dict(r) for r in db.query(c, sql, params)]
            finally:
                c.close()

        candidates = read("SELECT id,name,platform,price,commission_rate,rating,review_count,"
                          "sales_volume,return_risk,competition_level,seller_trust,purchase_intent,"
                          "content_opportunity,commission_stability,data_status,confidence,"
                          "product_id,shop_id,source,source_url,product_url,category,shop_name,"
                          "collected_at,last_updated FROM products")
        candidates = [p for p in candidates if rs.product_matches_scope(p, scope)]
        scoped_ids = [p["id"] for p in candidates]
        mark("sources", 16, detail=f"scope products={len(scoped_ids)} · {scope['category'] or 'any'} · {scope['platform'] or 'any'}")
        if not scoped_ids:
            missing = ["products phù hợp với Research Scope"]
            report = "\n".join([
                f"# {tpl['name']}", "", f"- Mục tiêu: {goal}",
                "- Trạng thái: BLOCKED — thiếu dữ liệu đúng phạm vi.",
                "- Research Scope: " + json.dumps(scope, ensure_ascii=False),
                "- Thiếu: " + ", ".join(missing) + ".",
                "- Không phân tích ngành hàng khác và không gọi AI/generation trong workflow này.", ""])
            mark("collect", 32, state="warn", detail="no scoped products; BLOCKED")
            data_version = rs.evidence_version([], [], [], [], extra=goal)
            db.execute(conn(), """INSERT OR REPLACE INTO ai_saved_results
                (result_id,conversation_id,task_id,request_id,product_id,research_id,content_id,
                 title,content,source,data_version,created_at)
                VALUES (:result_id,:conversation_id,:task_id,:request_id,:product_id,:research_id,
                        :content_id,:title,:content,:source,:data_version,:created_at)""",
                {"result_id": research_id, "conversation_id": "", "task_id": str(task_row_id),
                 "request_id": str(d.get("request_id") or ""), "product_id": "",
                 "research_id": research_id, "content_id": "", "title": "BLOCKED · " + goal[:60],
                 "content": report, "source": f"workflow:{key}:blocked",
                 "data_version": data_version, "created_at": now})
            conn().commit()
            mark("report", 84, state="warn", detail="BLOCKED")
            db.execute(conn(), "UPDATE agent_tasks SET status='done',progress=100,updated_at=? WHERE id=?",
                       (_now(), task_row_id))
            return jsonify(ok=False, error_class="NO_SCOPED_DATA", data_status="BLOCKED",
                           research_id=research_id, result_id=research_id, task_id=task_row_id,
                           scope=scope, missing=missing, data_version=data_version,
                           content=report, generated_at=now)
        finance_result = None

        def scoped_portfolio_finance():
            """Finance for the SAME research scope, or explicit missing data.

            Finance Engine exposes portfolio flows in a window but has no
            per-product allocation. When the scope narrows the product set we
            must NOT show portfolio-wide numbers as if they were scoped.
            """
            nonlocal finance_result
            if finance_result is not None:
                return finance_result
            all_ids = sorted({r["id"] for r in read("SELECT id FROM products")})
            if sorted(set(scoped_ids)) != all_ids:
                finance_result = (None, "finance theo scope: chưa hỗ trợ phân bổ doanh thu/chi phí "
                                        "theo từng sản phẩm (không thay bằng số liệu toàn portfolio)")
                return finance_result
            days = scope.get("days")
            if days:
                from datetime import timedelta
                end = datetime.now(timezone.utc)
                start = end - timedelta(days=int(days))
                # Open-ended upper bound: a row recorded in the same second as
                # "now" must not fall outside the half-open window.
                since, until = start.isoformat(timespec="seconds"), None
            else:
                since, until = None, None
            finance_result = (portfolio_finance(conn(), since, until), "")
            return finance_result

        placeholders = ",".join("?" for _ in scoped_ids)
        queries = {
            "reviews": ("SELECT id,product_id,rating,review_text,source_url,collected_at FROM reviews "
                        f"WHERE product_id IN ({placeholders})", tuple(scoped_ids)),
            "history": ("SELECT id,product_id,price,sales_volume,rating,review_count,source,recorded_at "
                        f"FROM product_history WHERE product_id IN ({placeholders}) "
                        "ORDER BY recorded_at DESC", tuple(scoped_ids)),
            "analyses": ("SELECT id,product_id,kind,content,data_status,created_at FROM ai_analyses "
                         f"WHERE product_id IN ({placeholders}) ORDER BY created_at DESC LIMIT 50",
                         tuple(scoped_ids)),
        }
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = {name: pool.submit(read, sql, params) for name, (sql, params) in queries.items()}
            sources = {"products": candidates, **{name: f.result() for name, f in futures.items()}}
        sources["reviews"] = [r for r in sources["reviews"] if scope["days"] is None or
                              (r.get("collected_at") or "")[:10] >= (datetime.now(timezone.utc)
                               .fromtimestamp(time.time() - scope["days"] * 86400).date().isoformat())]
        sources["history"] = [r for r in sources["history"] if scope["days"] is None or
                              (r.get("recorded_at") or "")[:10] >= (datetime.now(timezone.utc)
                               .fromtimestamp(time.time() - scope["days"] * 86400).date().isoformat())]
        mark("collect", 32, detail=", ".join(f"{k}={len(v)}" for k, v in sources.items()))

        products = sources["products"]
        unique, dropped = rs.dedupe_products(products)
        mark("normalize", 42, detail=f"{len(products)} bản ghi → {len(unique)} sản phẩm canonical"
             f"; {len(dropped)} trùng identity")

        scored = [(p, score_product(p)) for p in unique]
        scored.sort(key=lambda x: (x[1]["score"] is None, -(x[1]["score"] or 0)))
        reviews, history, analyses = sources["reviews"], sources["history"], sources["analyses"]
        cs = rs.classify_reviews(reviews)

        from app.scoring import rank_products as _rank_products
        ranked = _rank_products(unique)
        sufficient = ranked["sufficient"]
        insufficient = ranked["insufficient"]
        invalid = [p.get("name") or str(p.get("id")) for p in ranked["invalid"]]
        mark("score", 58, detail=f"đủ bằng chứng={len(sufficient)} · thiếu={len(insufficient)}"
             f" · ngoài phạm vi={len(invalid)}")

        missing = []
        if not reviews:
            missing.append("review của đúng sản phẩm trong scope")
        if not history:
            missing.append("lịch sử giá trong scope")
        if "market" in tpl["steps"] and len(unique) < 3:
            missing.append("mẫu thị trường >=3 sản phẩm trong scope")
        if "customer" in tpl["steps"] and not reviews:
            missing.append("review có rating/xác thực để phân loại cảm xúc")
        if "performance" in tpl["steps"]:
            f, fin_missing = scoped_portfolio_finance()
            if fin_missing:
                missing.append(fin_missing)
            elif not f.get("accrual_revenue"):
                missing.append("doanh thu accrual trong scope")
        partial = "; ".join(missing) if missing else "không có phát hiện thiếu dữ liệu trong scope"

        lines = [f"# {tpl['name']}", "", f"- Mục tiêu: {goal}",
                 f"- Research Scope: " + json.dumps(scope, ensure_ascii=False),
                 f"- Trạng thái: {"BLOCKED" if not unique else "PARTIAL"} · local AFFtool",
                 f"- Template: {key} · tạo lúc {now}", "- Phương pháp: local-first heuristic; KHÔNG có generation call trong workflow này.",
                 "", "## Nguồn & coverage",
                 f"- Sản phẩm: {len(products)} bản ghi / {len(unique)} sản phẩm canonical"
                 f" / {len(dropped)} bản ghi trùng identity bị bỏ",
                 f"- Review: {len(reviews)} · tích cực >=4★: {cs['counts']['positive']} · "
                 f"tiêu cực <=2★: {cs['counts']['negative']} · chưa xác định: {cs['counts']['unknown']}",
                 f"- Snapshot giá: {len(history)} · phân tích đã lưu: {len(analyses)}",
                 f"- Thiếu/partial: {partial}",
                 f"- Thiếu: market API/search volume/competitor live (không suy diện).",
                 f"- Thiếu cố định bổ sung: market API/search volume/competitor live.", ""]
        if "score" in tpl["steps"] or key == "find_products":
            lines += ["## Sản phẩm đề xuất (heuristic — KHÔNG phải dự báo doanh thu)"]
            for label, group in (("Đủ bằng chứng", sufficient), ("Thiếu bằng chứng", insufficient)):
                lines.append(f"### {label} ({len(group)})")
                for p, s in group[:12]:
                    lines.append(f"- {p['name']} · identity {rs.canonical_identity(p)} · điểm heuristic "
                                 f"{s['score'] if s['score'] is not None else '—'} · đầy đủ {s['completeness']} "
                                 f"· tin cậy {s['confidence']} · giá {p.get('price')} · hoa hồng {p.get('commission_rate')}%")
                if not group:
                    lines.append("- Không có sản phẩm trong nhóm này.")
            if invalid:
                lines.append("- Giá trị ngoài phạm vi hợp lệ (loại khỏi đề xuất): " + ", ".join(invalid[:10]))
            lines.append("- Công thức: Nhu cầu 25% · Lợi nhuận 20% · Chất lượng 20% · Nội dung 15% · "
                         "Cạnh tranh 10% · Tin cậy người bán 10%; thiếu dữ liệu thì bỏ qua và chuẩn hóa lại trọng số. "
                         "Điểm heuristic KHÔNG phải dự báo doanh thu.")
            lines.append("- Tiêu chí đủ bằng chứng: completeness >=0.7, confidence >=0.5 và có profit/demand/trust.")
            lines.append("")
        if "market" in tpl["steps"]:
            prices = sorted(float(p["price"]) for p in unique if isinstance(p.get("price"), (int, float)) and 0 <= p["price"] <= 10**12)
            by_cat = {}
            for p in unique:
                by_cat.setdefault(str(p.get("category") or "unknown"), []).append(p)
            lines += ["## Ngành hàng (quan sát từ dữ liệu AFFtool đúng scope, KHÔNG phải xu hướng đại diện)",
                      f"- Mẫu giá: {len(prices)} · thấp {prices[0] if prices else '—'} · cao {prices[-1] if prices else '—'}",
                      "- Phân bố sản phẩm theo ngành hàng trong scope: " + json.dumps(
                          {k: len(v) for k, v in by_cat.items()}, ensure_ascii=False),
                      "- So sánh khoảng giá và điểm mạnh/yếu quan sát được; không suy ra quy mô thị trường, search volume hay conversion.", ""]
        if "customer" in tpl["steps"]:
            lines += ["## Khách hàng (từ review đúng scope)",
                      f"- Chủ đề được nhắc đến: " + (", ".join(f"{k}:{v}" for k, v in cs["themes"].items()) or "không có bằng chứng"),
                      f"- Phản hồi tích cực (>=4★): {cs['counts']['positive']} · tiêu cực (<=2★): {cs['counts']['negative']} · không xác định (3★/thiếu rating): {cs['counts']['unknown']}",
                      "- Từ khóa được nhắc KHÔNG tự động là nỗi đau; chỉ gắn nỗi đau khi rating thấp hoặc ngữ cảnh tiêu cực rõ ràng.",
                      "- Dẫn chứng review: " + (json.dumps([
                          {"id": e["id"], "rating": e["rating"], "text": e["text"],
                           "source_url": e["source_url"], "timestamp": e["collected_at"]}
                          for e in cs["pain_evidence"][:5]], ensure_ascii=False) if cs["pain_evidence"] else "không có bằng chứng tiêu cực"),
                      "- AI semantic synthesis: KHÔNG gọi khi đã có phân loại local đủ dùng; chỉ dùng khi người dùng yêu cầu tổng hợp sâu (1 generation).",
                      "- Không suy diễn nhân khẩu học khi không có nguồn.", ""]
        if "competitor" in tpl["steps"]:
            by_platform = {}
            for p in unique:
                by_platform.setdefault(str(p.get("platform") or "unknown"), []).append(p)
            lines += ["## Đối thủ (snapshot đúng scope)"]
            if not by_platform:
                lines.append("- Không có đối thủ nào trong Research Scope; KHÔNG thay bằng sản phẩm ngoài scope.")
            for plat, rows in by_platform.items():
                ps = [float(r["price"]) for r in rows if isinstance(r.get("price"), (int, float)) and 0 <= r["price"] <= 10**12]
                lines.append(f"- {plat}: {len(rows)} sản phẩm · khoảng giá "
                             f"{min(ps) if ps else '—'}–{max(ps) if ps else '—'}")
            lines += ["- So sánh seller/shop khác nhau dù cùng tên sản phẩm; "
                      "không ước lượng conversion/doanh thu đối thủ.", ""]
        if "content" in tpl["steps"]:
            angles = [p["name"] for p, _ in sufficient if p.get("content_opportunity")]
            pain_topics = ", ".join(cs["themes"].keys()) or "chưa có chủ đề review"
            lines += ["## Nội dung đề xuất", "- Góc tiếp cận từ sản phẩm đủ bằng chứng và chủ đề review trong scope: "
                      + (", ".join(angles) or "chưa có dữ liệu nội dung đủ bằng chứng") + ".",
                      f"- Chủ đề khách hàng: {pain_topics}.",
                      "- Chưa tự đăng; tạo bản nháp và lịch sau khi người dùng xác nhận.", ""]
        if "performance" in tpl["steps"]:
            f, fin_missing = scoped_portfolio_finance()
            if fin_missing:
                lines += ["## Hiệu suất verified", f"- BLOCKED: {fin_missing}",
                          "- Không hiển thị số liệu toàn portfolio thay cho phạm vi nghiên cứu.", ""]
            else:
                keep = {"accrual_revenue": f.get("accrual_revenue"),
                        "cash_received": f.get("cash_received"),
                        "costs_total": (f.get("costs") or {}).get("total"),
                        "profit_before_tax": f.get("profit_before_tax"),
                        "verified_position": (f.get("position") or {}).get("verified"),
                        "pending_position": (f.get("position") or {}).get("pending"),
                        "window": f.get("window")}
                lines += ["## Hiệu suất verified", "- " + json.dumps(keep, ensure_ascii=False),
                          "- Pending/forecast/adjusted chưa xác minh không tính vào verified revenue.", ""]

        lines += ["## AI analysis", "- KHÔNG gọi AI trong workflow local. Mở AFFtool AI → Nghiên cứu sâu để tổng hợp có ngữ cảnh (tối đa 1 generation).", ""]
        report = "\n".join(lines)
        mark("report", 84, detail=f"{len(report)} ký tự")

        data_version = rs.evidence_version(products, reviews, history, analyses, extra=f"{key}|{goal}")
        exists = db.query(conn(), "SELECT 1 FROM ai_saved_results WHERE result_id=?", (research_id,))
        record = {"result_id": research_id, "conversation_id": "", "task_id": str(task_row_id),
                  "request_id": str(d.get("request_id") or ""), "product_id": str(d.get("product_id") or ""),
                  "research_id": research_id, "content_id": "", "title": f"{tpl['name']} · {goal[:60]}",
                  "content": report, "source": f"workflow:{key}",
                  "evidence_json": json.dumps(rs.evidence_snapshot(products, reviews, history, analyses),
                                              ensure_ascii=False),
                  "scope_json": json.dumps(scope, ensure_ascii=False),
                  "data_version": data_version, "created_at": now}
        if exists:
            conn().execute("""UPDATE ai_saved_results SET conversation_id=:conversation_id,
                task_id=:task_id,request_id=:request_id,product_id=:product_id,research_id=:research_id,
                content_id=:content_id,title=:title,content=:content,source=:source,
                data_version=:data_version,created_at=:created_at,
                evidence_json=:evidence_json,scope_json=:scope_json WHERE result_id=:result_id""", record)
        else:
            conn().execute("""INSERT INTO ai_saved_results
                (result_id,conversation_id,task_id,request_id,product_id,research_id,content_id,
                 title,content,source,evidence_json,scope_json,data_version,created_at)
                VALUES (:result_id,:conversation_id,:task_id,:request_id,:product_id,:research_id,
                        :content_id,:title,:content,:source,:evidence_json,:scope_json,
                        :data_version,:created_at)""", record)
        conn().commit()
        # Evidence snapshot is returned to the caller for zero-re-entry AI handoff.
        handoff = rs.evidence_snapshot(products, reviews, history, analyses)
        actions = ["Lưu sản phẩm đề xuất vào danh sách theo dõi (thao tác riêng).",
                   "Mở báo cáo → Lưu vào nội dung để tạo bản nháp thật.",
                   "Lập lịch nội dung trong Content Studio sau khi bản nháp sẵn sàng.",
                   "Liên kết hiệu suất khi có click/order thực tế."]
        mark("actions", 100, detail="; ".join(actions))
        db.execute(conn(), "UPDATE agent_tasks SET status='done',progress=100,updated_at=? WHERE id=?",
                   (_now(), task_row_id))
        return jsonify(ok=True, research_id=research_id, result_id=research_id, task_id=task_row_id,
                       template=tpl["name"], template_key=key, data_status="PARTIAL",
                       data_version=data_version, generated_at=now,
                       steps=[WORKFLOW_STEP_LABELS[s] for s in tpl["steps"]],
                       counts={k: len(v) for k, v in sources.items()},
                       business_actions=actions, content=report, scope=scope,
                       missing=missing, snapshot=handoff, evidence=handoff)

    @app.get("/api/ai/tasks/active")
    def ai_task_active():
        from app.ai import task_lifecycle as life
        run = life.active_run(conn())
        return jsonify(run.public() if run else {"state": "IDLE", "ok": True})

    @app.get("/api/ai/tasks/<task_id>")
    def ai_task_status(task_id):
        """Poll task state only — never triggers generation."""
        from app.ai import task_lifecycle as life
        run = life.get_run(conn(), task_id)
        if not run:
            return jsonify(error="not found"), 404
        out = run.public()
        out["ok"] = run.state == "COMPLETED"
        return jsonify(out)

    @app.post("/api/ai/tasks/<task_id>/cancel")
    def ai_task_cancel(task_id):
        """User asks to cancel. Backend owns state; slot stays held until transport ends."""
        from app.ai import task_lifecycle as life
        run = life.get_run(conn(), task_id)
        if not run:
            return jsonify(error="not found"), 404
        if run.state in life.TERMINAL:
            out = run.public(); out.update(ok=False, error="Tác vụ đã kết thúc.")
            return jsonify(out)
        run = life.request_cancel(conn(), task_id, user=True)
        out = run.public()
        out.update(ok=True, error="Đã yêu cầu hủy. Chưa xác nhận gateway đã dừng; "
                                  "không tự gửi lại.")
        return jsonify(out)

    @app.post("/api/ai/tasks/<task_id>/transport-cancelled")
    def ai_task_transport_cancelled(task_id):
        """Called only after AFFtool actually aborts the transport."""
        from app.ai import task_lifecycle as life
        run = life.get_run(conn(), task_id)
        if not run:
            return jsonify(error="not found"), 404
        if run.state in life.TERMINAL:
            out = run.public(); out.update(ok=False)
            return jsonify(out)
        run = life.mark_transport_cancelled(conn(), task_id)
        out = run.public(); out.update(ok=True)
        return jsonify(out)

    @app.post("/api/ai/tasks/<task_id>/reconcile")
    def ai_task_reconcile(task_id):
        """User-reviewed uncertain outcome: release slot, mark UNKNOWN, no retry."""
        from app.ai import task_lifecycle as life
        d = request.get_json(silent=True) or {}
        if d.get("confirm") is not True:
            return jsonify(error="confirmation required"), 400
        run = life.get_run(conn(), task_id)
        if not run:
            return jsonify(error="not found"), 404
        # Never release a hold for an in-flight task. Only a previously
        # UNKNOWN/RECONCILING outcome may be reviewed by the user.
        # Never release a hold while generation/transport is in flight.
        # RECONCILING is post-transport, so a user review IS allowed there.
        if run.state in (life.HELD - {"RECONCILING"}):
            return jsonify(error="task still running; reconcile refused", state=run.state,
                           error_class="TASK_ACTIVE"), 409
        if run.state not in ("RECONCILING", "UNKNOWN"):
            out = run.public(); out.update(ok=False, error="Tác vụ không ở trạng thái đối soát.",
                                           error_class="INVALID_STATE")
            return jsonify(out), 409
        manager = app.config["AI_MANAGER"]
        released = 0
        store = manager.usage_store
        confirmed_ids = []
        if run.reservation_id and store:
            in_tok = d.get("input_tokens")
            out_tok = d.get("output_tokens")
            cost = d.get("estimated_cost")
            confirmed = store.reconcile_reservation(
                run.reservation_id, task_id=task_id,
                request_id=str(run.request_id or ""),
                input_tokens=int(in_tok or 0) if in_tok is not None else 0,
                output_tokens=int(out_tok or 0) if out_tok is not None else 0,
                cost=float(cost) if cost is not None else None,
                note=str(d.get("gateway_confirmation") or "user reviewed uncertain outcome"))
            if confirmed:
                released = 1
                confirmed_ids.append(run.reservation_id)
            else:
                return jsonify(error="database did not confirm reservation release",
                               error_class="RECONCILE_UNCONFIRMED", state=run.state), 409
        # Other holds for the same task/request are released only if the DB
        # confirms each one; no optimistic success message.
        if store:
            for row in store.reservations_for(task_id=task_id, request_id=run.request_id):
                if store.reconcile_reservation(row["reservation_id"], task_id=task_id,
                                               request_id=str(run.request_id or "")):
                    released += 1
                    confirmed_ids.append(row["reservation_id"])
                else:
                    return jsonify(error="database did not confirm reservation release",
                                   error_class="RECONCILE_UNCONFIRMED", state=run.state), 409
        gateway_confirmed = d.get("gateway_confirmed") is True
        if gateway_confirmed:
            out = life.finish(conn(), task_id, state="COMPLETED",
                              result=d.get("result") or {"text": str(d.get("text") or ""),
                                                         "source": "user_confirmed_gateway"},
                              risk_note="Người dùng xác nhận gateway hoàn tất; usage thực tế đã ghi.")
            ok = True
        else:
            out = life.finish(conn(), task_id, state="UNKNOWN",
                              error_class=d.get("error_class") or "UNKNOWN",
                              error="Người dùng đã đối soát; kết quả gateway không xác minh được.",
                              risk_note="Token có thể đã phát sinh. Không tự retry.")
            ok = False
        out = out.public()
        out.update(ok=ok, reservations_released=released,
                   confirmed_reservation_ids=confirmed_ids,
                   outcome="confirmed_gateway_completion" if gateway_confirmed else "unknown_outcome")
        return jsonify(out)

    @app.post("/api/ai/anomaly/acknowledge")
    def ai_anomaly_acknowledge():
        """Only the exact anomaly IDs the user reviewed are acknowledged."""
        d = request.get_json(silent=True) or {}
        ids = d.get("ids")
        if d.get("confirm") is not True or not isinstance(ids, list):
            return jsonify(error="confirmation and reviewed anomaly ids required"), 400
        store = app.config["AI_MANAGER"].usage_store
        known = set(store.unacknowledged_mismatch_ids())
        reviewed = []
        for item in ids:
            try:
                value = int(item)
            except (TypeError, ValueError):
                return jsonify(ok=False, error="anomaly id không hợp lệ"), 400
            if value in known:
                reviewed.append(value)
        if not reviewed:
            return jsonify(ok=False, acknowledged=[], error="Không có anomaly nào được xác nhận.")
        if not store.acknowledge_mismatch_ids(reviewed):
            return jsonify(ok=False, error="Không ghi nhận được anomaly; giữ circuit mở."), 500
        # Reuse the SAME manager: only the persistent anomaly ack changes.
        # NEVER pass a live connection (UsageStore requires a factory) and
        # never rebuild providers/breakers while acknowledging.
        manager = app.config["AI_MANAGER"]
        snap = store.admission_snapshot()
        return jsonify(ok=True, acknowledged=reviewed,
                       circuit_closed=snap.get("mismatch", 0) == 0,
                       generation_admission=(None if snap.get("mismatch", 0) else "usage_mismatch_circuit_open"))

    @app.get("/api/ai/usage")
    def ai_usage():
        rows = db.query(conn(), "SELECT * FROM ai_usage ORDER BY id DESC LIMIT 200")
        for r in rows:
            if r["estimated_cost"] is not None and r["estimated_cost"] < 0:
                r["estimated_cost"] = None  # UNKNOWN, not a fake zero
        return jsonify(rows)

    @app.get("/api/ai/errors")
    def ai_errors():
        rows = db.query(conn(), """SELECT day, provider, model, error FROM ai_usage
                                   WHERE ok=0 ORDER BY id DESC LIMIT 50""")
        return jsonify(rows)

    def ai_status_dict() -> dict:
        """Single AI state machine (Directive 018 Addendum §VII).

        `live_usable` is TRUE only when a real, non-mock, non-cached request was
        verified against the CURRENT configuration fingerprint. The existence
        of an API key is NEVER evidence of a live connection.
        """
        from app.ai.connection_state import ConnectionState, config_invalidates_prior, connection_label
        manager = app.config["AI_MANAGER"]
        health = manager.health()
        providers = health.get("providers") or []
        real = [p for p in providers if p.get("provider") != "mock"]
        mock_only = not real
        key_configured = ai_secrets.has_api_key(secret_path())
        s = ai_settings()
        active = bool(key_configured and s.get("default_provider") == "genzshop")

        prior = ConnectionState(
            status=get_setting("ai_state", "NOT_CONFIGURED"),
            last_check=get_setting("ai_last_check", ""),
            last_error=get_setting("ai_last_check_error", ""),
            error_class=get_setting("ai_last_check_error_class", ""),
        )
        from app.ai.connection_state import ConnectionEvidence
        prior.evidence = ConnectionEvidence(
            base_url=get_setting("ai_verified_base_url", ""),
            model=get_setting("ai_verified_model_id", ""),
            protocol=get_setting("ai_verified_protocol", ""),
            auth_mode=get_setting("ai_verified_auth_mode", ""),
            key_fingerprint=get_setting("ai_verified_key_fp", ""),
            verified_at=get_setting("ai_verified_at", ""),
            reported_model=get_setting("ai_verified_model", ""),
            request_id=get_setting("ai_verified_request_id", ""),
            latency_ms=int(get_setting("ai_verified_latency_ms", "0") or 0),
            cache_status=get_setting("ai_verified_cache_status", ""),
            thinking_tokens=int(get_setting("ai_verified_thinking_tokens", "0") or 0),
            reasoning_tokens=int(get_setting("ai_verified_reasoning_tokens", "0") or 0),
            cached_tokens=int(get_setting("ai_verified_cached_tokens", "0") or 0),
            reservation_state=get_setting("ai_verified_reservation_state", ""),
            profile=get_setting("ai_verified_profile", ""),
            capability=get_setting("ai_verified_capability", ""),
        )
        current = _current_evidence()

        if not key_configured:
            status = "NOT_CONFIGURED"
        elif mock_only:
            status = "MOCK_ONLY"
        elif config_invalidates_prior(prior, current):
            # Model/gateway/auth/key changed since verification: old proof void.
            status = "CONFIGURED_NOT_VERIFIED"
        else:
            status = prior.status or "CONFIGURED_NOT_VERIFIED"
            if status not in ("VERIFIED", "AUTH_ERROR", "MODEL_NOT_ALLOWED",
                              "INVALID_REQUEST", "RATE_LIMITED", "GATEWAY_ERROR",
                              "TIMEOUT", "BUDGET_EXHAUSTED", "LAST_REQUEST_FAILED",
                              "CONFIGURED_NOT_VERIFIED"):
                status = "CONFIGURED_NOT_VERIFIED"

        state = ConnectionState(status=status, last_check=prior.last_check,
                                 last_error=prior.last_error,
                                 error_class=prior.error_class, evidence=prior.evidence)
        out = state.to_dict(key_configured=key_configured, active=active,
                            mock_only=mock_only, settings=s)
        out["label"] = connection_label(status)
        out["connection_state"] = status
        out["providers"] = [p.get("provider") for p in providers]
        out["budget"] = health.get("budget", {})
        return out

    @app.get("/api/ai/status")
    def ai_status():
        manager = app.config["AI_MANAGER"]
        status = manager.health()
        status["key_configured"] = ai_secrets.has_api_key(secret_path())
        status["key_hint"] = ai_secrets.mask(ai_secrets.load_api_key(secret_path()))
        status["settings"] = {k: v for k, v in ai_settings().items()}
        status["ai_active"] = bool(status["key_configured"]
                                   and status["settings"].get("default_provider") == "genzshop")
        # Diagnostic field only. NEVER use ai_active/key_configured to claim a
        # verified connection: `state`, `label` and `live_usable` come from the
        # authoritative state machine below and are the only UI inputs.
        status["last_check"] = get_setting("ai_last_check", "")
        status["last_check_ok"] = get_setting("ai_last_check_ok", "") == "1"
        machine = ai_status_dict()
        status["state"] = status["connection_state"] = machine["status"]
        status["label"] = machine["label"]
        status["live_usable"] = machine["live_usable"]
        status["mock_only"] = machine["mock_only"]
        status["last_error"] = get_setting("ai_last_check_error", "")
        # machine already carries last_verified_at / verified_model evidence
        # from the authoritative state; expose it to all UI surfaces.
        for key in ("last_verified_at", "verified_model"):
            if key in machine:
                status[key] = machine[key]
        return jsonify(status)

    @app.post("/api/ai/activate")
    def ai_activate():
        """One-click activation: validate -> minimal real request -> store.

        The existing working configuration is never overwritten on failure.
        A one-time import handle may supply the key without echoing it.
        """
        data = request.get_json(silent=True) or {}
        key = str(data.get("api_key") or "").strip()
        import time as _time
        handle = str(data.get("key_handle") or "")
        if handle:
            entry = (app.config.get("AI_IMPORT_HANDLES") or {}).pop(handle, None)
            if not entry or _time.time() - entry[1] > 300:
                return jsonify(ok=False, error="Phiên import hết hạn", error_class="config"), 400
            if not key:
                key = entry[0]
        base_url = str(data.get("base_url") or ai_settings()["base_url"]).strip().rstrip("/")
        model = str(data.get("model") or ai_settings()["model"]).strip()
        protocol = str(data.get("protocol") or ai_settings()["protocol"]).strip()
        auth_mode = str(data.get("auth_mode") or ai_settings()["auth_mode"]).strip()
        if protocol not in ("anthropic", "openai"):
            return jsonify(ok=False, error="Protocol không hợp lệ", error_class="config"), 400
        if auth_mode not in ("auth_token", "api_key"):
            return jsonify(ok=False, error="Auth mode không hợp lệ", error_class="config"), 400
        # Gateway allowlist: never send a credential to an unapproved host.
        from urllib.parse import urlparse
        parsed = urlparse(base_url)
        if parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "localhost"):
            return jsonify(ok=False, error="Base URL phải dùng HTTPS",
                           error_class="config"), 400
        if parsed.hostname not in AI_ALLOWED_HOSTS:
            return jsonify(ok=False, error=f"Gateway chưa được phê duyệt: {parsed.hostname}",
                           error_class="config"), 400
        if not base_url.startswith(("https://", "http://")):
            return jsonify(ok=False, error="Base URL không hợp lệ", error_class="config"), 400
        if not model or len(model) > 100:
            return jsonify(ok=False, error="Model ID không hợp lệ", error_class="config"), 400
        existing_key = ai_secrets.load_api_key(secret_path())
        if not key and not existing_key:
            return jsonify(ok=False, error="Vui lòng nhập API Key", error_class="config"), 400
        if not key:
            key = existing_key
        # Admission is enforced by complete_probe through the SAME policy as
        # every generation path. No separate pre-check, no second reservation.
        from app.ai.manager import GenzShopProvider
        probe = GenzShopProvider(base_url=base_url, model=model, api_key=key,
                                 protocol=protocol, auth_mode=auth_mode,
                                 timeout=float(ai_settings()["timeout"]))
        result = app.config["AI_MANAGER"].complete_probe(
            probe, "Reply exactly: AFFTOOL_OK", max_tokens=16,
            meta=dict(module="activation_probe", task_id="activation",
                      model=model, protocol=protocol))

        if not result.ok or result.mock:
            from app.ai.connection_state import state_from_probe, ConnectionEvidence
            fail_evidence = ConnectionEvidence(base_url=base_url, model=model,
                                               protocol=protocol, auth_mode=auth_mode,
                                               key_fingerprint=_ai_key_fingerprint())
            fail_state = state_from_probe(result, fail_evidence,
                                          key_configured=True, active=True)
            _persist_connection_state(fail_state)
            return jsonify(ok=False, error=result.error or "Kết nối thất bại",
                           error_class=result.error_class, state=fail_state.status,
                           status=result.status), 400

        # Probe usage was already recorded through complete_probe() (one row only).
        from app.ai.connection_state import ConnectionState, state_from_probe
        from app.ai.config_import import fingerprint
        ok_evidence = _current_evidence(base_url=base_url, model=model,
                                        protocol=protocol, auth_mode=auth_mode,
                                        key_fingerprint=fingerprint(key),
                                        reported_model=result.model or model,
                                        request_id=result.request_id or "",
                                        stop_reason=result.stop_reason or "",
                                        input_tokens=result.input_tokens,
                                        output_tokens=result.output_tokens,
                                        latency_ms=result.latency_ms)
        ok_state = state_from_probe(result, ok_evidence, key_configured=True, active=True)
        try:
            backend = ai_secrets.save_api_key(key, secret_path(),
                                              allow_plaintext=bool(app.config.get("TESTING")))
        except OSError as exc:
            return jsonify(ok=False, error=f"Không lưu được key an toàn: {exc}",
                           error_class="storage"), 500
        set_setting("ai_base_url", base_url)
        set_setting("ai_model", model)
        set_setting("ai_protocol", protocol)
        set_setting("ai_auth_mode", auth_mode)
        set_setting("ai_default_provider", "genzshop")
        _persist_connection_state(ok_state)
        rebuild_ai()
        app.logger.info("Gemini AI activated (key storage: %s, model: %s)", backend, model)
        return jsonify(ok=True, provider="genzshop", model=model,
                       verified_model=ok_state.evidence.reported_model,
                       state=ok_state.status, latency_ms=result.latency_ms,
                       message="Gemini AI đã được kích hoạt thành công")

    from app.ai.model_selection import normalize_entries, select_models
    from app.ai.connection_store import ROLE_AGENTS, composite_model_key, parse_model_key

    def registry_entries(*, enabled_only: bool = True) -> list[dict]:
        orch = connections()
        records = orch.store.list(enabled_only=enabled_only)
        providers = {c.connection_id: c for c in records}
        from app.ai.connections import PROVIDER_TYPES
        rows: list[dict] = []
        for rec in records:
            for m in orch.store.list_models(rec.connection_id):
                row = dict(m)
                row["connection_name"] = rec.name
                row["provider_type"] = rec.provider_type
                row["provider_name"] = (PROVIDER_TYPES.get(rec.provider_type) or type(
                    "P", (), {"label": rec.provider_type})()).label
                row["key"] = composite_model_key(rec.connection_id, m["model_id"])
                row["verified"] = bool(rec.verified_at or row.get("verified"))
                rows.append(row)
        return rows

    def binding_body() -> dict:
        s = ai_settings()
        out = {}
        for role in ROLE_AGENTS:
            key = s.get(f"{role}_model_identity") or ""
            cid, mid = parse_model_key(key)
            out[role] = {"connection_id": cid, "model_id": mid, "key": key,
                         "legacy_model_id": s.get(f"{role}_model") or ""}
        return out

    def model_catalog_body() -> dict:
        rows = registry_entries()
        return {"ok": True, "models": normalize_entries(rows), "bindings": binding_body(),
                "hardcoded": False, "source": "dynamic_registry"}

    @app.get("/api/ai/model-catalog")
    def ai_model_catalog():
        """Grouped model catalog from active connections; no hardcoded models."""
        return jsonify(model_catalog_body())

    @app.post("/api/ai/model-bindings")
    def ai_model_bindings_update():
        """Assign exact models to agent roles and Studio.

        Only compound `connection_id|model_id` values present in the live
        registry are accepted. Unknown/undiscovered IDs are rejected, never
        silently invented or routed.
        """
        data = request.get_json(silent=True) or {}
        rows = registry_entries()
        by_key = {r["key"]: r for r in rows}
        updates: dict[str, str] = {}
        for role in ROLE_AGENTS:
            if role not in data:
                continue
            value = str(data.get(role) or "").strip()
            if not value:
                updates[f"{role}_model_identity"] = ""
                updates[f"{role}_model"] = ""
                continue
            cid, mid = parse_model_key(value)
            key = composite_model_key(cid, mid)
            entry = by_key.get(key)
            if not cid or not mid or not entry:
                return jsonify(ok=False, error=f"{role}: model_not_registered",
                               error_class="INVALID_REQUEST"), 400
            updates[f"{role}_model_identity"] = key
            updates[f"{role}_model"] = mid
        if not updates:
            return jsonify(ok=False, error="no_role_binding_supplied",
                           error_class="INVALID_REQUEST"), 400
        for key, value in updates.items():
            set_setting(f"ai_{key}", value)
        invalidate_agent_verification()
        app.config.pop("AI_CONNECTIONS", None)
        selection = select_models(rows, ai_settings())
        return jsonify(ok=True, bindings=binding_body(),
                       selection=selection.public(), models=normalize_entries(rows))

    @app.get("/api/ai/model-selection")
    def ai_model_selection():
        """Role assignment from the live registry. No hardcoded picker entries."""
        s = ai_settings()
        rows = registry_entries()
        selection = select_models(rows, settings=s)
        return jsonify(ok=True, selection=selection.public(), bindings=binding_body(),
                       models=normalize_entries(rows), hardcoded=False)

    @app.get("/api/ai/connections")
    def ai_connections_list():
        """Connection metadata only. Credentials are never returned."""
        orch = connections()
        out = [orch.public(c) for c in orch.active_connections()]
        return jsonify(ok=True, connections=out,
                       default_connection_id=get_setting("ai_default_connection", "conn-legacy"))

    @app.post("/api/ai/connections")
    def ai_connections_create():
        data = request.get_json(silent=True) or {}
        try:
            record = connections().create(
                name=data.get("name", ""), provider_type=data.get("provider_type", ""),
                base_url=data.get("base_url", ""), auth_mode=data.get("auth_mode", ""),
                default_model=data.get("default_model", "") or "",
                connection_id=data.get("connection_id", "") or "")
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc), error_class="config"), 400
        app.config.pop("AI_CONNECTIONS", None)
        return jsonify(ok=True, connection=connections().public(record)), 201

    @app.post("/api/ai/connections/<cid>/key")
    def ai_connections_key(cid):
        data = request.get_json(silent=True) or {}
        key = data.get("api_key", "")
        if not key:
            return jsonify(ok=False, error="api_key required"), 400
        try:
            result = connections().save_key(cid, key)
        except (KeyError, ValueError) as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(ok=True, **result)

    @app.delete("/api/ai/connections/<cid>/key")
    def ai_connections_key_delete(cid):
        from app.ai import connections as cr
        orch = connections()
        record = orch.record(cid)
        if not record:
            return jsonify(ok=False, error="connection_not_found"), 404
        if cid == "conn-legacy":
            ai_secrets.delete_api_key(secret_path())
        else:
            cr.delete_connection_key(db_path, cid)
        return jsonify(ok=True, key_configured=False)

    @app.post("/api/ai/connections/<cid>/models/refresh")
    def ai_connections_refresh(cid):
        result = connections().discover(cid)
        if not result.get("ok"):
            return jsonify(ok=False, error=result.get("error", "discovery_failed"),
                           models=result.get("models", [])), 200
        return jsonify(ok=True, models=result["models"], source="provider_discovery",
                       hardcoded=False)

    @app.get("/api/ai/connections/<cid>/models")
    def ai_connections_models(cid):
        return jsonify(ok=True, models=connections().store.list_models(cid),
                       source="dynamic_registry", hardcoded=False)

    @app.post("/api/ai/connections/<cid>/approve-endpoint")
    def ai_connections_approve(cid):
        data = request.get_json(silent=True) or {}
        if data.get("confirm") is not True:
            return jsonify(ok=False, error="confirm_required"), 400
        from urllib.parse import urlsplit
        record = connections().record(cid)
        if not record:
            return jsonify(ok=False, error="connection_not_found"), 404
        host = (urlsplit(record.base_url).hostname or "").lower().rstrip(".")
        from app.ai.connections import approve_custom_host
        if not approve_custom_host(host):
            return jsonify(ok=False, error="invalid_endpoint_host"), 400
        try:
            connections().approve(cid, confirm=True)
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(ok=True, approved_host=host, note="Credential chỉ gửi tới origin đã phê duyệt")

    @app.post("/api/ai/connections/<cid>/verify")
    def ai_connections_verify(cid):
        data = request.get_json(silent=True) or {}
        state, result = connections().verify(cid, data.get("model", "") or "")
        body = {"ok": result.ok and not getattr(result, "mock", False),
                "state": state.status, "label": connection_label(state.status),
                "model": result.model, "error": result.error,
                "error_class": result.error_class, "latency_ms": result.latency_ms,
                "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                "reasoning_tokens": getattr(result, "reasoning_tokens", 0),
                "cached_tokens": getattr(result, "cached_tokens", 0)}
        return jsonify(body), (200 if body["ok"] else 400)

    @app.get("/api/ai/connections/<cid>")
    def ai_connections_get(cid):
        record = connections().record(cid)
        if not record:
            return jsonify(ok=False, error="connection_not_found"), 404
        return jsonify(ok=True, connection=connections().public(record))

    @app.post("/api/ai/connections/<cid>/default")
    def ai_connections_default(cid):
        if not connections().record(cid):
            return jsonify(ok=False, error="connection_not_found"), 404
        set_setting("ai_default_connection", cid)
        app.config.pop("AI_CONNECTIONS", None)
        return jsonify(ok=True, default_connection_id=cid)

    @app.post("/api/ai/connections/<cid>/disable")
    def ai_connections_disable(cid):
        if not connections().record(cid):
            return jsonify(ok=False, error="connection_not_found"), 404
        connections().store.update(cid, enabled=False)
        app.config.pop("AI_CONNECTIONS", None)
        return jsonify(ok=True)

    @app.delete("/api/ai/connections/<cid>")
    def ai_connections_delete(cid):
        if not connections().delete(cid):
            return jsonify(ok=False, error="connection_not_found_or_protected"), 400
        app.config.pop("AI_CONNECTIONS", None)
        return jsonify(ok=True)

    @app.get("/api/ai/connections/providers/capabilities")
    def ai_provider_capabilities():
        from app.ai.connections import PROVIDER_TYPES
        return jsonify(ok=True, providers=[{
            "provider_type": p.provider_type, "label": p.label,
            "models_path": p.models_path, "chat_path": p.chat_path,
            "auth_modes": list(p.auth_modes), "reasoning_style": p.reasoning_style,
            "discovery": p.discovery,
        } for p in PROVIDER_TYPES.values()])

    @app.get("/api/ai/models")
    def ai_models():
        """Dynamic catalog from stored connections. No hardcoded model list."""
        cid = request.args.get("connection_id") or get_setting("ai_default_connection", "conn-legacy")
        orch = connections()
        record = orch.record(cid)
        if not record:
            return jsonify(ok=False, error="connection_not_found", models=[]), 400
        stored = orch.store.list_models(cid)
        if stored:
            return jsonify(ok=True, models=[m["model_id"] for m in stored],
                           source="dynamic_registry", connection_id=cid,
                           hardcoded=False)
        discovered = orch.discover(cid)
        if discovered.get("ok"):
            return jsonify(ok=True, models=[m["model_id"] for m in discovered["models"]],
                           source="provider_discovery", connection_id=cid,
                           hardcoded=False)
        return jsonify(ok=False, error=discovered.get("error", "discovery_unavailable"),
                       models=[], connection_id=cid, hardcoded=False), 200

    @app.post("/api/ai/models/manual")
    def ai_models_manual():
        """Manual Model ID fallback; requires verification before use."""
        data = request.get_json(silent=True) or {}
        cid = data.get("connection_id") or get_setting("ai_default_connection", "conn-legacy")
        from app.ai.dual_agent import validate_model_id
        try:
            model_id = validate_model_id(data.get("model_id", ""))
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        if not connections().record(cid):
            return jsonify(ok=False, error="connection_not_found"), 400
        connections().store.upsert_models(cid, [{"model_id": model_id,
                                                  "display_name": model_id}],
                                          source="manual")
        return jsonify(ok=True, model_id=model_id, connection_id=cid,
                       state="UNVERIFIED", hardcoded=False)

    @app.post("/api/ai/disconnect")
    def ai_disconnect():
        ai_secrets.delete_api_key(secret_path())
        set_setting("ai_default_provider", "")
        set_setting("ai_last_check_ok", "0")
        rebuild_ai()
        return jsonify(ok=True)

    @app.post("/api/ai/settings")
    def ai_settings_update():
        """Update AI config atomically: validate EVERYTHING first, then persist.

        An invalid request never changes the active credential or settings.
        """
        data = request.get_json(silent=True) or {}
        from urllib.parse import urlparse

        # ---- 1. Validate the whole request BEFORE touching anything ----
        candidate = {}
        for key in AI_SETTING_KEYS:
            if key in data and data[key] is not None and str(data[key]).strip() != "":
                candidate[key] = str(data[key]).strip()
        if "base_url" in candidate:
            parsed = urlparse(candidate["base_url"])
            if parsed.hostname not in AI_ALLOWED_HOSTS or parsed.scheme != "https":
                return jsonify(ok=False, error="Gateway chưa được phê duyệt"), 400
        if "protocol" in candidate and candidate["protocol"] not in ("anthropic", "openai"):
            return jsonify(ok=False, error="Protocol không hợp lệ"), 400
        if "auth_mode" in candidate and candidate["auth_mode"] not in ("auth_token", "api_key"):
            return jsonify(ok=False, error="Auth mode không hợp lệ"), 400
        if "ai_mode" in candidate and candidate["ai_mode"] not in AI_MODES:
            return jsonify(ok=False, error="AI mode không hợp lệ"), 400
        for k in ("daily_cost_budget", "daily_input_tokens", "daily_output_tokens", "daily_request_limit", "max_tokens", "timeout"):
            if k in candidate:
                try:
                    if float(candidate[k]) < 0:
                        raise ValueError
                except ValueError:
                    return jsonify(ok=False, error=f"{k} không hợp lệ"), 400
        new_key = str(data.get("api_key") or "").strip()
        if new_key and len(new_key) > 500:
            return jsonify(ok=False, error="API key không hợp lệ"), 400

        # ---- 2. Persist (only now that validation passed) ----
        connection_changed = False
        if new_key:
            try:
                backend = ai_secrets.save_api_key(new_key, secret_path(),
                                                  allow_plaintext=bool(app.config.get("TESTING")))
            except OSError as exc:
                return jsonify(ok=False, error=f"secure storage unavailable: {exc}"), 500
            app.logger.info("API key stored using %s", backend)
            connection_changed = True
        for key, value in candidate.items():
            if value != get_setting(f"ai_{key}", AI_SETTING_DEFAULTS.get(key, "")):
                connection_changed = True
            set_setting(f"ai_{key}", value)
        if data.get("clear_api_key"):
            ai_secrets.delete_api_key(secret_path())
            connection_changed = True
        if connection_changed:
            # Any connection parameter change invalidates a previous VERIFIED state.
            set_setting("ai_last_check_ok", "0")
        rebuild_ai()
        return jsonify(ok=True, key_configured=ai_secrets.has_api_key(secret_path()),
                       reverified=not connection_changed)

    @app.post("/api/ai/test")
    def ai_test():
        """Explicit live connection test. Never uses mock, cache or fallback.

        The state is derived from the actual result. VERIFIED requires a real
        response with valid content using the currently selected model.
        """
        from app.ai.connection_state import state_from_probe
        manager = app.config["AI_MANAGER"]
        result = manager.complete("Reply exactly: AFFTOOL_CONNECTED", prefer="genzshop",
                                  max_tokens=16, use_cache=False, allow_fallback=False)
        evidence = _current_evidence(reported_model=getattr(result, "model", "") or "",
                                     input_tokens=getattr(result, "input_tokens", 0) or 0,
                                     output_tokens=getattr(result, "output_tokens", 0) or 0,
                                     latency_ms=getattr(result, "latency_ms", 0) or 0)
        state = state_from_probe(result, evidence,
                                 key_configured=ai_secrets.has_api_key(secret_path()),
                                 active=ai_settings().get("default_provider") == "genzshop")
        _persist_connection_state(state)
        return jsonify({"ok": result.ok and not result.mock,
                        "state": state.status, "provider": result.provider, "model": result.model,
                        "error": result.error, "error_class": result.error_class,
                        "status": result.status, "latency_ms": result.latency_ms,
                        "mock": result.mock, "cached": result.cached,
                        "input_tokens": result.input_tokens, "output_tokens": result.output_tokens})

    @app.post("/api/ai/import-settings")
    def ai_import_settings():
        """Preview a user-SELECTED Claude Code settings.json (redacted only).

        Does not modify the source file, scan directories, or persist anything.
        Caller confirms the model explicitly before any activation.
        """
        data = request.get_json(silent=True) or {}
        path = str(data.get("path") or "").strip()
        if not path:
            return jsonify(ok=False, error="Chưa chọn file settings.json"), 400
        # Only accept paths that look like a Claude settings file (no arbitrary read).
        norm = path.replace("\\", "/").lower()
        if not norm.endswith("settings.json") or ".claude" not in norm:
            return jsonify(ok=False, error="Vui lòng chọn file .claude/settings.json"), 400
        from app.ai.config_import import import_claude_settings
        result = import_claude_settings(path)
        plaintext = result.pop("_plaintext_key", "")
        if plaintext:
            result["can_import_key"] = True
            # Keep the key in server memory only, under a one-time handle.
            # Never returned to the browser; expires in 5 minutes.
            import secrets as _secrets, time as _time
            handle = _secrets.token_urlsafe(24)
            app.config.setdefault("AI_IMPORT_HANDLES", {})[handle] = (plaintext, _time.time())
            result["key_handle"] = handle
        return jsonify(result)

    @app.get("/api/ai/diagnostics")
    def ai_diagnostics():
        """Redacted connection diagnostics. Never returns keys or prompts."""
        s = ai_settings()
        status = ai_status_dict()
        from app.ai.manager import _today
        return jsonify({
            "state": status["status"],
            "last_check": status["last_check"],
            "last_verified_at": get_setting("ai_verified_at", ""),
            "verified_model": get_setting("ai_verified_model", ""),
            "request_id": get_setting("ai_verified_request_id", ""),
            "stop_reason": get_setting("ai_verified_stop_reason", ""),
            "error_class": status["error_class"],
            "last_error": status["last_error"][:300],
            "endpoint": s.get("base_url", "").rstrip("/") + "/v1/messages",
            "model": s.get("model", ""),
            "protocol": s.get("protocol", ""),
            "auth_mode": s.get("auth_mode", ""),
            "key_hint": ai_secrets.mask(ai_secrets.load_api_key(secret_path())),
            "input_tokens_verified": int(get_setting("ai_verified_input_tokens", "0") or 0),
            "output_tokens_verified": int(get_setting("ai_verified_output_tokens", "0") or 0),
            "latency_ms": int(get_setting("ai_verified_latency_ms", "0") or 0),
            "estimated_cost": get_setting("ai_verified_cost", "") or None,
            "cached_tokens": int(get_setting("ai_verified_cached_tokens", "0") or 0),
            "reasoning_tokens": int(get_setting("ai_verified_reasoning_tokens", "0") or 0),
            "thinking_tokens": int(get_setting("ai_verified_thinking_tokens", "0") or 0),
            "cache_status": get_setting("ai_verified_cache_status", ""),
            "reservation_state": get_setting("ai_verified_reservation_state", ""),
            "profile": get_setting("ai_verified_profile", ""),
            "capability": get_setting("ai_verified_capability", ""),
            "usage_today": app.config["AI_MANAGER"].health().get("budget", {}),
            "usage_mismatch_count": int((conn().execute(
                "SELECT COUNT(*) FROM ai_usage WHERE day=? AND usage_mismatch=1",
                (_today(),)).fetchone() or [0])[0]),
        })

    # ---------- Dashboard ----------
    @app.get("/api/dashboard")
    def dashboard():
        from app.finance import portfolio_finance
        from app.timeutil import resolve_period
        period = request.args.get("period", "all")
        try:
            since, until = resolve_period(period)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        c = conn()
        by_platform = db.query(c, "SELECT COALESCE(platform,'?') AS platform, COUNT(*) AS n FROM products GROUP BY platform")
        exps = db.query(c, "SELECT COUNT(*) AS n, COALESCE(SUM(clicks),0) AS clicks, COALESCE(SUM(orders),0) AS orders FROM experiments")[0]
        fin = portfolio_finance(c, since, until)
        # Command Center stage counts - real status columns, never invented
        st = db.query(c, "SELECT data_status AS s, COUNT(*) AS n FROM products GROUP BY data_status")
        content_st = db.query(c, "SELECT status, COUNT(*) AS n FROM content_items GROUP BY status")
        # Directive 023 AUD-010: a period label must use snapshots INSIDE the
        # window. Cumulative latest snapshots are labelled separately and never
        # presented as weekly/monthly interval metrics.
        perf_window = db.query(c, """SELECT COUNT(DISTINCT p.content_item_id) AS tracked,
                                            COALESCE(SUM(p.views),0) AS views, COALESCE(SUM(p.clicks),0) AS clicks
                                     FROM content_performance p
                                     JOIN (SELECT content_item_id, MAX(id) AS mid FROM content_performance
                                           WHERE recorded_at >= ? AND recorded_at < ?
                                           GROUP BY content_item_id) latest ON p.id = latest.mid""",
                               (since, until))[0]
        window_views = db.query(c, """SELECT p.content_item_id, p.views FROM content_performance p
                                      JOIN (SELECT content_item_id, MAX(id) AS mid FROM content_performance
                                            WHERE recorded_at >= ? AND recorded_at < ?
                                            GROUP BY content_item_id) latest ON p.id = latest.mid""",
                                (since, until))
        good = [r for r in window_views if (r["views"] or 0) >= GOOD_VIDEO_MIN_VIEWS]
        perf_cumulative = db.query(c, """SELECT COUNT(DISTINCT p.content_item_id) AS tracked,
                                                COALESCE(SUM(p.views),0) AS views, COALESCE(SUM(p.clicks),0) AS clicks
                                         FROM content_performance p
                                         JOIN (SELECT content_item_id, MAX(id) AS mid FROM content_performance
                                               GROUP BY content_item_id) latest ON p.id = latest.mid""")[0]
        interval_available = bool(perf_window["tracked"])
        read = dashboard_read_model(c, since, until)
        return jsonify(period=period, since=since, until=until, products=read["products_total"],
                       watched_products=read["watched_total"],
                       open_tasks=read["open_tasks_total"],
                       saved_analyses=read["analyses_total"],
                       saved_results=read["saved_results_total"],
                       by_platform=by_platform,
                       data_status={r["s"]: r["n"] for r in st},
                       content_status={r["status"]: r["n"] for r in content_st},
                       experiments=exps,
                       ai_calls=db.query(c, "SELECT COUNT(*) AS n FROM ai_usage")[0]["n"],
                       campaigns=db.query(c, "SELECT COUNT(*) AS n FROM campaigns")[0]["n"],
                       campaigns_active=db.query(c, "SELECT COUNT(*) AS n FROM campaigns "
                                                    "WHERE status='active'")[0]["n"],
                       published_videos=db.query(c, "SELECT COUNT(*) AS n FROM content_items "
                                                     "WHERE status='published'")[0]["n"],
                       performance={"tracked_videos": perf_window["tracked"], "views": perf_window["views"],
                                    "clicks": perf_window["clicks"], "good_videos": len(good),
                                    "good_threshold_views": 1000,
                                    "interval_available": interval_available,
                                    "cumulative": {"tracked_videos": perf_cumulative["tracked"],
                                                   "views": perf_cumulative["views"],
                                                   "clicks": perf_cumulative["clicks"]},
                                    "window": {"since": since, "until": until}},
                       kpi_preview={"open_tasks": read["open_tasks_preview"],
                                    "analyses": read["analyses_preview"]},
                       finance={"accumulated_commission": fin["commission"]["net_confirmed"],
                                "confirmed_commission": fin["commission"]["net_confirmed"],
                                "pending_commission": fin["commission"]["forecast_total"],
                                "unreconciled_commission": fin["commission"]["unreconciled_amount"],
                                "unreconciled_rows": fin["commission"]["missing_id_rows"],
                                "period_costs": fin["costs"]["total"],
                                "costs_total": fin["costs"]["total"],
                                "period_accrual_revenue": fin["accrual_revenue"],
                                "accrual_revenue": fin["accrual_revenue"],
                                "period_cash_received": fin["cash_received"],
                                "cash_received": fin["cash_received"],
                                "period_profit_before_tax": fin["profit_before_tax"],
                                "profit_before_tax": fin["profit_before_tax"],
                                "forecast": fin["commission"]["forecast_total"],
                                "hours_logged": fin["hours_logged"],
                                "undated_hours": fin["undated_hours"],
                                "profit_per_hour": fin["profit_per_hour"],
                                "flows": fin["flows"],
                                "warnings": fin["warnings"]})

    # ---------- extension pairing (one-time code, user consent) ----------
    PAIR_KEY = "extension_pairing_token"
    PAIR_CODE_TTL_SECONDS = 300

    def _pairing_token() -> str:
        """Persisted pairing secret: survives restarts, readable only locally.

        Stored in the local SQLite settings table (the DB file is local and
        never exposed). It is never logged or returned by /api/health.
        """
        tok = app.config.get("EXTENSION_TOKEN") or ""
        if not tok:
            tok = get_setting(PAIR_KEY, "")
        if not tok:
            tok = secrets.token_urlsafe(24)
            set_setting(PAIR_KEY, tok)
        app.config["EXTENSION_TOKEN"] = tok
        return tok

    def _hash_pair_code(code: str) -> str:
        import hashlib
        return hashlib.sha256(code.encode()).hexdigest()

    @app.post("/api/extension/pair-code")
    def create_pair_code():
        """Generate a short-lived ONE-TIME pairing code (shown in Settings).

        The plaintext code is returned ONCE to the local browser UI; only its
        SHA-256 hash is stored. The extension (a different origin) can never
        obtain the secret token without the user pasting this code.
        """
        import secrets as _secrets
        from datetime import timedelta
        code = f"{_secrets.randbelow(1_000_000):06d}"
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=PAIR_CODE_TTL_SECONDS)
        c = conn()
        with c:
            c.execute("DELETE FROM extension_pairing_codes WHERE used_at IS NOT NULL OR expires_at < ?",
                      (now.isoformat(timespec="seconds"),))
            c.execute("""INSERT INTO extension_pairing_codes (code_hash, created_at, expires_at, origin)
                         VALUES (?,?,?,?)""",
                      (_hash_pair_code(code), now.isoformat(timespec="seconds"),
                       expires.isoformat(timespec="seconds"), "settings-ui"))
        return jsonify(pairing_code=code, expires_in_seconds=PAIR_CODE_TTL_SECONDS), 201

    @app.post("/api/extension/pair")
    def pair_extension():
        # Exchange a one-time pairing code (issued in Settings) for the token.
        # The extension origin alone is NOT proof of user consent.
        origin = request.headers.get("Origin", "")
        if not origin.startswith("chrome-extension://"):
            return jsonify(error="pairing allowed only from chrome extension"), 403
        data = request.get_json(silent=True) or {}
        code = str(data.get("pairing_code") or data.get("code") or "").strip()
        if not code:
            return jsonify(error="pairing_code required – tạo mã trong AFFtool Settings trước"), 400
        if len(code) > 32:
            return jsonify(error="pairing_code không hợp lệ"), 400
        now_iso = _now()
        c = conn()
        with c:
            row = c.execute("SELECT * FROM extension_pairing_codes WHERE code_hash=? AND used_at IS NULL",
                            (_hash_pair_code(code),)).fetchone()
            if not row:
                return jsonify(error="mã ghép nối không đúng hoặc đã dùng"), 401
            row = dict(row)
            if row["expires_at"] < now_iso:
                return jsonify(error="mã ghép nối đã hết hạn – tạo mã mới trong Settings"), 401
            c.execute("UPDATE extension_pairing_codes SET used_at=?, origin=? WHERE code_hash=?",
                      (now_iso, origin, _hash_pair_code(code)))
        return jsonify(token=_pairing_token(), extension_id=origin.split("://", 1)[-1])

    @app.get("/api/extension/pairing-status")
    def pairing_status():
        return jsonify(configured=bool(app.config.get("EXTENSION_TOKEN") or get_setting(PAIR_KEY, "")))

    @app.post("/api/extension/revoke")
    def revoke_pairing():
        """Rotate the pairing token: old extension installs are disconnected."""
        new = secrets.token_urlsafe(24)
        set_setting(PAIR_KEY, new)
        app.config["EXTENSION_TOKEN"] = new
        return jsonify(ok=True, rotated=True)

    @app.post("/api/extension/capture")
    def extension_capture():
        token = request.headers.get("X-Extension-Token", "")
        expected = _pairing_token()
        if not expected or not secrets.compare_digest(token, expected):
            return jsonify(error="unauthorized"), 401
        origin = request.headers.get("Origin", "")
        if origin and not origin.startswith("chrome-extension://"):
            return jsonify(error="bad origin"), 403
        from app.importer import parse_row
        payload = request.get_json(silent=True) or {}
        payload.setdefault("source", "extension")
        idem = str(request.headers.get("Idempotency-Key") or payload.pop("idempotency_key", "") or "").strip()
        if idem:
            if not 8 <= len(idem) <= 160:
                return jsonify(error="invalid idempotency key"), 400
            prior = db.query(conn(), "SELECT response FROM ai_request_ledger WHERE key=?",
                             ("extension_capture|" + idem,))
            if prior:
                try:
                    cached = json.loads(prior[0]["response"])
                except (ValueError, TypeError):
                    cached = {}
                if cached.get("id") is not None:
                    return jsonify({**cached, "duplicate_suppressed": True}), 200
        row, err = parse_row(payload, default_source="extension")
        if err:
            return jsonify(error=err), 400
        c = conn()
        # Same identity rules as the product service: never INSERT blindly.
        existing = []
        if row.get("product_id"):
            existing = db.query(c, "SELECT id, data_status FROM products WHERE platform IS ? "
                                   "AND product_id IS ? LIMIT 1",
                                (row.get("platform"), row["product_id"]))
        if not existing and row.get("product_url"):
            existing = db.query(c, "SELECT id, data_status FROM products WHERE product_url=? LIMIT 1",
                                (row["product_url"],))
        if existing:
            pid = existing[0]["id"]
            prev = db.query(c, "SELECT * FROM products WHERE id=?", (pid,))[0]
            # A capture that could not read a field must NEVER erase data that is
            # already stored (verified price/commission/id would silently vanish).
            merged = {k: (prev.get(k) if v is None and prev.get(k) is not None else v)
                      for k, v in row.items()}
            # Never downgrade a verified product to an unverified status.
            if prev.get("data_status") == "real" and merged.get("data_status") != "real":
                merged["data_status"] = "real"
            merged["last_updated"] = _now()
            sets = ", ".join(f"{k}=?" for k in merged)
            db.execute(c, f"UPDATE products SET {sets} WHERE id=?", [*merged.values(), pid])
            out = {"id": pid, "created": False, "kept_existing": [
                k for k, v in row.items() if v is None and prev.get(k) is not None]}
            if idem:
                conn().execute("INSERT OR REPLACE INTO ai_request_ledger (key,response,created_at) VALUES (?,?,?)",
                               ("extension_capture|" + idem, json.dumps(out), _now()))
            return jsonify(out), 200
        cols = list(row.keys())
        placeholders = ", ".join("?" for _ in cols)
        pid = db.execute(c, f"INSERT INTO products ({', '.join(cols)}) VALUES ({placeholders})",
                         [row[c] for c in cols])
        out = {"id": pid, "created": True}
        if idem:
            conn().execute("INSERT OR REPLACE INTO ai_request_ledger (key,response,created_at) VALUES (?,?,?)",
                           ("extension_capture|" + idem, json.dumps(out), _now()))
        return jsonify(out), 201

    # ---------- Product Hunter ----------
    @app.get("/api/hunter")
    def hunter():
        """Ranked opportunity list with verification status and risk flags.

        Server-side filters: platform, category, min/max score, min confidence,
        promotable only, missing-data only.
        """
        from app.scoring import classify, compliance_gate, promotable, score_product
        args = request.args
        c = conn()
        sql, params = "SELECT * FROM products WHERE 1=1", []
        if args.get("platform"):
            sql += " AND platform=?"
            params.append(args["platform"])
        if args.get("category"):
            sql += " AND category=?"
            params.append(args["category"])
        q = args.get("q")
        if q:
            sql += " AND LOWER(name) LIKE ?"
            params.append(f"%{q.lower()}%")
        rows = db.query(c, sql, params)
        out = []
        for p in rows:
            sc = _scored(p)  # cached by data version + formula version
            s = {"score": sc["opportunity_score"], "confidence": sc["confidence"],
                 "completeness": sc["completeness"], "reliability": sc["reliability"],
                 "components": sc["components"], "assumptions": sc["score_assumptions"]}
            out.append({**p, "opportunity_score": s["score"], "confidence": s["confidence"],
                        "completeness": s["completeness"], "reliability": s["reliability"],
                        "class": sc["classification"],
                        "compliance": sc["compliance"], "promotable": promotable(p, s),
                        "missing_data": [k for k, v in s["components"].items() if v is None],
                        "score_components": s["components"], "score_assumptions": s["assumptions"]})
        def _num_arg(name):
            v = args.get(name)
            try:
                return float(v) if v not in (None, "") else None
            except ValueError:
                return None
        min_score, max_score = _num_arg("min_score"), _num_arg("max_score")
        min_conf = _num_arg("min_confidence")
        if min_score is not None:
            out = [r for r in out if (r["opportunity_score"] or -1) >= min_score]
        if max_score is not None:
            out = [r for r in out if (r["opportunity_score"] if r["opportunity_score"] is not None else 101) <= max_score]
        if min_conf is not None:
            out = [r for r in out if r["confidence"] >= min_conf]
        if args.get("promotable") == "1":
            out = [r for r in out if r["promotable"]]
        if args.get("missing_data") == "1":
            out = [r for r in out if r["missing_data"]]
        out.sort(key=lambda x: (x["opportunity_score"] is None, -(x["opportunity_score"] or 0)))
        return jsonify(out)

    @app.patch("/api/products/<int:pid>")
    def update_product(pid):
        """Safe partial update. Empty/None values never overwrite existing data."""
        from app.importer import EDITABLE_FIELDS
        data = request.get_json(silent=True) or {}
        fields = {k: v for k, v in data.items() if k in EDITABLE_FIELDS and v not in (None, "")}
        if not fields:
            return jsonify(error="no editable fields"), 400
        fields["last_updated"] = _now()
        sets = ", ".join(f"{k}=?" for k in fields)
        db.execute(conn(), f"UPDATE products SET {sets} WHERE id=?", [*fields.values(), pid])
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (pid,))
        return jsonify(_enrich(rows[0])) if rows else (jsonify(error="not found"), 404)

    @app.post("/api/products/upsert")
    def upsert_product():
        """Upsert by (platform, product_id): update if exists, else insert."""
        from app.importer import parse_row
        payload = request.get_json(silent=True) or {}
        row, err = parse_row(payload)
        if err:
            return jsonify(error=err), 400
        c = conn()
        existing = db.query(c, "SELECT id FROM products WHERE platform IS ? AND product_id IS ? LIMIT 1",
                            (row.get("platform"), row.get("product_id"))) if row.get("product_id") else []
        if existing:
            pid = existing[0]["id"]
            prev = db.query(c, "SELECT * FROM products WHERE id=?", (pid,))[0]
            merged = {k: (prev.get(k) if v is None and prev.get(k) is not None else v)
                      for k, v in row.items()}
            if prev.get("data_status") == "real" and merged.get("data_status") != "real":
                merged["data_status"] = "real"
            merged["last_updated"] = _now()
            sets = ", ".join(f"{k}=?" for k in merged)
            db.execute(c, f"UPDATE products SET {sets} WHERE id=?", [*merged.values(), pid])
            return jsonify(id=pid, created=False, kept_existing=[
                k for k, v in row.items() if v is None and prev.get(k) is not None]), 200
        cols = list(row.keys())
        pid = db.execute(c, f"INSERT INTO products ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                         [row[k] for k in cols])
        return jsonify(id=pid, created=True), 201

    @app.get("/api/products/<int:pid>/trend")
    def product_trend(pid):
        """Per-window change (24h/7d/30d) computed ONLY from snapshots inside
        each window. UNKNOWN when a window has fewer than 2 snapshots."""
        from datetime import datetime, timedelta, timezone
        c = conn()
        rows = db.query(c, "SELECT * FROM product_history WHERE product_id=? ORDER BY recorded_at", (pid,))
        ledger = db.query(c, "SELECT recorded_at, amount FROM commission_ledger WHERE experiment_id IN "
                             "(SELECT id FROM experiments WHERE product_id=?)", (pid,))
        now = datetime.now(timezone.utc)

        def parse(ts):
            try:
                d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
                return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
            except (ValueError, TypeError):
                return None

        def window_delta(items, window, field):
            inside = [r for r in items if parse(r["recorded_at"]) and parse(r["recorded_at"]) >= now - window]
            vals = [r.get(field) for r in inside if r.get(field) is not None]
            if len(inside) < 2 or len(vals) < 2:
                return {"status": "UNKNOWN", "snapshots": len(inside)}
            return {"status": "ok", "snapshots": len(inside),
                    "first": vals[0], "last": vals[-1], "change": round(vals[-1] - vals[0], 2)}

        windows = {}
        for label, delta in (("24h", timedelta(hours=24)), ("7d", timedelta(days=7)),
                             ("30d", timedelta(days=30))):
            windows[label] = {
                "price": window_delta(rows, delta, "price"),
                "sales": window_delta(rows, delta, "sales_volume"),
                "commission": window_delta(ledger, delta, "amount"),
            }
        return jsonify(pid=pid, snapshots=len(rows), windows=windows)

    @app.get("/api/products/<int:pid>/history")
    def product_history(pid):
        return jsonify(db.query(conn(), "SELECT * FROM product_history WHERE product_id=? ORDER BY recorded_at",
                                (pid,)))

    @app.post("/api/products/<int:pid>/snapshot")
    def product_snapshot(pid):
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (pid,))
        if not rows:
            return jsonify(error="not found"), 404
        p = rows[0]
        db.execute(conn(), """INSERT INTO product_history (product_id, price, sales_volume, rating,
            review_count, source, recorded_at) VALUES (?,?,?,?,?,?,?)""",
            (pid, p["price"], p["sales_volume"], p["rating"], p["review_count"],
             p["source"] or "manual", _now()))
        return jsonify(ok=True)

    @app.get("/api/products/<int:pid>/compare")
    def product_compare(pid):
        from app.scoring import score_product
        c = conn()
        rows = db.query(c, "SELECT * FROM products WHERE id=?", (pid,))
        if not rows:
            return jsonify(error="not found"), 404
        target = rows[0]
        others = db.query(c, "SELECT * FROM products WHERE id!=? AND COALESCE(category,'')=COALESCE(?,'') LIMIT 4",
                          (pid, target["category"]))
        def brief(p):
            s = score_product(p)
            return {"id": p["id"], "name": p["name"], "price": p["price"],
                    "commission_rate": p["commission_rate"], "rating": p["rating"],
                    "sales_volume": p["sales_volume"], "score": s["score"], "confidence": s["confidence"]}
        return jsonify(target=brief(target), similar=[brief(o) for o in others])

    # ---------- AI intelligence (Gemini) ----------
    def _run_analysis(pid: int, kind: str, prompt_fn):
        from app import intelligence
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (pid,))
        if not rows:
            return jsonify(error="not found"), 404
        manager = app.config["AI_MANAGER"]
        result = intelligence.analyze(manager, conn(), rows[0], kind, prompt_fn(rows[0]))
        result["product_id"] = pid
        result["kind"] = kind
        return jsonify(result), (200 if result.get("ok") else 400)

    @app.post("/api/products/<int:pid>/consumer")
    def consumer_analysis(pid):
        from app.intelligence import consumer_prompt
        return _run_analysis(pid, "consumer", consumer_prompt)

    @app.post("/api/products/<int:pid>/content")
    def content_analysis(pid):
        from app.intelligence import content_prompt
        return _run_analysis(pid, "content", content_prompt)

    @app.get("/api/products/<int:pid>/analyses")
    def product_analyses(pid):
        rows = db.query(conn(), """SELECT id, kind, model, content, data_status, created_at
            FROM ai_analyses WHERE product_id=? ORDER BY id DESC""", (pid,))
        for r in rows:
            try:
                r["content"] = json.loads(r["content"])
            except ValueError:
                pass
        return jsonify(rows)

    @app.post("/api/products/<int:pid>/content-drafts")
    def save_content_draft(pid):
        """Persist selected content pieces from a Content Intelligence result."""
        data = request.get_json(silent=True) or {}
        draft_id = db.execute(conn(), """INSERT INTO content_drafts (product_id, platform, angle, hook,
            script, caption, cta, title, keywords, hashtags, status, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (pid, data.get("platform"), data.get("angle"), data.get("hook"), data.get("script"),
             data.get("caption"), data.get("cta"), data.get("title"),
             json.dumps(data.get("keywords") or [], ensure_ascii=False),
             json.dumps(data.get("hashtags") or [], ensure_ascii=False),
             data.get("status", "draft"), _now()))
        return jsonify(id=draft_id), 201

    @app.get("/api/content-drafts")
    def list_content_drafts():
        return jsonify(db.query(conn(), "SELECT * FROM content_drafts ORDER BY id DESC"))

    # ---------- Reviews (Consumer Research source data) ----------
    @app.post("/api/products/<int:pid>/reviews")
    def add_review(pid):
        from app.privacy import redact
        data = request.get_json(silent=True) or {}
        text = str(data.get("review_text") or "").strip()
        if not text:
            return jsonify(error="review_text required"), 400
        if data.get("data_status") == "mock":
            return jsonify(error="mock reviews not accepted as real data"), 400
        clean, replaced = redact(text)
        rid = db.execute(conn(), """INSERT INTO reviews (product_id, rating, review_text, source_url,
            collected_at, data_status, permission_status) VALUES (?,?,?,?,?,?,?)""",
            (pid, data.get("rating"), clean[:5000], data.get("source_url"), _now(),
             data.get("data_status", "manual"), data.get("permission_status", "unknown")))
        return jsonify(id=rid, redactions=replaced,
                       note="Đã che thông tin nhận dạng phổ biến (regex) – không bảo đảm ẩn danh hoàn toàn."
                       if replaced else None), 201

    @app.get("/api/products/<int:pid>/reviews")
    def list_reviews(pid):
        return jsonify(db.query(conn(), "SELECT * FROM reviews WHERE product_id=? ORDER BY id DESC", (pid,)))

    @app.post("/api/products/<int:pid>/reviews/import")
    def import_reviews(pid):
        """Import reviews from CSV: rating,review_text,source_url,data_status,permission_status.

        Rejects mock rows and dedupes (same product + text + source).
        """
        import csv as _csv
        import io
        from app.privacy import redact
        text = request.get_data(as_text=True)
        reader = _csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or "review_text" not in reader.fieldnames:
            return jsonify(error="CSV cần cột review_text"), 400
        c = conn()
        inserted, skipped, rejected, redactions = 0, 0, 0, 0
        for row in reader:
            body = (row.get("review_text") or "").strip()
            if not body:
                continue
            if (row.get("data_status") or "manual").lower() == "mock":
                rejected += 1
                continue
            body, n = redact(body)
            redactions += n
            dup = db.query(c, "SELECT id FROM reviews WHERE product_id=? AND review_text=? AND "
                              "COALESCE(source_url,'')=COALESCE(?,'') LIMIT 1",
                           (pid, body[:5000], row.get("source_url")))
            if dup:
                skipped += 1
                continue
            rating = row.get("rating")
            try:
                rating = float(rating) if rating not in (None, "") else None
            except ValueError:
                rating = None
            db.execute(c, """INSERT INTO reviews (product_id, rating, review_text, source_url,
                collected_at, data_status, permission_status) VALUES (?,?,?,?,?,?,?)""",
                (pid, rating, body[:5000], row.get("source_url"), _now(),
                 (row.get("data_status") or "manual"), row.get("permission_status") or "unknown"))
            inserted += 1
        return jsonify(inserted=inserted, skipped_duplicate=skipped, rejected_mock=rejected,
                       redactions=redactions)

    @app.post("/api/products/<int:pid>/reviews/analyze")
    def analyze_reviews(pid):
        """Gemini synthesis of EXISTING reviews, labelled by evidence level."""
        from app import intelligence
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (pid,))
        if not rows:
            return jsonify(error="not found"), 404
        # Only reviews whose usage permission is verified may be sent to the AI,
        # and only non-mock data. Personal identifiers are redacted again here.
        from app.privacy import redact
        usable = db.query(conn(), "SELECT id, rating, review_text FROM reviews WHERE product_id=? "
                                  "AND data_status IN ('real','manual') "
                                  "AND permission_status IN ('granted','allowed','approved','public') "
                                  "ORDER BY id LIMIT 80", (pid,))
        if not usable:
            return jsonify(ok=False, error="Không có review nào đủ điều kiện (quyền sử dụng chưa xác minh)",
                           evidence_level="no_data"), 400
        reviews = []
        for r in usable:
            clean, _ = redact(r["review_text"])
            reviews.append({"id": r["id"], "rating": r["rating"], "review_text": clean})
        prompt = (
            "Bạn là chuyên gia nghiên cứu khách hàng. Dưới đây là REVIEW THẬT do người dùng cung cấp:\n"
            f"{json.dumps(reviews, ensure_ascii=False)}\n\n"
            "Trả lời CHỈ bằng JSON hợp lệ:\n"
            "{\n"
            '  "themes": [{"theme": "...", "evidence": "trích review", "level": "observed_fact|data_inference"}],\n'
            '  "pain_points": [...], "needs": [...], "reasons_to_buy": [...], "reasons_not_to_buy": [...],\n'
            '  "satisfaction_reasons": [...], "return_reasons": [...], "faq": [...],\n'
            '  "customer_vocabulary": [...], "conversion_barriers": [...], "ad_evidence": [...],\n'
            '  "ai_hypotheses": [...], "unknowns": ["điều chưa có dữ liệu để kết luận"]\n'
            "}\n"
            "Quy tắc: mỗi kết luận phải gắn mức bằng chứng (observed_fact = có trong review; "
            "data_inference = suy ra từ nhiều review; ai_hypothesis = phỏng đoán; unknown = thiếu dữ liệu). "
            "KHÔNG bịa review, KHÔNG tạo lời chứng thực giả. Tiếng Việt."
        )
        result = intelligence.analyze(app.config["AI_MANAGER"], conn(), rows[0], "consumer_reviews",
                                     prompt, max_tokens=1600)
        result["reviews_analyzed"] = len(reviews)
        result["review_ids_used"] = [r["id"] for r in reviews]
        return jsonify(result), (200 if result.get("ok") else 400)

    # ---------- Official affiliate link engine (no AI request) ----------
    @app.get("/api/affiliate/capabilities")
    def affiliate_capabilities():
        return jsonify({"capabilities": affiliate_api.capability_status()})

    @app.post("/api/affiliate-links/generate")
    def generate_affiliate_link():
        token = request.headers.get("X-Extension-Token", "")
        expected = _pairing_token()
        if not expected or not secrets.compare_digest(token, expected):
            return jsonify(error="unauthorized"), 401
        data = request.get_json(silent=True) or {}
        product = data.get("product") or {}
        platform = str(product.get("platform") or "shopee").lower()
        if platform != "shopee":
            return jsonify(error="unsupported_platform", tool=affiliate_api.official_tool(platform),
                           detail="Chỉ Shopee Việt Nam có integration contract được xác minh."), 400
        origin = str(product.get("product_url") or product.get("canonical_url") or "").strip()
        idem = str(request.headers.get("Idempotency-Key") or data.get("idempotency_key") or "").strip()
        if idem:
            prior = db.query(conn(), "SELECT response FROM ai_request_ledger WHERE key=?",
                             ("extension_link|" + idem,))
            if prior:
                cached = json.loads(prior[0]["response"])
                if cached and cached.get("ok"):
                    return jsonify({**cached, "duplicate_suppressed": True}), 200
        sub_ids = [str(data.get("sub_id") or "").strip(), str(data.get("channel") or "").strip()]
        result = affiliate_api.generate_shopee_short_link(origin, sub_ids)
        if not result.get("ok"):
            status = 503 if result.get("error") in ("not_configured", "shopee_graphql_error") else 400
            return jsonify(result), status
        lid = db.execute(conn(), """INSERT INTO affiliate_links
            (product_id, platform, url, label, created_at)
            VALUES (?,?,?,?,?)""",
            (product.get("id"), "shopee", result["shortLink"],
             str(data.get("channel") or "official:api"), _now()))
        db.execute(conn(), "UPDATE affiliate_links SET source_url=?, canonical_identity=?, account_scope=?, source=? WHERE id=?",
                   (origin, str(product.get("canonical_identity") or ""), "current", "official_api", lid))
        response = {**result, "id": lid, "product_id": product.get("id")}
        if idem:
            db.execute(conn(), """INSERT OR IGNORE INTO ai_request_ledger (key,response,created_at)
                VALUES (?,?,?)""", ("extension_link|" + idem, json.dumps(response), _now()))
        return jsonify(response), 201
    # ---------- Affiliate links & campaigns (user-supplied only) ----------
    @app.post("/api/affiliate-links")
    def add_affiliate_link():
        data = request.get_json(silent=True) or {}
        url = str(data.get("url") or "").strip()
        if not url.startswith(("https://", "http://")):
            return jsonify(error="invalid url"), 400
        lid = db.execute(conn(), """INSERT INTO affiliate_links (product_id, platform, url, label, created_at)
            VALUES (?,?,?,?,?)""", (data.get("product_id"), data.get("platform"), url,
                                    data.get("label"), _now()))
        return jsonify(id=lid), 201

    @app.get("/api/affiliate-links")
    def list_affiliate_links():
        return jsonify(db.query(conn(), "SELECT * FROM affiliate_links ORDER BY id DESC"))

    @app.patch("/api/affiliate-links/<int:lid>")
    def update_affiliate_link(lid):
        data = request.get_json(silent=True) or {}
        fields = {}
        if data.get("url") not in (None, ""):
            url = str(data["url"]).strip()
            if not url.startswith(("https://", "http://")):
                return jsonify(error="invalid url"), 400
            fields["url"] = url
        for k in ("label", "platform"):
            if data.get(k) not in (None, ""):
                fields[k] = data[k]
        if "product_id" in data:
            fields["product_id"] = data["product_id"]
        if not fields:
            return jsonify(error="no fields"), 400
        sets = ", ".join(f"{k}=?" for k in fields)
        db.execute(conn(), f"UPDATE affiliate_links SET {sets} WHERE id=?", [*fields.values(), lid])
        rows = db.query(conn(), "SELECT * FROM affiliate_links WHERE id=?", (lid,))
        return jsonify(rows[0]) if rows else (jsonify(error="not found"), 404)

    @app.delete("/api/affiliate-links/<int:lid>")
    def delete_affiliate_link(lid):
        db.execute(conn(), "DELETE FROM affiliate_links WHERE id=?", (lid,))
        return jsonify(ok=True)

    @app.post("/api/campaigns")
    def create_campaign():
        from app.scoring import promotable
        data = request.get_json(silent=True) or {}
        if not data.get("name"):
            return jsonify(error="name required"), 400
        if data.get("product_id"):
            rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (data["product_id"],))
            if not rows:
                return jsonify(error="product not found"), 404
            if not promotable(rows[0]):
                return jsonify(error="Sản phẩm chưa vượt Compliance (quyền quảng bá chưa xác minh) – "
                                      "không thể tạo chiến dịch quảng bá",
                               product_id=data["product_id"]), 409
        cid = db.execute(conn(), """INSERT INTO campaigns (name, product_id, affiliate_link_id, status,
            created_at, notes) VALUES (?,?,?,?,?,?)""",
            (data["name"], data.get("product_id"), data.get("affiliate_link_id"),
             data.get("status", "active"), _now(), data.get("notes")))
        return jsonify(id=cid), 201

    @app.get("/api/campaigns")
    def list_campaigns():
        return jsonify(db.query(conn(), "SELECT * FROM campaigns ORDER BY id DESC"))

    @app.patch("/api/campaigns/<int:cid>")
    def update_campaign(cid):
        data = request.get_json(silent=True) or {}
        fields = {}
        if data.get("status") is not None:
            if data["status"] not in ("active", "paused", "done"):
                return jsonify(error="invalid status"), 400
            fields["status"] = data["status"]
        for k in ("name", "notes"):
            if data.get(k) not in (None, ""):
                fields[k] = data[k]
        if not fields:
            return jsonify(error="no fields"), 400
        sets = ", ".join(f"{k}=?" for k in fields)
        db.execute(conn(), f"UPDATE campaigns SET {sets} WHERE id=?", [*fields.values(), cid])
        rows = db.query(conn(), "SELECT * FROM campaigns WHERE id=?", (cid,))
        return jsonify(rows[0]) if rows else (jsonify(error="not found"), 404)

    @app.delete("/api/campaigns/<int:cid>")
    def delete_campaign(cid):
        db.execute(conn(), "DELETE FROM campaigns WHERE id=?", (cid,))
        return jsonify(ok=True)

    # ---------- Content calendar ----------
    CONTENT_STATUSES = ("idea", "researching", "draft", "approved", "generating",
                        "ready", "published", "measuring", "archived")

    @app.post("/api/content-items")
    def create_content_item():
        data = request.get_json(silent=True) or {}
        status = data.get("status", "idea")
        if status not in CONTENT_STATUSES:
            return jsonify(error="invalid status"), 400
        if status == "published":
            external = data.get("video_id")
            if not external or not str(external).strip():
                return jsonify(error="Cần Video ID/URL bài đã đăng hoặc bằng chứng xác minh trước khi đánh dấu Đã đăng.",
                               error_class="PUBLICATION_EVIDENCE_REQUIRED"), 400
            data["publication_evidence"] = data.get("publication_evidence") or "manual_report"
        cid = db.execute(conn(), """INSERT INTO content_items (campaign_id, product_id, draft_id, platform,
            title, hook, script, cta, video_id, publication_evidence, status, publish_date, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (data.get("campaign_id"), data.get("product_id"), data.get("draft_id"),
             data.get("platform"), data.get("title"), data.get("hook"), data.get("script"),
             data.get("cta"), data.get("video_id"), data.get("publication_evidence"),
             status, data.get("publish_date"), _now(), _now()))
        return jsonify(id=cid), 201

    @app.patch("/api/content-items/<int:cid>")
    def update_content_item(cid):
        data = request.get_json(silent=True) or {}
        if not db.query(conn(), "SELECT id FROM content_items WHERE id=?", (cid,)):
            return jsonify(error="not found"), 404
        fields = {}
        if data.get("status") is not None:
            if data["status"] not in CONTENT_STATUSES:
                return jsonify(error="invalid status"), 400
            fields["status"] = data["status"]
        for k in ("title", "hook", "script", "cta", "video_id", "publish_date", "platform"):
            if k in data and (data[k] is None or data[k] == ""):
                fields[k] = None                       # allow intentional clearing
            elif data.get(k) not in (None, ""):
                fields[k] = data[k]
        if fields.get("status") == "published":
            row = db.query(conn(), "SELECT video_id, publication_evidence FROM content_items WHERE id=?", (cid,))[0]
            evidence = data.get("publication_evidence") or row.get("publication_evidence")
            external = fields.get("video_id", row.get("video_id"))
            if not external or not str(external).strip():
                return jsonify(error="Cần Video ID/URL bài đã đăng hoặc bằng chứng xác minh trước khi đánh dấu Đã đăng.",
                               error_class="PUBLICATION_EVIDENCE_REQUIRED"), 400
            fields["publication_evidence"] = evidence or "manual_report"
        if not fields:
            return jsonify(error="no fields"), 400
        fields["updated_at"] = _now()
        sets = ", ".join(f"{k}=?" for k in fields)
        db.execute(conn(), f"UPDATE content_items SET {sets} WHERE id=?", [*fields.values(), cid])
        rows = db.query(conn(), "SELECT * FROM content_items WHERE id=?", (cid,))
        return jsonify(rows[0]) if rows else (jsonify(error="not found"), 404)

    @app.get("/api/content-items/<int:cid>")
    def get_content_item(cid):
        rows = db.query(conn(), "SELECT * FROM content_items WHERE id=?", (cid,))
        return jsonify(rows[0]) if rows else (jsonify(error="not found"), 404)

    @app.get("/api/content-items")
    def list_content_items():
        """Light list projection (no script/hook bodies); opt-in page params.

        Detail stays available via GET /api/content-items/<id> and the
        calendar/performance routes. Existing callers get the same full list.
        """
        args = request.args
        sql, params = """SELECT id, campaign_id, product_id, draft_id, platform, title,
                                status, publish_date, created_at, updated_at
                         FROM content_items WHERE 1=1""", []
        if args.get("status"):
            sql += " AND status=?"
            params.append(args["status"])
        if args.get("platform"):
            sql += " AND platform=?"
            params.append(args["platform"])
        if args.get("product_id"):
            sql += " AND product_id=?"
            params.append(args["product_id"])
        sql += " ORDER BY id DESC"
        limit = _int_arg("limit", None, 1, 500)
        if limit is not None:
            page = _int_arg("page", 1, 1) or 1
            sql += " LIMIT ? OFFSET ?"
            params += [limit, (page - 1) * limit]
        return jsonify(db.query(conn(), sql, params))

    @app.delete("/api/content-items/<int:cid>")
    def delete_content_item(cid):
        if not db.query(conn(), "SELECT id FROM content_items WHERE id=?", (cid,)):
            return jsonify(error="not found"), 404
        db.execute(conn(), "DELETE FROM content_items WHERE id=?", (cid,))
        return jsonify(ok=True)

    @app.get("/api/calendar")
    def calendar():
        """Content items grouped by publish date for day/week/month views.

        view=day|week|month (or a custom 'YYYY-MM-DD..YYYY-MM-DD' range).
        Uses Asia/Ho_Chi_Minh boundaries; unscheduled items are returned apart.
        """
        from datetime import date, datetime, timedelta, timezone
        tz = timezone(timedelta(hours=7))
        view = request.args.get("view", "week")
        anchor = request.args.get("date") or datetime.now(tz).strftime("%Y-%m-%d")
        try:
            d = datetime.strptime(anchor, "%Y-%m-%d").date()
        except ValueError:
            return jsonify(error="date must be YYYY-MM-DD"), 400
        if view == "day":
            start, end = d, d
        elif view == "month":
            start = d.replace(day=1)
            nxt = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
            end = nxt - timedelta(days=1)
        else:  # week (Mon-Sun)
            start = d - timedelta(days=d.weekday())
            end = start + timedelta(days=6)
        args = request.args
        sql = """SELECT ci.*, p.name AS product_name, ca.name AS campaign_name
                 FROM content_items ci LEFT JOIN products p ON p.id=ci.product_id
                 LEFT JOIN campaigns ca ON ca.id=ci.campaign_id
                 WHERE ci.publish_date >= ? AND ci.publish_date < ?"""
        params = [start.isoformat(), (end + timedelta(days=1)).isoformat()]
        for name, col in (("platform", "ci.platform"), ("product_id", "ci.product_id"),
                          ("campaign_id", "ci.campaign_id"), ("status", "ci.status")):
            if args.get(name):
                sql += f" AND {col}=?"
                params.append(args[name])
        rows = db.query(conn(), sql + " ORDER BY ci.publish_date, ci.id", params)
        days = {}
        cur = start
        while cur <= end:
            days[cur.isoformat()] = []
            cur += timedelta(days=1)
        for r in rows:
            key = str(r["publish_date"] or "")[:10]
            days.setdefault(key, []).append(r)
        unscheduled = db.query(conn(), """SELECT ci.*, p.name AS product_name FROM content_items ci
                                          LEFT JOIN products p ON p.id=ci.product_id
                                          WHERE ci.publish_date IS NULL OR ci.publish_date=''
                                          ORDER BY ci.id DESC""")
        return jsonify(view=view, start=start.isoformat(), end=end.isoformat(), days=days,
                       total=len(rows), unscheduled=unscheduled)

    # ---------- Performance & profit ----------
    def _record_video_costs_once(c, item: dict, sent: dict) -> list[str]:
        """Turn a snapshot's cost fields into ONE cost event each (idempotent).

        Runs inside the caller's transaction. The FIRST entry creates the
        event; a later CORRECTION updates that same event's amount while
        keeping its original incurrence timestamp - so updating views on an
        old video never moves its production cost into another month.
        """
        import json as _json
        created = []
        for bucket, field in (("gemini", "cost_gemini"), ("content_production", "cost_production")):
            amount = sent.get(field)
            if amount is None or float(amount) <= 0:
                continue
            external = f"video-cost:{bucket}:{item['id']}"
            exists = c.execute("SELECT * FROM cost_entries WHERE external_id=?", (external,)).fetchone()
            if exists:
                if abs(float(exists["amount"] or 0) - float(amount)) > 1e-9:
                    before = dict(exists)
                    c.execute("UPDATE cost_entries SET amount=? WHERE id=?", (float(amount), exists["id"]))
                    after = dict(c.execute("SELECT * FROM cost_entries WHERE id=?", (exists["id"],)).fetchone())
                    c.execute("""INSERT INTO cost_audit (cost_id, action, before_json, after_json, recorded_at)
                                 VALUES (?,?,?,?,?)""",
                              (exists["id"], "update", _json.dumps(before), _json.dumps(after), _now()))
                continue
            now = _now()
            c.execute("""INSERT INTO cost_entries (product_id, campaign_id, content_item_id, bucket,
                           amount, recorded_at, incurred_at, currency, source, external_id, status, note)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (item.get("product_id"), item.get("campaign_id"), item["id"], bucket,
                       float(amount), now, now, "VND", "video", external, "confirmed",
                       "chi phí video (ghi nhận một lần khi nhập số liệu)"))
            created.append(bucket)
        return created

    @app.post("/api/content-items/<int:cid>/performance")
    def add_performance(cid):
        """New MEASUREMENT snapshot. Fields NOT sent inherit the latest snapshot;
        an explicit 0 is stored as 0; null/"" means 'unknown' and inherits too.

        Directive 017: snapshots are measurements, not cost rows. Cost fields
        (cost_gemini / cost_production) on a snapshot become exactly ONE cost
        event for the content item, created when the number is first entered -
        later snapshots updating views never move that cost to another month.
        The legacy `cost_muse` field is REJECTED (HTTP 400).
        """
        data = request.get_json(silent=True) or {}
        if "cost_muse" in data:
            return jsonify(error="cost_muse đã bị loại bỏ (Directive 014). Dùng cost_production."), 400
        from app.validation import InvalidNumber, parse_count, parse_money
        money = {"commission", "cost_gemini", "cost_production"}
        counts = {"views", "impressions", "likes", "comments", "shares", "saves", "clicks",
                  "orders", "confirmed_orders", "cancelled_orders"}
        cols = ("views impressions avg_watch_time completion_rate likes comments shares saves "
                "clicks orders confirmed_orders cancelled_orders commission cost_gemini cost_muse "
                "cost_production hours_spent").split()
        c = conn()
        item = db.query(c, "SELECT * FROM content_items WHERE id=?", (cid,))
        if not item:
            return jsonify(error="content item not found"), 404
        item = item[0]
        prev = db.query(c, "SELECT * FROM content_performance WHERE content_item_id=? "
                           "ORDER BY id DESC LIMIT 1", (cid,))
        prev = prev[0] if prev else {}
        values, sent = [], {}
        try:
            for col in cols:
                if col in data and data[col] is not None and data[col] != "":
                    raw = data[col]
                    if col in money:
                        v = parse_money(raw, col)
                    elif col in counts:
                        v = parse_count(raw, col)
                    else:
                        v = parse_money(raw, col)  # rates, watch time, hours
                    sent[col] = v
                else:
                    # inherit the previous snapshot; first snapshot -> NULL (unknown)
                    v = prev.get(col) if prev else None
                values.append(v)
        except InvalidNumber as exc:
            return jsonify(error=str(exc)), 400
        cost_events = []
        try:
            with c:  # snapshot + first-time cost events commit together
                cur = c.execute(f"""INSERT INTO content_performance (content_item_id, recorded_at,
                    {', '.join(cols)}) VALUES (?,?,{', '.join('?' for _ in cols)})""",
                    (cid, _now(), *values))
                per_id = cur.lastrowid
                cost_events = _record_video_costs_once(c, item, sent)
        except Exception:
            return jsonify(error="lưu số liệu thất bại, không có gì thay đổi"), 500
        return jsonify(id=per_id, inherited=[col for col in cols if col not in sent],
                       cost_events_created=cost_events), 201

    @app.get("/api/content-items/<int:cid>/performance")
    def list_performance(cid):
        return jsonify(db.query(conn(), "SELECT * FROM content_performance WHERE content_item_id=? "
                                        "ORDER BY id DESC", (cid,)))

    @app.get("/api/content-items/<int:cid>/metrics")
    def content_metrics(cid):
        from app.profit import metrics
        rows = db.query(conn(), "SELECT * FROM content_performance WHERE content_item_id=? ORDER BY id DESC LIMIT 1",
                        (cid,))
        if not rows:
            return jsonify(error="no performance data"), 404
        r = rows[0]
        commission = float(r["commission"] or 0)
        m = metrics(clicks=r["clicks"], orders=r["orders"], commission_confirmed=commission,
                    spend=0, hours=r["hours_spent"], impressions=r["impressions"],
                    revenue_views=r["views"],
                    costs={"gemini": r["cost_gemini"], "content_production": r["cost_production"]})
        # Snapshot commission is SELF-REPORTED - it is never verified ledger revenue.
        return jsonify(metrics=m, raw=r,
                       commission_source="performance_snapshot (chưa đối soát – không phải doanh thu xác minh)",
                       missing=[c for c in ("views", "impressions", "clicks", "orders", "commission",
                                            "cost_gemini", "cost_production")
                               if r.get(c) is None])

    @app.get("/api/content-items/<int:cid>/diagnosis")
    def content_diagnosis(cid):
        """Code-first diagnosis of one video's funnel; AI only explains when asked.

        Funnel: impressions -> views -> clicks -> orders -> commission.
        Each finding names the weakest stage with real numbers (never invented).
        """
        from app import intelligence
        from app.profit import metrics
        rows = db.query(conn(), "SELECT * FROM content_performance WHERE content_item_id=? "
                                "ORDER BY id DESC LIMIT 1", (cid,))
        if not rows:
            return jsonify(error="no performance data"), 404
        r = rows[0]
        m = metrics(clicks=r["clicks"], orders=r["orders"],
                    commission_confirmed=r["commission"] or 0, hours=r["hours_spent"],
                    impressions=r["impressions"], revenue_views=r["views"],
                    costs={"gemini": r["cost_gemini"], "content_production": r["cost_production"]})
        findings = []
        if (r["views"] or 0) and (r["clicks"] or 0) and (r["clicks"] / r["views"]) < 0.02:
            findings.append({"stage": "views→clicks", "problem": "Nhiều views nhưng ít clicks",
                             "evidence": {"views": r["views"], "clicks": r["clicks"]},
                             "fix": "Hook/CTA mạnh hơn, thêm lý do bấm ngay đầu video"})
        if (r["clicks"] or 0) and (r["orders"] or 0) and (r["orders"] / r["clicks"]) < 0.02:
            findings.append({"stage": "clicks→orders", "problem": "Nhiều clicks nhưng ít đơn",
                             "evidence": {"clicks": r["clicks"], "orders": r["orders"]},
                             "fix": "Trang đích/giá/độ tin cậy sản phẩm – kiểm tra lại offer"})
        if (r["orders"] or 0) and (r["commission"] or 0) and \
                (r["commission"] / max(r["orders"], 1)) < 10_000:
            findings.append({"stage": "orders→commission", "problem": "Đơn cao nhưng hoa hồng thấp",
                             "evidence": {"orders": r["orders"], "commission": r["commission"]},
                             "fix": "Chọn sản phẩm có commission_rate cao hơn"})
        if (m["profit"] or 0) < 0:
            findings.append({"stage": "cost", "problem": "Chi phí sản xuất vượt doanh thu",
                             "evidence": {"profit": m["profit"], "spend": m["spend"]},
                             "fix": "Giảm chi phí hoặc cải thiện chuyển đổi"})
        out = {"content_item_id": cid, "metrics": m, "findings": findings,
               "data_source": "performance_snapshot",
               "ai_available": ai_status_dict()["live_usable"]}
        if request.args.get("ai") == "1" and out["ai_available"]:
            res = intelligence.analyze(
                app.config["AI_MANAGER"], conn(), {}, "performance_diagnosis",
                "Bạn là chuyên gia tối ưu video affiliate. Số liệu ĐÃ TÍNH bằng code:\n"
                + json.dumps({"metrics": m, "findings": findings}, ensure_ascii=False)
                + "\nChỉ giải thích & đề xuất. Trả lời CHỈ JSON: "
                  '{"summary": "...", "top_fix": "...", "experiments": ["A/B đề xuất"]}. Tiếng Việt.')
            out["ai"] = res if res.get("ok") else {"error": res.get("error")}
        return jsonify(out)

    # ---------- content versions ----------
    @app.post("/api/content-drafts/<int:did>/versions")
    def add_content_version(did):
        c = conn()
        if not db.query(c, "SELECT id FROM content_drafts WHERE id=?", (did,)):
            return jsonify(error="draft not found"), 404
        data = request.get_json(silent=True) or {}
        last = db.query(c, "SELECT MAX(version) v FROM content_versions WHERE draft_id=?", (did,))
        version = (last[0]["v"] or 0) + 1
        vid = db.execute(c, """INSERT INTO content_versions (draft_id, version, hook, script, caption,
            cta, title, keywords, hashtags, ai_model, change_summary, status, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (did, version, data.get("hook"), data.get("script"), data.get("caption"), data.get("cta"),
             data.get("title"), data.get("keywords"), data.get("hashtags"), data.get("ai_model"),
             data.get("change_summary"), data.get("status", "draft"), _now()))
        return jsonify(id=vid, version=version), 201

    @app.get("/api/content-drafts/<int:did>/versions")
    def list_content_versions(did):
        return jsonify(db.query(conn(), "SELECT * FROM content_versions WHERE draft_id=? "
                                        "ORDER BY version DESC", (did,)))

    @app.post("/api/content-drafts/<int:did>/versions/<int:version>/restore")
    def restore_content_version(did, version):
        """Restore = create a NEW version with the old content (history kept)."""
        c = conn()
        rows = db.query(c, "SELECT * FROM content_versions WHERE draft_id=? AND version=?",
                        (did, version))
        if not rows:
            return jsonify(error="version not found"), 404
        src = rows[0]
        last = db.query(c, "SELECT MAX(version) v FROM content_versions WHERE draft_id=?", (did,))
        new_version = (last[0]["v"] or 0) + 1
        vid = db.execute(c, """INSERT INTO content_versions (draft_id, version, hook, script, caption,
            cta, title, keywords, hashtags, change_summary, status, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (did, new_version, src["hook"], src["script"], src["caption"], src["cta"], src["title"],
             src["keywords"], src["hashtags"], f"restored from v{version}", "draft", _now()))
        return jsonify(id=vid, version=new_version, restored_from=version), 201

    @app.patch("/api/content-versions/<int:vid>")
    def update_content_version(vid):
        data = request.get_json(silent=True) or {}
        rows = db.query(conn(), "SELECT * FROM content_versions WHERE id=?", (vid,))
        if not rows:
            return jsonify(error="not found"), 404
        status = data.get("status")
        if status is not None and status not in ("draft", "approved", "archived"):
            return jsonify(error="invalid status"), 400
        if status:
            db.execute(conn(), "UPDATE content_versions SET status=? WHERE id=?", (status, vid))
        return jsonify(db.query(conn(), "SELECT * FROM content_versions WHERE id=?", (vid,))[0])

    # ---------- production checklist (Phase 6/9) ----------
    CHECKLIST_STEPS = ("hook", "script", "caption", "cta", "thumbnail", "caption_tracking_link",
                       "compliance_check", "recording", "editing", "review", "publish", "measure")

    def _ensure_checklist(c, cid: int) -> None:
        for step in CHECKLIST_STEPS:
            c.execute("""INSERT OR IGNORE INTO production_checklist (content_item_id, step, done, created_at)
                         VALUES (?,?,0,?)""", (cid, step, _now()))

    @app.get("/api/content-items/<int:cid>/checklist")
    def get_checklist(cid):
        c = conn()
        if not db.query(c, "SELECT id FROM content_items WHERE id=?", (cid,)):
            return jsonify(error="content item not found"), 404
        with c:
            _ensure_checklist(c, cid)
        rows = db.query(c, "SELECT * FROM production_checklist WHERE content_item_id=? ORDER BY id", (cid,))
        done = sum(1 for r in rows if r["done"])
        return jsonify(items=rows, done=done, total=len(rows),
                       complete=bool(rows) and done == len(rows))

    @app.patch("/api/content-items/<int:cid>/checklist/<step>")
    def set_checklist_step(cid, step):
        data = request.get_json(silent=True) or {}
        done = data.get("done")
        if not isinstance(done, bool):
            return jsonify(error="done phải là true/false"), 400
        if step not in CHECKLIST_STEPS:
            return jsonify(error=f"step phải là một trong {list(CHECKLIST_STEPS)}"), 400
        c = conn()
        if not db.query(c, "SELECT id FROM content_items WHERE id=?", (cid,)):
            return jsonify(error="content item not found"), 404
        with c:
            _ensure_checklist(c, cid)
            c.execute("""UPDATE production_checklist SET done=?, done_at=?
                         WHERE content_item_id=? AND step=?""",
                      (1 if done else 0, _now() if done else None, cid, step))
        rows = db.query(c, "SELECT * FROM production_checklist WHERE content_item_id=? ORDER BY id", (cid,))
        done_n = sum(1 for r in rows if r["done"])
        return jsonify(items=rows, done=done_n, total=len(rows),
                       complete=bool(rows) and done_n == len(rows))

    # ---------- content assets (user-supplied references only) ----------
    ASSET_KINDS = ("reference", "script_file", "image_ref", "video_ref", "note")

    @app.post("/api/content-items/<int:cid>/assets")
    def add_asset(cid):
        data = request.get_json(silent=True) or {}
        label = str(data.get("label") or "").strip()
        if not label or len(label) > 200:
            return jsonify(error="label bắt buộc (tối đa 200 ký tự)"), 400
        kind = data.get("kind") or "reference"
        if kind not in ASSET_KINDS:
            return jsonify(error=f"kind phải là một trong {list(ASSET_KINDS)}"), 400
        url = data.get("url")
        if url and not str(url).startswith(("http://", "https://")):
            return jsonify(error="url phải là http(s)"), 400
        c = conn()
        if not db.query(c, "SELECT id FROM content_items WHERE id=?", (cid,)):
            return jsonify(error="content item not found"), 404
        # never store media itself - only a reference the user supplies
        aid = db.execute(c, """INSERT INTO content_assets (content_item_id, product_id, kind, label,
            url, note, created_at) VALUES (?,?,?,?,?,?,?)""",
            (cid, data.get("product_id"), kind, label, url or None, data.get("note"), _now()))
        return jsonify(id=aid), 201

    @app.get("/api/content-items/<int:cid>/assets")
    def list_assets(cid):
        return jsonify(db.query(conn(), "SELECT * FROM content_assets WHERE content_item_id=? "
                                        "ORDER BY id DESC", (cid,)))

    @app.delete("/api/assets/<int:aid>")
    def delete_asset(aid):
        if not db.query(conn(), "SELECT id FROM content_assets WHERE id=?", (aid,)):
            return jsonify(error="not found"), 404
        db.execute(conn(), "DELETE FROM content_assets WHERE id=?", (aid,))
        return jsonify(ok=True)

    # ---------- real user-file intake (content-addressed, local only) ----------
    # Files live next to the user database, never inside the application bundle.
    # URL-only content_assets rows keep working and are never treated as files.
    FILE_ROOT = os.path.join(os.path.dirname(db_path), "files")
    FILE_MIME = {
        "txt": "text/plain", "md": "text/markdown", "csv": "text/csv",
        "json": "application/json", "pdf": "application/pdf",
        "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
        "gif": "image/gif", "webp": "image/webp",
        "mp4": "video/mp4", "webm": "video/webm", "mov": "video/quicktime",
        "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4",
    }

    def _file_root() -> str:
        root = os.path.abspath(FILE_ROOT)
        os.makedirs(root, exist_ok=True)
        return root

    def _file_path(stored_name: str) -> str:
        root = _file_root()
        path = os.path.abspath(os.path.join(root, stored_name))
        if os.path.commonpath([path, root]) != root:
            raise ValueError("invalid stored file path")
        return path

    def _declared_mime(filename: str):
        ext = (os.path.splitext(filename)[1] or "").lstrip(".").lower()
        return FILE_MIME.get(ext), ext

    def _sniff_mime(head: bytes, ext: str):
        """Return actual MIME from signature. Never trust extension alone."""
        if head.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if head.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if head.startswith((b"GIF87a", b"GIF89a")):
            return "image/gif"
        if head.startswith(b"RIFF") and len(head) >= 12:
            if head[8:12] == b"WEBP":
                return "image/webp"
            if head[8:12] == b"WAVE":
                return "audio/wav"
            return None
        if len(head) >= 12 and head[4:8] == b"ftyp":
            brand = head[8:12]
            if brand.startswith((b"isom", b"iso2", b"avc1", b"mp41", b"mp42", b"M4V ")):
                return "video/mp4"
            if brand.startswith((b"M4A ", b"mp4a")):
                return "audio/mp4"
            return None
        if head.startswith(b"%PDF-"):
            return "application/pdf"
        if head.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3")):
            return "audio/mpeg"
        if ext in ("txt", "md", "csv", "json"):
            try:
                head.decode("utf-8")
            except UnicodeDecodeError:
                return None
            return FILE_MIME[ext]
        return None

    def _file_kind(mime: str) -> str:
        if mime.startswith("image/"):
            return "image"
        if mime.startswith("video/"):
            return "video"
        if mime.startswith("audio/"):
            return "audio"
        if mime in ("application/pdf", "text/plain", "text/markdown",
                    "text/csv", "application/json"):
            return "document"
        return "other"

    def _image_size(path: str):
        try:
            from PIL import Image
            with Image.open(path) as im:
                return int(im.size[0]), int(im.size[1])
        except Exception:  # noqa: BLE001 - unreadable image remains an imported file
            return None, None

    @app.post("/api/files")
    def upload_file():
        """Import a real user file. Multipart only, local origins only.

        Content-addressed storage: identical bytes map to the same payload, so
        repeated/concurrent imports cannot duplicate the stored file. A unique
        (content_item_id, sha256, original_name) constraint dedupes DB rows.
        """
        f = request.files.get("file")
        if f is None or not f.filename:
            return jsonify(error="Chọn file cần import"), 400
        filename = os.path.basename(str(f.filename)).strip()
        if not filename or len(filename) > 200:
            return jsonify(error="Tên file không hợp lệ"), 400
        declared, ext = _declared_mime(filename)
        head = f.stream.read(64)
        f.stream.seek(0)
        actual = _sniff_mime(head, ext)
        if actual is None or (declared and actual != declared):
            return jsonify(error="Định dạng file không được hỗ trợ hoặc không khớp nội dung"), 415
        mime = actual
        kind = _file_kind(mime)
        if kind == "other":
            return jsonify(error="Loại file không được hỗ trợ"), 415

        limits = dict(app.config.get("UPLOAD_LIMITS_MB") or {})
        cap_mb = int(limits.get(kind, limits.get("other", 15)))
        cap_bytes = cap_mb * 1024 * 1024
        placeholder = hashlib.sha256(str(time.time_ns()).encode()).hexdigest()
        stored = f"{placeholder[:2]}/{placeholder}.{ext}"
        tmp = _file_path(stored) + f".tmp.{os.getpid()}"
        digest = ""
        try:
            os.makedirs(os.path.dirname(tmp), exist_ok=True)
            h = hashlib.sha256()
            with open(tmp, "wb") as fh:
                while True:
                    chunk = f.stream.read(1024 * 1024)
                    if not chunk: break
                    fh.write(chunk)
                    h.update(chunk)
            size = os.path.getsize(tmp)
            if not size or size > cap_bytes:
                os.remove(tmp)
                return jsonify(error=f"File trống hoặc vượt giới hạn {cap_mb} MB cho {kind}"), 413
            digest = h.hexdigest()
            stored = f"{digest[:2]}/{digest}.{ext}"
            final = _file_path(stored)
            os.makedirs(os.path.dirname(final), exist_ok=True)
            if not os.path.exists(final):
                os.replace(tmp, final)
            elif os.path.exists(tmp):
                os.remove(tmp)
            path = final
            width, height = _image_size(path) if kind == "image" else (None, None)
        except Exception:
            if tmp and os.path.exists(tmp): os.remove(tmp)
            raise

        label = str(request.form.get("label") or filename).strip()[:200]
        raw_cid = request.form.get("content_item_id")
        raw_pid = request.form.get("product_id")
        raw_replace = request.form.get("replace_id")
        c = conn()
        try:
            cid = int(raw_cid) if raw_cid else None
            product_id = int(raw_pid) if raw_pid else None
            replace_id = int(raw_replace) if raw_replace else None
        except (TypeError, ValueError):
            return jsonify(error="ID không hợp lệ"), 400
        if cid and not db.query(c, "SELECT id FROM content_items WHERE id=?", (cid,)):
            return jsonify(error="content item not found"), 404
        if replace_id:
            target = db.query(c, "SELECT * FROM media_files WHERE id=?", (replace_id,))
            if not target:
                return jsonify(error="file cần gắn lại không tồn tại"), 404
            row = target[0]
            db.execute(c, """UPDATE media_files SET original_name=?, stored_name=?, mime=?,
                size_bytes=?, width=?, height=?, sha256=?, note='user_relink'
                WHERE id=?""",
                (filename, stored, mime, size, width, height, digest, replace_id))
            return jsonify(id=replace_id, status="RELINKED", sha256=digest, kind=kind,
                           mime=mime, size=size, width=width, height=height,
                           download_url=f"/api/files/{replace_id}/download",
                           preview_url=f"/api/files/{replace_id}/preview"), 201

        existing = db.query(c, """SELECT id FROM media_files
            WHERE sha256=? AND original_name=? AND content_item_id IS ?""",
            (digest, filename, cid))
        if existing:
            fid = existing[0]["id"]
            status = "EXISTING"
        else:
            fid = db.execute(c, """INSERT INTO media_files
                (content_item_id, product_id, kind, label, original_name, stored_name,
                 mime, size_bytes, width, height, sha256, note, source, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (cid, product_id, kind, label, filename, stored, mime, size,
                 width, height, digest, "user_import", "user_import", _now()))
            status = "IMPORTED"
        return jsonify(id=fid, status=status, sha256=digest, kind=kind,
                       mime=mime, size=size, width=width, height=height,
                       download_url=f"/api/files/{fid}/download",
                       preview_url=f"/api/files/{fid}/preview"), 201

    @app.get("/api/files")
    def list_files():
        rows = db.query(conn(), """SELECT id, content_item_id, product_id, kind, label,
            original_name, stored_name, mime, size_bytes, width, height, sha256,
            source, created_at
            FROM media_files ORDER BY id DESC LIMIT 200""")
        root = _file_root()
        for row in rows:
            row["missing"] = not os.path.exists(os.path.join(root, row["stored_name"])) if row.get("stored_name") else True
        return jsonify(files=rows)

    def _media_row(fid: int):
        rows = db.query(conn(), "SELECT * FROM media_files WHERE id=?", (fid,))
        return rows[0] if rows else None

    @app.get("/api/files/<int:fid>/preview")
    def preview_file(fid):
        row = _media_row(fid)
        if not row:
            return jsonify(error="not found"), 404
        path = _file_path(row["stored_name"])
        if not os.path.exists(path):
            return jsonify(error="MISSING_FILE", sha256=row["sha256"]), 410
        return send_file(path, mimetype=row["mime"] or "application/octet-stream",
                         as_attachment=False, conditional=True)

    @app.get("/api/files/<int:fid>/download")
    def download_file(fid):
        row = _media_row(fid)
        if not row:
            return jsonify(error="not found"), 404
        path = _file_path(row["stored_name"])
        if not os.path.exists(path):
            return jsonify(error="MISSING_FILE", sha256=row["sha256"]), 410
        return send_file(path, mimetype=row["mime"] or "application/octet-stream",
                         as_attachment=True, download_name=row["original_name"] or "file")

    @app.delete("/api/files/<int:fid>")
    def delete_file(fid):
        row = _media_row(fid)
        if not row:
            return jsonify(error="not found"), 404
        db.execute(conn(), "DELETE FROM media_files WHERE id=?", (fid,))
        path = _file_path(row["stored_name"])
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        return jsonify(ok=True, sha256=row["sha256"])

    # ---------- cost events (the ONLY cost source) ----------
    def _cost_payload(data: dict) -> tuple[dict | None, tuple | None]:
        """Validate cost-event fields. Returns (fields, error_response)."""
        import json as _json  # noqa: F401  (kept for clarity of return shape)
        from app.profit import COST_BUCKETS
        from app.timeutil import iso, parse_ts
        from app.validation import InvalidNumber, parse_money
        out: dict = {}
        if data.get("bucket") is not None:
            if data["bucket"] not in COST_BUCKETS:
                return None, ({"error": f"bucket must be one of {list(COST_BUCKETS)}"}, 400)
            out["bucket"] = data["bucket"]
        for key in ("amount",):
            if data.get(key) is not None:
                try:
                    out[key] = parse_money(data[key], key)
                except InvalidNumber as exc:
                    return None, ({"error": str(exc)}, 400)
        for key in ("incurred_at", "recorded_at"):
            if data.get(key):
                dt = parse_ts(data[key])
                if not dt:
                    return None, ({"error": f"{key} phải là thời gian hợp lệ (ISO)"}, 400)
                out[key] = iso(dt)
        if data.get("currency") is not None:
            cur = str(data["currency"]).upper()[:3]
            if cur != "VND":
                return None, ({"error": "chỉ hỗ trợ VND – không quy đổi ngoại tệ khi chưa có tỷ giá xác minh"}, 400)
            out["currency"] = cur
        if data.get("status") is not None:
            if data["status"] not in ("confirmed", "unallocated"):
                return None, ({"error": "status phải là confirmed hoặc unallocated"}, 400)
            out["status"] = data["status"]
        if data.get("note") is not None:
            if not isinstance(data["note"], str) or len(data["note"]) > 1000:
                return None, ({"error": "note must be a string (max 1000 chars)"}, 400)
            out["note"] = data["note"]
        return out, None

    @app.post("/api/products/<int:pid>/costs")
    def add_cost(pid):
        data = request.get_json(silent=True) or {}
        fields, err = _cost_payload(data)
        if err:
            return jsonify(err[0]), err[1]
        if fields.get("bucket") is None or fields.get("amount") is None:
            return jsonify(error="bucket and amount are required"), 400
        if not db.query(conn(), "SELECT id FROM products WHERE id=?", (pid,)):
            return jsonify(error="product not found"), 404
        c = conn()
        recorded = fields.get("recorded_at") or _now()
        incurred = fields.get("incurred_at") or recorded
        cid = db.execute(c, """INSERT INTO cost_entries (product_id, campaign_id, content_item_id,
            bucket, amount, recorded_at, incurred_at, currency, source, external_id, status, note)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (pid, data.get("campaign_id"), data.get("content_item_id"), fields["bucket"],
             fields["amount"], recorded, incurred, fields.get("currency", "VND"),
             data.get("source", "manual"), data.get("external_id"),
             fields.get("status", "confirmed"), fields.get("note")))
        return jsonify(id=cid), 201

    @app.get("/api/products/<int:pid>/costs")
    def list_costs(pid):
        args = request.args
        sql, params = "SELECT * FROM cost_entries WHERE product_id=?", [pid]
        if args.get("bucket"):
            sql += " AND bucket=?"
            params.append(args["bucket"])
        if args.get("since"):
            sql += " AND COALESCE(incurred_at, recorded_at)>=?"
            params.append(args["since"])
        return jsonify(db.query(conn(), sql + " ORDER BY COALESCE(incurred_at, recorded_at) DESC, id DESC",
                                params))

    @app.patch("/api/costs/<int:cid>")
    def update_cost(cid):
        """Edit a cost event ATOMICALLY: the update and its audit row commit
        together or not at all (Directive 017 §1.7)."""
        import json as _json
        c = conn()
        try:
            with c:  # one transaction for read + update + audit
                row = c.execute("SELECT * FROM cost_entries WHERE id=?", (cid,)).fetchone()
                if not row:
                    return jsonify(error="not found"), 404
                before = dict(row)
                data = request.get_json(silent=True) or {}
                fields, err = _cost_payload(data)
                if err:
                    return jsonify(err[0]), err[1]
                if not fields:
                    return jsonify(error="no fields"), 400
                sets = ", ".join(f"{k}=?" for k in fields)
                c.execute(f"UPDATE cost_entries SET {sets} WHERE id=?", [*fields.values(), cid])
                after = dict(c.execute("SELECT * FROM cost_entries WHERE id=?", (cid,)).fetchone())
                c.execute("""INSERT INTO cost_audit (cost_id, action, before_json, after_json, recorded_at)
                             VALUES (?,?,?,?,?)""",
                          (cid, "update", _json.dumps(before), _json.dumps(after), _now()))
        except Exception:
            return jsonify(error="update failed, nothing changed"), 500
        return jsonify(after)

    @app.get("/api/costs/<int:cid>/audit")
    def cost_audit(cid):
        return jsonify(db.query(conn(), "SELECT * FROM cost_audit WHERE cost_id=? ORDER BY id", (cid,)))

    @app.delete("/api/costs/<int:cid>")
    def delete_cost(cid):
        import json as _json
        c = conn()
        try:
            with c:  # atomic: the audit row and the delete succeed or fail together
                row = c.execute("SELECT * FROM cost_entries WHERE id=?", (cid,)).fetchone()
                if not row:
                    return jsonify(error="not found"), 404
                before = dict(row)
                c.execute("DELETE FROM cost_entries WHERE id=?", (cid,))
                c.execute("""INSERT INTO cost_audit (cost_id, action, before_json, after_json,
                             recorded_at) VALUES (?,?,?,?,?)""",
                          (cid, "delete", _json.dumps(before), None, _now()))
        except Exception:
            return jsonify(error="delete failed, nothing changed"), 500
        return jsonify(ok=True, audit="delete recorded")

    # ---------- Viral Intelligence (public references, user-supplied) ----------
    @app.post("/api/viral-references")
    def add_viral_reference():
        data = request.get_json(silent=True) or {}
        if not (data.get("source_url") or data.get("hook") or data.get("notes")):
            return jsonify(error="source_url, hook or notes required"), 400
        url = data.get("source_url") or ""
        if url and not str(url).startswith(("http://", "https://")):
            return jsonify(error="source_url must be http(s)"), 400
        from app.validation import InvalidNumber, parse_count
        try:
            counts = {k: parse_count(data.get(k), k) if data.get(k) is not None else None
                      for k in ("observed_views", "observed_likes", "observed_comments",
                                "observed_shares", "duration_sec")}
        except InvalidNumber as exc:
            return jsonify(error=str(exc)), 400
        vid = db.execute(conn(), """INSERT INTO viral_references (product_id, platform, source_url,
            creator, observed_views, observed_likes, observed_comments, observed_shares, hook,
            structure, duration_sec, content_angle, cta, notes, data_status, collected_at, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (data.get("product_id"), data.get("platform"), url or None, data.get("creator"),
             counts["observed_views"], counts["observed_likes"], counts["observed_comments"],
             counts["observed_shares"], data.get("hook"), data.get("structure"),
             counts["duration_sec"], data.get("content_angle"), data.get("cta"),
             data.get("notes"), data.get("data_status", "manual"), _now(), _now()))
        return jsonify(id=vid), 201

    @app.get("/api/viral-references")
    def list_viral_references():
        args = request.args
        sql, params = "SELECT * FROM viral_references WHERE 1=1", []
        if args.get("product_id"):
            sql += " AND product_id=?"
            params.append(args["product_id"])
        if args.get("platform"):
            sql += " AND platform=?"
            params.append(args["platform"])
        return jsonify(db.query(conn(), sql + " ORDER BY id DESC", params))

    @app.delete("/api/viral-references/<int:vid>")
    def delete_viral_reference(vid):
        if not db.query(conn(), "SELECT id FROM viral_references WHERE id=?", (vid,)):
            return jsonify(error="not found"), 404
        db.execute(conn(), "DELETE FROM viral_references WHERE id=?", (vid,))
        return jsonify(ok=True)

    @app.post("/api/viral-references/analyze")
    def analyze_viral():
        """Explain WHY observed content worked: observed facts vs AI hypotheses."""
        from app import intelligence
        data = request.get_json(silent=True) or {}
        ids = data.get("ids") or []
        rows = [r for r in db.query(conn(), "SELECT * FROM viral_references ORDER BY id DESC")
                if not ids or r["id"] in ids]
        if not rows:
            return jsonify(error="no references to analyze"), 400
        # observed facts are computed in code, NOT by the AI
        eng = []
        for r in rows:
            v = r.get("observed_views") or 0
            if v:
                eng.append({"id": r["id"],
                            "engagement_rate": round(((r.get("observed_likes") or 0) +
                                                      (r.get("observed_comments") or 0) +
                                                      (r.get("observed_shares") or 0)) / v, 4)})
        facts = {"references": [{k: r.get(k) for k in ("id", "platform", "hook", "structure",
                                                       "duration_sec", "content_angle", "cta",
                                                       "observed_views", "data_status")} for r in rows],
                 "engagement_by_id": eng}
        out = {"observed": facts, "hypotheses": None,
               "ai_available": ai_status_dict()["live_usable"],
               "ai_status": ai_status_dict()["status"]}
        if out["ai_available"] and data.get("ai", True):
            res = intelligence.analyze(
                app.config["AI_MANAGER"], conn(), {}, "viral_analysis",
                "Bạn là chuyên gia phân tích nội dung viral affiliate. DỮ LIỆU QUAN SÁT (do người dùng "
                "cung cấp, tính bằng code):\n" + json.dumps(facts, ensure_ascii=False) +
                "\nPhân biệt rõ QUAN SÁT vs GIẢ THUYẾT. Không sao chép đối thủ – tìm điều học hỏi và "
                "cách tạo phiên bản KHÁC BIỆT. Trả lời CHỈ JSON: "
                '{"why_it_works": ["..."], "learnable": ["..."], "change": ["..."], '
                '"differentiated_angles": ["..."]}. Tiếng Việt.')
            out["hypotheses"] = (res.get("data") if res.get("ok")
                                 else {"error": res.get("error"), "error_class": res.get("error_class")})
        return jsonify(out)

    # ---------- work sessions (dated working time) ----------
    @app.post("/api/work-sessions")
    def add_work_session():
        from datetime import datetime as _dt
        from app.validation import InvalidNumber, parse_count
        data = request.get_json(silent=True) or {}
        started, ended = data.get("started_at"), data.get("ended_at")
        try:
            s, e = _dt.fromisoformat(str(started)), _dt.fromisoformat(str(ended))
        except (TypeError, ValueError):
            return jsonify(error="started_at and ended_at must be ISO datetimes"), 400
        if e < s:
            return jsonify(error="ended_at before started_at"), 400
        minutes = int((e - s).total_seconds() // 60)
        if data.get("duration_minutes") is not None:
            try:
                minutes = parse_count(data["duration_minutes"], "duration_minutes")
            except InvalidNumber as exc:
                return jsonify(error=str(exc)), 400
        if minutes <= 0:
            return jsonify(error="duration must be positive"), 400
        if data.get("product_id") and not db.query(conn(), "SELECT id FROM products WHERE id=?",
                                                  (data["product_id"],)):
            return jsonify(error="product not found"), 404
        wid = db.execute(conn(), """INSERT INTO work_sessions (product_id, campaign_id, content_item_id,
            activity_type, started_at, ended_at, duration_minutes, notes, created_at)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (data.get("product_id"), data.get("campaign_id"), data.get("content_item_id"),
             data.get("activity_type"), _norm_ts(s), _norm_ts(e),
             minutes, data.get("notes"), _now()))
        return jsonify(id=wid, duration_minutes=minutes), 201

    @app.get("/api/work-sessions")
    def list_work_sessions():
        from app.timeutil import resolve_period
        try:
            since, until = resolve_period(request.args.get("period", "all"))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        sql, params = "SELECT * FROM work_sessions WHERE 1=1", []
        # Overlap, not containment: a session crossing midnight belongs to both days.
        sql += " AND started_at < ? AND ended_at > ?"
        params.extend([until, since])
        if request.args.get("product_id"):
            sql += " AND product_id=?"
            params.append(request.args["product_id"])
        return jsonify(db.query(conn(), sql + " ORDER BY started_at DESC", params))

    @app.delete("/api/work-sessions/<int:wid>")
    def delete_work_session(wid):
        if not db.query(conn(), "SELECT id FROM work_sessions WHERE id=?", (wid,)):
            return jsonify(error="not found"), 404
        db.execute(conn(), "DELETE FROM work_sessions WHERE id=?", (wid,))
        return jsonify(ok=True)

    @app.get("/api/work-sessions/summary")
    def work_session_summary():
        """Hours + sessions per activity, using the SAME overlap split as finance."""
        from app.finance import hours_in_period, undated_hours
        from app.timeutil import overlap_minutes, resolve_period
        try:
            since, until = resolve_period(request.args.get("period", "week"))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        c = conn()
        rows = db.query(c, "SELECT * FROM work_sessions WHERE started_at < ? AND ended_at > ? "
                           "ORDER BY started_at DESC", (until, since))
        by_activity: dict = {}
        for r in rows:
            mins = overlap_minutes(r["started_at"], r["ended_at"], since, until)
            key = r["activity_type"] or "other"
            by_activity[key] = round(by_activity.get(key, 0.0) + mins, 1)
        return jsonify(window={"since": since, "until": until},
                       hours=hours_in_period(c, since, until),
                       undated_hours=undated_hours(c),
                       minutes_by_activity=by_activity,
                       sessions=[{**r,
                                  "minutes_in_period": round(overlap_minutes(r["started_at"],
                                                                             r["ended_at"],
                                                                             since, until), 1)}
                                 for r in rows])

    # ---------- Commission ledger (Finance Center) ----------
    @app.get("/api/commissions")
    def list_commissions():
        """Current state per commission_id (latest row); legacy rows that were
        already reconciled (superseded_by set) are excluded from the pending list."""
        args = request.args
        rows = db.query(conn(), """SELECT l.*, e.product_id, e.name AS experiment_name,
                                          p.name AS product_name, p.platform
                                   FROM commission_ledger l
                                   LEFT JOIN experiments e ON e.id = l.experiment_id
                                   LEFT JOIN products p ON p.id = e.product_id
                                   ORDER BY l.id""")
        latest = {}
        for r in rows:
            if r["commission_id"]:
                latest[r["commission_id"]] = r
        current = list(latest.values())
        legacy = [r for r in rows if not r["commission_id"] and not r["superseded_by"]]
        out = current + legacy
        if args.get("state"):
            out = [r for r in out if r["state"] == args["state"]]
        if args.get("product_id"):
            out = [r for r in out if str(r["product_id"]) == args["product_id"]]
        if args.get("platform"):
            out = [r for r in out if (r["platform"] or "") == args["platform"]]
        if args.get("q"):
            q = args["q"].lower()
            out = [r for r in out if q in str(r["commission_id"] or "").lower()
                   or q in str(r["order_id"] or "").lower()]
        out.sort(key=lambda r: r["id"], reverse=True)
        return jsonify(out)

    @app.get("/api/commissions/<commission_id>/history")
    def commission_history(commission_id):
        """Full history for a commission id, INCLUDING rows reconciled into it."""
        rows = db.query(conn(), """SELECT * FROM commission_ledger WHERE commission_id=?
                                   OR superseded_by=? ORDER BY id""", (commission_id, commission_id))
        return jsonify(rows) if rows else (jsonify(error="not found"), 404)

    @app.post("/api/commissions/reconcile")
    def reconcile_commission():
        """Attach a stable commission_id to a legacy row - append-only audit.

        We never invent an id: the USER supplies the real platform id. The old
        row is kept and marked superseded_by=<id>; a new row with the same
        state/amount and the id is added. Both happen in ONE transaction.
        """
        data = request.get_json(silent=True) or {}
        try:
            ledger_id = int(data.get("ledger_id"))
        except (TypeError, ValueError):
            return jsonify(error="ledger_id required"), 400
        cid = str(data.get("commission_id") or "").strip()
        if not cid:
            return jsonify(error="commission_id (from the platform) required"), 400
        if len(cid) > 200:
            return jsonify(error="commission_id too long"), 400
        c = conn()
        try:
            with c:  # atomic: check + insert + mark, or nothing at all
                row = c.execute("SELECT * FROM commission_ledger WHERE id=?", (ledger_id,)).fetchone()
                if not row:
                    return jsonify(error="not found"), 404
                row = dict(row)
                if row["commission_id"]:
                    return jsonify(error="row already has a commission_id"), 409
                if row["superseded_by"]:
                    return jsonify(error="row already reconciled", commission_id=row["superseded_by"]), 409
                if c.execute("SELECT id FROM commission_ledger WHERE commission_id=?",
                             (cid,)).fetchone():
                    return jsonify(error="commission_id already used"), 409
                cur = c.execute("""INSERT INTO commission_ledger (experiment_id, campaign_id,
                    commission_id, order_id, transaction_id, state, amount, recorded_at, note)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                    (row["experiment_id"], row.get("campaign_id"), cid, row["order_id"],
                     row["transaction_id"], row["state"], row["amount"], _now(),
                     f"reconciled from ledger #{ledger_id}"))
                new_id = cur.lastrowid
                c.execute("""UPDATE commission_ledger SET superseded_by=?,
                             note=COALESCE(note,'') || ? WHERE id=?""",
                          (cid, f" [reconciled -> {cid}]", ledger_id))
        except Exception:
            return jsonify(error="reconcile failed, nothing changed"), 500
        return jsonify(id=new_id, reconciled_from=ledger_id, commission_id=cid), 201

    # ---------- Finance exports ----------
    def _csv_safe(value):
        """Prevent CSV/formula injection: text starting with = + - @ (or tab/CR)
        is prefixed with an apostrophe so a spreadsheet treats it as text."""
        if isinstance(value, str) and value and value[0] in "=+-@\t\r":
            return "'" + value
        return value

    @app.get("/api/finance/export.csv")
    def finance_export():
        """CSV export: per-product (default), per-campaign or summary.

        `period` scopes revenue/costs to the same window everywhere, so the
        file reconciles with the Finance Center on screen.
        """
        import csv as _csv
        import io
        from app.finance import campaign_finance, portfolio_finance, product_finance
        from app.timeutil import resolve_period
        kind = request.args.get("kind", "products")
        if kind not in ("products", "campaigns", "summary"):
            return jsonify(error="kind must be products, campaigns or summary"), 400
        try:
            since, until = resolve_period(request.args.get("period", "all"))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        buf = io.StringIO()
        w = _csv.writer(buf)
        c = conn()
        if kind == "campaigns":
            cf = campaign_finance(c, since, until)
            w.writerow(["row", "campaign_id", "name", "status", "product_id", "affiliate_link_id",
                        "accrual_revenue", "costs", "profit_before_tax", "period_since", "period_until"])
            for camp in cf["campaigns"]:
                w.writerow(["campaign", camp["id"], _csv_safe(camp["name"]), camp["status"],
                            camp["product_id"], camp["affiliate_link_id"], camp["accrual_revenue"],
                            camp["costs"], camp["profit_before_tax"], since, until])
            u = cf["unallocated"]
            w.writerow(["unallocated", "", "Chưa gán chiến dịch", "", "", "",
                        u["accrual_revenue"], u["costs"], u["profit_before_tax"], since, until])
            w.writerow(["TOTAL", "", "", "", "", "", cf["totals"]["accrual_revenue"],
                        cf["totals"]["costs"], cf["totals"]["profit_before_tax"], since, until])
        elif kind == "summary":
            f = portfolio_finance(c, since, until)
            w.writerow(["metric", "value"])
            for k, v in (("period_since", since), ("period_until", until),
                         ("verified_commission_position", f["commission"]["net_confirmed"]),
                         ("pending_commission_position", f["commission"]["forecast_total"]),
                         ("unreconciled_commission", f["commission"]["unreconciled_amount"]),
                         ("missing_id_rows", f["commission"]["missing_id_rows"]),
                         ("accrual_revenue_in_period", f["accrual_revenue"]),
                         ("cash_received_in_period", f["cash_received"]),
                         ("refunded_position", f["commission"]["refunded"]),
                         ("cancelled_position", f["commission"]["cancelled"]),
                         ("costs_in_period", f["costs"]["total"]),
                         ("profit_before_tax_in_period", f["profit_before_tax"]),
                         ("hours_logged_in_period", f["hours_logged"]),
                         ("profit_per_hour", f["profit_per_hour"])):
                w.writerow([k, v])
        else:
            w.writerow(["product_id", "name", "platform", "permission", "verified_commission",
                        "pending_commission", "unreconciled_commission", "costs", "profit_before_tax"])
            for p in db.query(c, "SELECT id, name, platform, permission_status FROM products ORDER BY id"):
                f = product_finance(c, p["id"])
                w.writerow([p["id"], _csv_safe(p["name"]), p["platform"], p["permission_status"],
                            f["commission"]["net_confirmed"], f["commission"]["forecast_total"],
                            f["commission"]["unreconciled_amount"], f["costs"]["total"],
                            f["profit_before_tax"]])
        resp = app.response_class(buf.getvalue(), mimetype="text/csv")
        resp.headers["Content-Disposition"] = f"attachment; filename=afftool-{kind}.csv"
        return resp

    @app.get("/api/products/<int:pid>/profit")
    def product_profit(pid):
        """Reconciliation via the shared Financial Service (single source of truth)."""
        from app.finance import product_finance
        f = product_finance(conn(), pid)
        return jsonify({**f["metrics"], **f})

    @app.post("/api/experiments/<int:eid>/commissions")
    def add_commission(eid):
        from app.profit import valid_transition
        data = request.get_json(silent=True) or {}
        state = str(data.get("state") or "").lower()
        if state not in ("forecast", "pending", "confirmed", "paid", "adjusted", "cancelled", "refunded"):
            return jsonify(error="invalid state"), 400
        from app.validation import InvalidNumber, parse_money
        try:
            amount = parse_money(data.get("amount"), "amount")
        except InvalidNumber as exc:
            return jsonify(error=str(exc)), 400
        commission_id = (str(data.get("commission_id")).strip()
                         if data.get("commission_id") not in (None, "") else None)
        if commission_id:
            # Deterministic order: the newest row is MAX(id), never SQLite default order.
            prev = db.query(conn(), "SELECT state, amount FROM commission_ledger WHERE commission_id=? "
                                    "ORDER BY id DESC LIMIT 1", (commission_id,))
            if prev and not valid_transition(prev[0]["state"], state):
                return jsonify(error=f"invalid transition {prev[0]['state']} -> {state}"), 400
            if prev and state == "adjusted" and amount > float(prev[0]["amount"]):
                return jsonify(error="adjusted amount cannot exceed the previous amount"), 400
        lid = db.execute(conn(), """INSERT INTO commission_ledger (experiment_id, commission_id, order_id,
            transaction_id, state, amount, recorded_at, note) VALUES (?,?,?,?,?,?,?,?)""",
            (eid, commission_id, data.get("order_id"), data.get("transaction_id"), state,
             amount, _now(), data.get("note")))
        return jsonify(id=lid), 201

    # ---------- Code-first decision report (no AI required) ----------
    @app.get("/api/products/<int:pid>/decision-report")
    def product_decision_report(pid):
        """Evidence-grounded decision report. Works fully offline.

        Never returns "nên bán"; actions are RESEARCH_MORE/WATCHLIST/TEST/
        SCALE_WITH_APPROVAL/PAUSE/REJECT with explicit gaps and assumptions.
        """
        from app.decision_report import decision_report
        from app.finance import finance_facts
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (pid,))
        if not rows:
            return jsonify(error="not found"), 404
        return jsonify(decision_report(rows[0], finance_facts(conn(), pid)))

    # ---------- AI Decision Engine ----------
    @app.post("/api/products/<int:pid>/decision")
    def decision(pid):
        """Combine code-computed facts with an AI recommendation.

        Financial arithmetic and scoring stay in code; the AI only explains.
        """
        from app import intelligence
        from app.finance import finance_facts
        from app.scoring import classify, compliance_gate, promotable, score_product
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (pid,))
        if not rows:
            return jsonify(error="not found"), 404
        p = rows[0]
        s = score_product(p)
        gate = compliance_gate(p)
        can_promote = promotable(p, s)
        facts = {"score": s["score"], "confidence": s["confidence"],
                 "class": classify(s["score"], s["confidence"], s["components"]),
                 "compliance": gate, "can_promote": can_promote,
                 "finance": finance_facts(conn(), pid)}
        guard = ("\nQUAN TRỌNG: can_promote=false => KHÔNG được khuyến nghị đăng quảng bá; "
                 "chỉ khuyến nghị nghiên cứu thêm." if not can_promote else "")
        prompt = (
            "Bạn là chuyên gia quyết định kinh doanh affiliate. DỮ LIỆU (tính toán đã làm bằng code, không tự tính lại):\n"
            f"{json.dumps({'product': intelligence.product_context(p), 'facts': facts}, ensure_ascii=False)}\n\n"
            "Trả lời CHỈ bằng JSON hợp lệ:\n"
            '{"recommendation": "nên bán | cần thử nghiệm | không nên bán", "reasons": ["..."], '
            '"risks": ["..."], "uncertainty": "thấp|trung bình|cao", "next_test": "...", '
            '"stop_criteria": "...", "cost_estimate_note": "..."}\n'
            "Không tự tính lại điểm số hay lợi nhuận. Nêu rõ bằng chứng, rủi ro và độ không chắc chắn. Tiếng Việt."
            + guard
        )
        manager = app.config["AI_MANAGER"]
        result = intelligence.analyze(manager, conn(), p, "decision", prompt)
        result["facts"] = facts
        # Backend ENFORCES compliance: we never trust the AI's own claim.
        # Three distinct permissions: research / test / promote.
        permissions = {"research": True,
                       "test": gate["passed"],
                       "promote": can_promote}
        result["permissions"] = permissions
        if result.get("ok") and isinstance(result.get("data"), dict):
            rec = str(result["data"].get("recommendation", ""))
            if not can_promote and rec == "nên bán":
                result["data"]["recommendation"] = "cần thử nghiệm" if permissions["test"] else "không nên bán"
                result["data"].setdefault("reasons", []).append(
                    "Đã hạ mức khuyến nghị: sản phẩm chưa vượt Compliance để quảng bá.")
                result["compliance_override"] = True
            if not gate["passed"] and rec not in ("không nên bán",):
                result["data"]["recommendation"] = "không nên bán"
                result["data"].setdefault("reasons", []).append(
                    "Sản phẩm bị chặn: " + ", ".join(gate["reasons"]))
                result["compliance_override"] = True
        if not can_promote:
            result["blocked_reasons"] = gate["reasons"] or ["permission_not_verified"]
        return jsonify(result), (200 if result.get("ok") else 400)

    # ---------- Daily Action Center ----------
    def _build_action_center():
        """Daily operations home. Works with code logic only (no Gemini needed).

        Each task: name, priority, reason, product, est_minutes, deadline,
        done, next_action. Compliance-blocked products never enter test/promote.
        """
        from app.scoring import classify, compliance_gate, promotable, score_product
        c = conn()
        products = db.query(c, "SELECT * FROM products ORDER BY id DESC")
        scored = [(p, score_product(p)) for p in products]
        tasks = []

        states = {r["task_key"]: r for r in db.query(c, "SELECT * FROM action_tasks")}

        def task(key, name, priority, reason, product=None, minutes=15, next_action="", deadline=None,
                 screen=None):
            st = states.get(key)
            status = (st or {}).get("status", "open")
            if status in ("done", "skipped"):
                return
            tasks.append({"task_key": key, "name": name,
                          "priority": (st or {}).get("priority_override") or priority,
                          "reason": reason, "product": product, "est_minutes": minutes,
                          "deadline": (st or {}).get("deadline") or deadline,
                          "status": status, "done": status == "done",
                          "next_action": next_action, "screen": screen})

        for p, s in scored:
            gate = compliance_gate(p)
            missing = [k for k, v in s["components"].items() if v is None]
            if not gate["passed"]:
                # Blocked from promotion, but research tasks are still allowed.
                if missing:
                    task(f"research:{p['id']}", f"Nghiên cứu: {p['name']}", "trung bình",
                         "Bị chặn quảng bá; chỉ thu thập dữ liệu", p["id"], 20,
                         "Bổ sung dữ liệu / xin quyền", screen="product")
                continue
            if missing:
                task(f"research:{p['id']}", f"Nghiên cứu: {p['name']}", "cao" if s["score"] else "trung bình",
                     f"Thiếu dữ liệu: {', '.join(missing[:3])}", p["id"], 20,
                     "Bổ sung dữ liệu sản phẩm (giá, hoa hồng, đánh giá...)", screen="product")
            elif classify(s["score"], s["confidence"], s["components"]) == "test_required":
                task(f"test:{p['id']}", f"Thử nghiệm: {p['name']}", "cao",
                     f"Điểm {s['score']} nhưng cần kiểm chứng", p["id"], 30,
                     "Tạo nội dung thử và đo kết quả", screen="content")
            if s["confidence"] and s["confidence"] >= 0.6 and promotable(p, s) and \
                    classify(s["score"], s["confidence"], s["components"]) == "high_opportunity":
                task(f"promote:{p['id']}", f"Ưu tiên quảng bá: {p['name']}", "cao",
                     "Điểm cao + quyền quảng bá đã xác minh", p["id"], 45,
                     "Tạo chiến lược nội dung", screen="content")

        for row in db.query(c, "SELECT id, title FROM content_drafts WHERE status='draft' ORDER BY id DESC LIMIT 5"):
            task(f"draft:{row['id']}", f"Duyệt kịch bản: {row['title'] or 'draft #' + str(row['id'])}",
                 "trung bình", "Bản nháp chờ duyệt", None, 10, "Mở Content Studio để duyệt",
                 screen="content")
        for row in db.query(c, "SELECT id, title FROM content_items WHERE status='ready' ORDER BY id DESC LIMIT 5"):
            task(f"publish:{row['id']}", f"Đăng video: {row['title'] or row['id']}", "cao",
                 "Video đã sẵn sàng để đăng", None, 15, "Đăng và cập nhật trạng thái published",
                 screen="calendar")
        for row in db.query(c, "SELECT id, title FROM content_items WHERE status='published' ORDER BY id DESC LIMIT 5"):
            task(f"measure:{row['id']}", f"Đo lường: {row['title'] or row['id']}", "trung bình",
                 "Video đã đăng cần nhập số liệu", None, 10, "Nhập views/clicks/orders",
                 screen="performance")
        # Only CURRENTLY-pending commissions (a paid one never re-appears).
        for row in db.query(c, "SELECT commission_id, id FROM commission_ledger l1 WHERE state='pending' "
                               "AND id=(SELECT MAX(id) FROM commission_ledger l2 "
                               "WHERE l2.commission_id=l1.commission_id) LIMIT 5"):
            key = f"reconcile:{row['commission_id'] or row['id']}"
            task(key, f"Đối soát hoa hồng #{row['commission_id'] or row['id']}", "trung bình",
                 "Hoa hồng đang chờ xác nhận", None, 10, "Kiểm tra trạng thái từ nền tảng",
                 screen="finance")

        budget = app.config["AI_MANAGER"].health().get("budget") or {}
        machine = ai_status_dict()
        warnings = []
        if machine["mock_only"]:
            warnings.append("AI: chỉ có mock provider – không phải AI thật (không dùng cho nghiên cứu).")
        elif not machine["live_usable"]:
            warnings.append(f"AI chưa sẵn sàng ({machine['status']}) – dùng chế độ code-first.")
        blocked = [p["name"] for p, s in scored if not compliance_gate(p)["passed"]]
        if blocked:
            warnings.append(f"{len(blocked)} sản phẩm bị chặn bởi compliance gate.")
        if budget.get("request_limit") and budget.get("requests_today", 0) >= budget["request_limit"] * 0.8:
            warnings.append("Đã dùng ≥80% giới hạn request AI hôm nay.")

        pri_rank = {"cao": 0, "trung bình": 1, "thấp": 2}
        tasks.sort(key=lambda t: pri_rank.get(t["priority"], 3))
        return {
            "tasks": tasks,
            "budget": {"cost_known": budget.get("cost_known"),
                       "cost_spent_today": budget.get("cost_spent_today"),
                       "requests_today": budget.get("requests_today"),
                       "request_limit": budget.get("request_limit")},
            "warnings": warnings, "products": len(products),
            "ai_available": machine["live_usable"],
            "ai_status": machine["status"],
        }

    @app.get("/api/action-center")
    def action_center():
        return jsonify(_build_action_center())

    # ---------- AI Business Operator (code facts, optional AI explanation) ----------
    @app.get("/api/operator/daily")
    def operator_daily():
        from app.finance import portfolio_finance
        from app.operator import daily_plan, operator_prompt
        c = conn()
        ac = _build_action_center()
        fin = portfolio_finance(c)
        plan = daily_plan(c, ac["tasks"], fin)
        plan["warnings"] = ac["warnings"]
        manager = app.config["AI_MANAGER"]
        machine = ai_status_dict()
        ai = None
        if request.args.get("ai") == "1" and machine["live_usable"]:
            from app import intelligence
            facts = {"tasks": [t["name"] for t in ac["tasks"][:8]],
                     "accrual_revenue": fin["accrual_revenue"],
                     "profit_before_tax": fin["profit_before_tax"],
                     "profit_per_hour": fin["profit_per_hour"],
                     "verified_commission": fin["commission"]["net_confirmed"],
                     "unreconciled_rows": fin["commission"]["missing_id_rows"]}
            res = intelligence.analyze(manager, c, {}, "operator_daily", operator_prompt(facts))
            ai = res if res.get("ok") else {"error": res.get("error"), "error_class": res.get("error_class")}
        plan["ai"] = ai
        plan["ai_available"] = machine["live_usable"]
        plan["ai_status"] = machine["status"]
        return jsonify(plan)

    @app.get("/api/operator/weekly")
    def operator_weekly():
        from app.operator import weekly_review
        from app.timeutil import resolve_period
        period = request.args.get("period", "week")
        try:
            since, until = resolve_period(period)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        rep = weekly_review(conn(), since, until)
        from app.timeutil import previous_window
        prev = previous_window(period)
        rep["previous"] = weekly_review(conn(), prev[0], prev[1]) if prev else None
        rep["ai_available"] = ai_status_dict()["live_usable"]
        rep["ai_status"] = ai_status_dict()["status"]
        return jsonify(rep)

    @app.post("/api/action-center/tasks/<task_key>")
    def update_task(task_key):
        """Persist task state: done / snoozed / skipped / open, priority, deadline."""
        data = request.get_json(silent=True) or {}
        status = data.get("status")
        priority = data.get("priority_override")
        deadline = data.get("deadline")
        if status is not None and status not in ("open", "done", "snoozed", "skipped"):
            return jsonify(error="invalid status"), 400
        if priority is not None and priority not in ("cao", "trung bình", "thấp"):
            return jsonify(error="invalid priority"), 400
        prev = db.query(conn(), "SELECT * FROM action_tasks WHERE task_key=?", (task_key,))
        row = prev[0] if prev else {}
        db.execute(conn(), """INSERT INTO action_tasks (task_key, status, priority_override, deadline, updated_at)
            VALUES (?,?,?,?,?) ON CONFLICT(task_key) DO UPDATE SET status=excluded.status,
            priority_override=excluded.priority_override, deadline=excluded.deadline,
            updated_at=excluded.updated_at""",
            (task_key, status if status is not None else row.get("status", "open"),
             priority if priority is not None else row.get("priority_override"),
             deadline if deadline is not None else row.get("deadline"), _now()))
        return jsonify(ok=True, task_key=task_key)

    # ---------- operator decisions (Phase 8: decision -> measurement loop) ----------
    DECISION_STATUSES = ("open", "in_progress", "done", "dropped")

    @app.get("/api/operator/decisions")
    def list_decisions():
        status = request.args.get("status")
        q = "SELECT * FROM operator_decisions"
        params: tuple = ()
        if status:
            if status not in DECISION_STATUSES:
                return jsonify(error=f"status phải là một trong {list(DECISION_STATUSES)}"), 400
            q += " WHERE status=?"
            params = (status,)
        q += " ORDER BY id DESC LIMIT 200"
        return jsonify(db.query(conn(), q, params))

    @app.post("/api/operator/decisions")
    def create_decision():
        data = request.get_json(silent=True) or {}
        action = str(data.get("action") or "").strip()
        if not action or len(action) > 500:
            return jsonify(error="action bắt buộc (tối đa 500 ký tự)"), 400
        import json as _j
        source = data.get("source") or "user"
        if source not in ("operator", "user"):
            return jsonify(error="source phải là operator|user"), 400
        status = data.get("status") or "open"
        if status not in DECISION_STATUSES:
            return jsonify(error=f"status phải là một trong {list(DECISION_STATUSES)}"), 400
        evidence = data.get("evidence")
        ev_json = _j.dumps(evidence, ensure_ascii=False) if evidence is not None else None
        did = db.execute(conn(), """INSERT INTO operator_decisions (action, reason, evidence_json,
            confidence, expected_impact, risk, next_step, stop_criteria, source, status, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (action, data.get("reason"), ev_json, data.get("confidence"),
             data.get("expected_impact"), data.get("risk"), data.get("next_step"),
             data.get("stop_criteria"), source, status, _now()))
        return jsonify(id=did), 201

    @app.patch("/api/operator/decisions/<int:did>")
    def update_decision(did):
        data = request.get_json(silent=True) or {}
        rows = db.query(conn(), "SELECT * FROM operator_decisions WHERE id=?", (did,))
        if not rows:
            return jsonify(error="not found"), 404
        sets, params = [], []
        if "status" in data:
            if data["status"] not in DECISION_STATUSES:
                return jsonify(error=f"status phải là một trong {list(DECISION_STATUSES)}"), 400
            sets.append("status=?")
            params.append(data["status"])
        if "measured_result" in data:
            if not str(data["measured_result"]).strip():
                return jsonify(error="measured_result không được rỗng"), 400
            sets.append("measured_result=?, measured_at=?")
            params += [data["measured_result"], _now()]
        if not sets:
            return jsonify(error="không có trường hợp lệ (status|measured_result)"), 400
        params.append(did)
        db.execute(conn(), f"UPDATE operator_decisions SET {', '.join(sets)} WHERE id=?", tuple(params))
        return jsonify(db.query(conn(), "SELECT * FROM operator_decisions WHERE id=?", (did,))[0])

    @app.get("/api/operator/decisions/review")
    def decision_review():
        """Closed loop: decisions marked done but never measured are flagged."""
        rows = db.query(conn(), "SELECT * FROM operator_decisions ORDER BY id DESC LIMIT 200")
        done_unmeasured = [r for r in rows if r["status"] == "done" and not r["measured_result"]]
        stale_open = [r for r in rows if r["status"] in ("open", "in_progress") and r["created_at"]]
        return jsonify(total=len(rows), done_unmeasured=done_unmeasured, open_or_in_progress=stale_open,
                       measured=sum(1 for r in rows if r["measured_result"]))

    return app
