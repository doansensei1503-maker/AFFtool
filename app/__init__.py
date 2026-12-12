"""Flask application factory and REST API."""
from __future__ import annotations

import os
import secrets
import json
from datetime import datetime, timezone

from flask import Flask, g, has_app_context, jsonify, request, send_from_directory

from app import db
from app.ai import secrets as ai_secrets
from app.ai.manager import UsageStore, build_manager_from_env
from app.importer import export_csv, import_csv
from app.profit import break_even_point, commission_totals, metrics
from app.scoring import classify, compliance_gate, score_product

PUBLIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")

AI_SETTING_KEYS = ("base_url", "model", "protocol", "max_tokens", "daily_cost_budget",
                   "daily_request_limit", "timeout", "default_provider", "auth_mode")
AI_SETTING_DEFAULTS = {
    "base_url": "https://1gw.gwai.cloud",
    "model": "gemini-4-carbon",
    "protocol": "anthropic",
    "max_tokens": "1200",
    "daily_cost_budget": "1.0",
    "daily_request_limit": "200",
    "timeout": "90",
    "default_provider": "",
    "auth_mode": "auth_token",
}
KNOWN_MODELS = ("gemini-4-carbon", "gemini-4-argon", "gemini-3.8-flash")
AI_ALLOWED_HOSTS = {"1gw.gwai.cloud", "gwai.cloud", "127.0.0.1", "localhost"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


__version__ = "0.7.0"


def create_app(config: dict | None = None) -> Flask:
    config = config or {}
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # cap request bodies (CSV imports etc.)
    db_path = config.get("DB_PATH") or os.environ.get("DB_PATH") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "affiliate.db")
    app.config["DB_PATH"] = db_path
    app.config["EXTENSION_TOKEN"] = config.get("EXTENSION_TOKEN") or os.environ.get("EXTENSION_TOKEN", "")
    db.init_db(db_path)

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

    def ai_settings() -> dict:
        return {k: get_setting(f"ai_{k}", AI_SETTING_DEFAULTS[k]) for k in AI_SETTING_KEYS}

    def rebuild_ai() -> None:
        s = ai_settings()
        app.config["AI_MANAGER"] = build_manager_from_env(
            api_key=ai_secrets.load_api_key(secret_path()),
            usage_store=UsageStore(conn),
            settings=s,
        )

    if "AI_MANAGER" not in config:
        rebuild_ai()
    else:
        app.config["AI_MANAGER"] = config["AI_MANAGER"]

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
                # CSRF: JSON-only bodies; a cross-site form cannot send JSON
                # without CORS preflight, which we never grant.
                if request.get_data() and not request.is_json and \
                        not request.path.endswith("/import"):
                    return jsonify(error="unsupported media type"), 415
                if origin and origin.startswith("chrome-extension://"):
                    token = request.headers.get("X-Extension-Token", "")
                    expected = app.config["EXTENSION_TOKEN"]
                    if request.path != "/api/extension/pair" and \
                            not (expected and secrets.compare_digest(token, expected)):
                        return jsonify(error="unauthorized"), 401
        return None

    # ---------- static ----------
    @app.get("/")
    def index():
        return send_from_directory(PUBLIC_DIR, "index.html")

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
            c.execute("CREATE TEMP TABLE IF NOT EXISTS _health_probe (x INTEGER)")
            c.execute("INSERT INTO _health_probe VALUES (1)")
            c.execute("DROP TABLE _health_probe")
        except Exception:  # noqa: BLE001
            db_ok, db_writable = False, False
        manager = app.config["AI_MANAGER"]
        h = manager.health()
        return jsonify(status="ok" if db_ok else "degraded", version=_v, time=_now(),
                       database={"status": "ok" if db_ok else "error",
                                 "writable": bool(db_writable),
                                 "path": os.path.basename(app.config["DB_PATH"])},
                       ai={"providers": [p.get("provider") for p in h.get("providers", [])],
                           "active": app.config.get("AI_ACTIVE_PROVIDER"),
                           "mock_only": all(p.get("provider") == "mock" for p in h.get("providers", []))
                           if h.get("providers") else True},
                       extension={"pairing_token_configured": bool(app.config.get("EXTENSION_TOKEN"))},
                       runtime={"platform": os.name, "pid": os.getpid()})

    # ---------- products ----------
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

    @app.get("/api/products")
    def list_products():
        rows = db.query(conn(), "SELECT * FROM products ORDER BY id DESC")
        return jsonify([_enrich(r) for r in rows])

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
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (product_id,)) if product_id else []
        product = _enrich(rows[0]) if rows else {}
        prompt = (
            "Bạn là chuyên gia nghiên cứu thị trường affiliate cho thương hiệu Món Đáng Mua.\n"
            f"Câu hỏi: {question}\n"
            f"Dữ liệu sản phẩm: {product}\n"
            "Chỉ kết luận dựa trên dữ liệu có sẵn. Không bịa số liệu. Trả lời bằng tiếng Việt ngắn gọn.")
        manager = app.config["AI_MANAGER"]
        prefer = data.get("provider") or None
        max_tokens = int(data.get("max_tokens") or ai_settings()["max_tokens"])
        result = manager.complete(prompt, prefer=prefer, max_tokens=max_tokens)
        payload = {"ok": result.ok, "text": result.text, "provider": result.provider,
                   "model": result.model, "cached": result.cached, "mock": result.mock,
                   "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                   "cost": result.cost, "cost_known": result.cost is not None,
                   "latency_ms": result.latency_ms}
        if not result.ok:
            payload["error"] = result.error
            payload["error_class"] = result.error_class
        return jsonify(payload)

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

    @app.get("/api/ai/status")
    def ai_status():
        manager = app.config["AI_MANAGER"]
        status = manager.health()
        status["key_configured"] = ai_secrets.has_api_key(secret_path())
        status["key_hint"] = ai_secrets.mask(ai_secrets.load_api_key(secret_path()))
        status["settings"] = {k: v for k, v in ai_settings().items()}
        status["ai_active"] = bool(status["key_configured"]
                                   and status["settings"].get("default_provider") == "genzshop")
        status["last_check"] = get_setting("ai_last_check", "")
        status["last_check_ok"] = get_setting("ai_last_check_ok", "") == "1"
        # Explicit connection state machine (Directive 008).
        if not status["key_configured"]:
            state = "NOT_CONFIGURED"
        elif status["ai_active"] and status["last_check_ok"]:
            state = "VERIFIED"
        elif status["ai_active"]:
            state = "CONFIGURED"
        elif get_setting("ai_last_check_error_class", "") == "auth":
            state = "AUTH_ERROR"
        elif get_setting("ai_last_check_error_class", "") == "rate_limit":
            state = "RATE_LIMITED"
        elif get_setting("ai_last_check_error_class", "") == "not_found":
            state = "MODEL_ERROR"
        elif get_setting("ai_last_check_error_class", "") == "server":
            state = "GATEWAY_ERROR"
        else:
            state = "CONFIGURED"
        status["state"] = state
        status["last_error"] = get_setting("ai_last_check_error", "")
        return jsonify(status)

    @app.post("/api/ai/activate")
    def ai_activate():
        """One-click activation: validate -> minimal real request -> store.

        The existing working configuration is never overwritten on failure.
        """
        data = request.get_json(silent=True) or {}
        key = str(data.get("api_key") or "").strip()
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
        # Budget check BEFORE the (billable) probe request.
        usage_store = app.config["AI_MANAGER"].usage_store
        if usage_store and usage_store.requests_today() >= int(ai_settings()["daily_request_limit"]):
            return jsonify(ok=False, error="Đã đạt giới hạn request hôm nay",
                           error_class="budget"), 429

        # Minimal real request with the candidate config (never mock).
        from app.ai.manager import GenzShopProvider
        probe = GenzShopProvider(base_url=base_url, model=model, api_key=key,
                                 protocol=protocol, auth_mode=auth_mode,
                                 timeout=float(ai_settings()["timeout"]))
        result = probe.complete("Reply exactly: AFFTOOL_GEMINI_CONNECTED", max_tokens=16)

        if not result.ok or result.mock:
            try:
                conn().execute("""INSERT INTO ai_usage (day, provider, model, input_tokens,
                    output_tokens, estimated_cost, ok, error) VALUES (?,?,?,?,?,?,?,?)""",
                    (_now()[:10], "genzshop", model, 0, 0, -1.0, 0,
                     f"activate:{result.error_class}:{result.error}"[:300]))
                conn().commit()
            except Exception:  # noqa: BLE001
                pass
            set_setting("ai_last_check", _now())
            set_setting("ai_last_check_ok", "0")
            set_setting("ai_last_check_error_class", result.error_class or "")
            set_setting("ai_last_check_error", (result.error or "")[:300])
            return jsonify(ok=False, error=result.error or "Kết nối thất bại",
                           error_class=result.error_class, status=result.status), 400

        # Success: record the probe cost first (all billable requests tracked),
        # then persist key + config atomically, then switch default provider.
        app.config["AI_MANAGER"].usage_store.record_external(
            "genzshop", result.model or model, result.input_tokens, result.output_tokens,
            None, True, "activation probe")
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
        set_setting("ai_last_check", _now())
        set_setting("ai_last_check_ok", "1")
        set_setting("ai_last_check_error_class", "")
        set_setting("ai_last_check_error", "")
        rebuild_ai()
        app.logger.info("Gemini AI activated (key storage: %s)", backend)
        return jsonify(ok=True, provider="genzshop", model=model, latency_ms=result.latency_ms,
                       message="Gemini AI đã được kích hoạt thành công")

    @app.get("/api/ai/models")
    def ai_models():
        """Query the gateway's /v1/models when supported. Read-only, no key echoed."""
        key = ai_secrets.load_api_key(secret_path())
        if not key:
            return jsonify(ok=False, error="Chưa có API key", models=[]), 400
        from app.ai.manager import _opener
        import urllib.error
        import urllib.request
        settings = ai_settings()
        # Same allowlist + HTTPS rule as activation: never send the key elsewhere.
        from urllib.parse import urlparse
        parsed = urlparse(settings["base_url"])
        if parsed.hostname not in AI_ALLOWED_HOSTS or parsed.scheme != "https":
            return jsonify(ok=False, error="Gateway chưa được phê duyệt", models=[]), 400
        url = settings["base_url"].rstrip("/") + "/v1/models"
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {key}", "anthropic-version": "2023-06-01",
            "User-Agent": "afftool/0.3"})
        try:
            with _opener.open(req, timeout=15) as resp:
                data = json.loads(resp.read(64_000).decode(errors="replace"))
            items = data.get("data") if isinstance(data, dict) else None
            models = [m.get("id") for m in items or [] if isinstance(m, dict) and m.get("id")]
            return jsonify(ok=True, models=models)
        except urllib.error.HTTPError as exc:
            return jsonify(ok=False, error=f"HTTP {exc.code}", models=[]), 200
        except Exception as exc:  # noqa: BLE001
            return jsonify(ok=False, error=str(exc)[:150], models=[]), 200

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
        """Minimal connection test - only when the user explicitly clicks."""
        manager = app.config["AI_MANAGER"]
        # No cache and no fallback for verification: a fresh real call each time.
        result = manager.complete("Reply exactly: AFFTOOL_CONNECTED", prefer="genzshop",
                                  max_tokens=16, use_cache=False, allow_fallback=False)
        set_setting("ai_last_check", _now())
        set_setting("ai_last_check_ok", "1" if result.ok and not result.mock else "0")
        return jsonify({"ok": result.ok, "provider": result.provider, "model": result.model,
                        "error": result.error, "error_class": result.error_class,
                        "latency_ms": result.latency_ms, "mock": result.mock})

    # ---------- Dashboard ----------
    @app.get("/api/dashboard")
    def dashboard():
        from app.finance import period_bounds, portfolio_finance
        period = request.args.get("period", "all")
        since, until = period_bounds(period)
        c = conn()
        total = db.query(c, "SELECT COUNT(*) AS n FROM products")[0]["n"]
        by_platform = db.query(c, "SELECT COALESCE(platform,'?') AS platform, COUNT(*) AS n FROM products GROUP BY platform")
        exps = db.query(c, "SELECT COUNT(*) AS n, COALESCE(SUM(clicks),0) AS clicks, COALESCE(SUM(orders),0) AS orders FROM experiments")[0]
        fin = portfolio_finance(c, since, until)
        # Command Center stage counts - real status columns, never invented
        st = db.query(c, "SELECT data_status AS s, COUNT(*) AS n FROM products GROUP BY data_status")
        content_st = db.query(c, "SELECT status, COUNT(*) AS n FROM content_items GROUP BY status")
        perf = db.query(c, """SELECT COUNT(DISTINCT p.content_item_id) AS tracked,
                                      COALESCE(SUM(p.views),0) AS views, COALESCE(SUM(p.clicks),0) AS clicks
                               FROM content_performance p
                               JOIN (SELECT content_item_id, MAX(id) AS mid FROM content_performance
                                     GROUP BY content_item_id) latest ON p.id = latest.mid""")[0]
        views_by_item = db.query(c, """SELECT p.content_item_id, p.views FROM content_performance p
                                       JOIN (SELECT content_item_id, MAX(id) AS mid FROM content_performance
                                             GROUP BY content_item_id) latest ON p.id = latest.mid""")
        good = [r for r in views_by_item if (r["views"] or 0) >= 1000]
        return jsonify(period=period, since=since, until=until, products=total, by_platform=by_platform,
                       data_status={r["s"]: r["n"] for r in st},
                       content_status={r["status"]: r["n"] for r in content_st},
                       experiments=exps,
                       ai_calls=db.query(c, "SELECT COUNT(*) AS n FROM ai_usage")[0]["n"],
                       campaigns=db.query(c, "SELECT COUNT(*) AS n FROM campaigns")[0]["n"],
                       campaigns_active=db.query(c, "SELECT COUNT(*) AS n FROM campaigns "
                                                    "WHERE status='active'")[0]["n"],
                       published_videos=db.query(c, "SELECT COUNT(*) AS n FROM content_items "
                                                     "WHERE status='published'")[0]["n"],
                       performance={"tracked_videos": perf["tracked"], "views": perf["views"],
                                    "clicks": perf["clicks"], "good_videos": len(good),
                                    "good_threshold_views": 1000},
                       finance={"confirmed_commission": fin["commission"]["net_confirmed"],
                                "pending_commission": fin["commission"]["forecast_total"],
                                "unreconciled_commission": fin["commission"]["unreconciled_amount"],
                                "unreconciled_rows": fin["commission"]["missing_id_rows"],
                                "costs_total": fin["costs"]["total"],
                                "profit_before_tax": fin["profit_before_tax"],
                                "hours_logged": fin["hours_logged"],
                                "profit_per_hour": fin["profit_per_hour"],
                                "warnings": fin["warnings"]})

    # ---------- extension pairing ----------
    PAIR_KEY = "extension_pairing_token"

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

    @app.post("/api/extension/pair")
    def pair_extension():
        # Pairing is only allowed from the extension's own origin.
        origin = request.headers.get("Origin", "")
        if not origin.startswith("chrome-extension://"):
            return jsonify(error="pairing allowed only from chrome extension"), 403
        return jsonify(token=_pairing_token())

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
            row["last_updated"] = _now()
            sets = ", ".join(f"{k}=?" for k in row)
            db.execute(c, f"UPDATE products SET {sets} WHERE id=?", [*row.values(), pid])
            return jsonify(id=pid, created=False), 200
        cols = list(row.keys())
        placeholders = ", ".join("?" for _ in cols)
        pid = db.execute(c, f"INSERT INTO products ({', '.join(cols)}) VALUES ({placeholders})",
                         [row[c] for c in cols])
        return jsonify(id=pid, created=True), 201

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
            s = score_product(p)
            gate = compliance_gate(p)
            out.append({**p, "opportunity_score": s["score"], "confidence": s["confidence"],
                        "completeness": s["completeness"], "reliability": s["reliability"],
                        "class": classify(s["score"], s["confidence"], s["components"]),
                        "compliance": gate, "promotable": promotable(p, s),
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
            row["last_updated"] = _now()
            sets = ", ".join(f"{k}=?" for k in row)
            db.execute(c, f"UPDATE products SET {sets} WHERE id=?", [*row.values(), pid])
            return jsonify(id=pid, created=False), 200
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
        cid = db.execute(conn(), """INSERT INTO content_items (campaign_id, product_id, draft_id, platform,
            title, hook, script, cta, video_id, status, publish_date, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (data.get("campaign_id"), data.get("product_id"), data.get("draft_id"),
             data.get("platform"), data.get("title"), data.get("hook"), data.get("script"),
             data.get("cta"), data.get("video_id"), data.get("status", "idea"),
             data.get("publish_date"), _now(), _now()))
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
            if data.get(k) not in (None, ""):
                fields[k] = data[k]
        if not fields:
            return jsonify(error="no fields"), 400
        fields["updated_at"] = _now()
        sets = ", ".join(f"{k}=?" for k in fields)
        db.execute(conn(), f"UPDATE content_items SET {sets} WHERE id=?", [*fields.values(), cid])
        rows = db.query(conn(), "SELECT * FROM content_items WHERE id=?", (cid,))
        return jsonify(rows[0]) if rows else (jsonify(error="not found"), 404)

    @app.get("/api/content-items")
    def list_content_items():
        args = request.args
        sql, params = "SELECT * FROM content_items WHERE 1=1", []
        if args.get("status"):
            sql += " AND status=?"
            params.append(args["status"])
        if args.get("platform"):
            sql += " AND platform=?"
            params.append(args["platform"])
        return jsonify(db.query(conn(), sql + " ORDER BY id DESC", params))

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
    @app.post("/api/content-items/<int:cid>/performance")
    def add_performance(cid):
        """New snapshot row. Fields NOT sent inherit the latest snapshot;
        an explicit 0 is stored as 0; null/"" means 'unknown' and inherits
        too (we never turn missing data into a real 0)."""
        data = request.get_json(silent=True) or {}
        from app.validation import InvalidNumber, parse_count, parse_money
        # cost_muse is a LEGACY column (Directive 014): its historical values
        # were migrated into cost_production. It is no longer a business bucket.
        money = {"commission", "cost_gemini", "cost_muse", "cost_production"}
        counts = {"views", "impressions", "likes", "comments", "shares", "saves", "clicks",
                  "orders", "confirmed_orders", "cancelled_orders"}
        cols = ("views impressions avg_watch_time completion_rate likes comments shares saves "
                "clicks orders confirmed_orders cancelled_orders commission cost_gemini cost_muse "
                "cost_production hours_spent").split()
        if not db.query(conn(), "SELECT id FROM content_items WHERE id=?", (cid,)):
            return jsonify(error="content item not found"), 404
        prev = db.query(conn(), "SELECT * FROM content_performance WHERE content_item_id=? "
                                "ORDER BY id DESC LIMIT 1", (cid,))
        prev = prev[0] if prev else {}
        values, sent = [], {}
        try:
            for c in cols:
                if c in data and data[c] is not None and data[c] != "":
                    raw = data[c]
                    if c in money:
                        v = parse_money(raw, c)
                    elif c in counts:
                        v = parse_count(raw, c)
                    else:
                        v = parse_money(raw, c)  # rates, watch time, hours
                    sent[c] = v
                else:
                    # inherit the previous snapshot; first snapshot -> NULL (unknown)
                    v = prev.get(c) if prev else None
                values.append(v)
        except InvalidNumber as exc:
            return jsonify(error=str(exc)), 400
        per_id = db.execute(conn(), f"""INSERT INTO content_performance (content_item_id, recorded_at,
            {', '.join(cols)}) VALUES (?,?,{', '.join('?' for _ in cols)})""",
            (cid, _now(), *values))
        return jsonify(id=per_id, inherited=[c for c in cols if c not in sent]), 201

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
               "data_source": "performance_snapshot", "ai_available":
               bool(app.config["AI_MANAGER"].health().get("providers"))}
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

    @app.post("/api/products/<int:pid>/costs")
    def add_cost(pid):
        data = request.get_json(silent=True) or {}
        from app.profit import COST_BUCKETS
        bucket = data.get("bucket")
        if bucket not in COST_BUCKETS:
            return jsonify(error=f"bucket must be one of {COST_BUCKETS}"), 400
        from app.validation import InvalidNumber, parse_money
        try:
            amount = parse_money(data.get("amount"), "amount")
        except InvalidNumber as exc:
            return jsonify(error=str(exc)), 400
        cid = db.execute(conn(), """INSERT INTO cost_entries (product_id, campaign_id, bucket, amount,
            recorded_at, note) VALUES (?,?,?,?,?,?)""",
            (pid, data.get("campaign_id"), bucket, amount, _now(), data.get("note")))
        return jsonify(id=cid), 201

    @app.get("/api/products/<int:pid>/costs")
    def list_costs(pid):
        args = request.args
        sql, params = "SELECT * FROM cost_entries WHERE product_id=?", [pid]
        if args.get("bucket"):
            sql += " AND bucket=?"
            params.append(args["bucket"])
        if args.get("since"):
            sql += " AND recorded_at>=?"
            params.append(args["since"])
        return jsonify(db.query(conn(), sql + " ORDER BY id DESC", params))

    @app.patch("/api/costs/<int:cid>")
    def update_cost(cid):
        import json as _json
        from app.profit import COST_BUCKETS
        from app.validation import InvalidNumber, parse_money
        rows = db.query(conn(), "SELECT * FROM cost_entries WHERE id=?", (cid,))
        if not rows:
            return jsonify(error="not found"), 404
        before = rows[0]
        data = request.get_json(silent=True) or {}
        fields = {}
        if data.get("bucket") is not None:
            if data["bucket"] not in COST_BUCKETS:
                return jsonify(error=f"bucket must be one of {COST_BUCKETS}"), 400
            fields["bucket"] = data["bucket"]
        if data.get("amount") is not None:
            try:
                fields["amount"] = parse_money(data["amount"], "amount")
            except InvalidNumber as exc:
                return jsonify(error=str(exc)), 400
        if data.get("note") is not None:
            if not isinstance(data["note"], str) or len(data["note"]) > 1000:
                return jsonify(error="note must be a string (max 1000 chars)"), 400
            fields["note"] = data["note"]
        if not fields:
            return jsonify(error="no fields"), 400
        sets = ", ".join(f"{k}=?" for k in fields)
        db.execute(conn(), f"UPDATE cost_entries SET {sets} WHERE id=?", [*fields.values(), cid])
        after = db.query(conn(), "SELECT * FROM cost_entries WHERE id=?", (cid,))[0]
        db.execute(conn(), """INSERT INTO cost_audit (cost_id, action, before_json, after_json, recorded_at)
            VALUES (?,?,?,?,?)""", (cid, "update", _json.dumps(before), _json.dumps(after), _now()))
        return jsonify(after)

    @app.get("/api/costs/<int:cid>/audit")
    def cost_audit(cid):
        return jsonify(db.query(conn(), "SELECT * FROM cost_audit WHERE cost_id=? ORDER BY id", (cid,)))

    @app.delete("/api/costs/<int:cid>")
    def delete_cost(cid):
        import json as _json
        rows = db.query(conn(), "SELECT * FROM cost_entries WHERE id=?", (cid,))
        if not rows:
            return jsonify(error="not found"), 404
        before = rows[0]
        c = conn()
        try:
            with c:  # atomic: the audit row and the delete succeed or fail together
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
               "ai_available": bool(app.config["AI_MANAGER"].health().get("providers"))}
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
             data.get("activity_type"), s.isoformat(timespec="seconds"), e.isoformat(timespec="seconds"),
             minutes, data.get("notes"), _now()))
        return jsonify(id=wid, duration_minutes=minutes), 201

    @app.get("/api/work-sessions")
    def list_work_sessions():
        from app.finance import period_bounds
        since, until = period_bounds(request.args.get("period", "all"))
        sql, params = "SELECT * FROM work_sessions WHERE 1=1", []
        if since:
            sql += " AND started_at>=?"
            params.append(since)
        if until:
            sql += " AND started_at<?"
            params.append(until)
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
        """CSV export: per-product (default), per-campaign or summary."""
        import csv as _csv
        import io
        from app.finance import campaign_finance, portfolio_finance, product_finance
        kind = request.args.get("kind", "products")
        if kind not in ("products", "campaigns", "summary"):
            return jsonify(error="kind must be products, campaigns or summary"), 400
        buf = io.StringIO()
        w = _csv.writer(buf)
        c = conn()
        if kind == "campaigns":
            cf = campaign_finance(c)
            w.writerow(["row", "campaign_id", "name", "status", "product_id", "affiliate_link_id",
                        "verified_commission", "pending_commission", "unreconciled_commission",
                        "costs", "profit_before_tax"])
            for camp in cf["campaigns"]:
                t = camp["commission"]
                w.writerow(["campaign", camp["id"], _csv_safe(camp["name"]), camp["status"],
                            camp["product_id"], camp["affiliate_link_id"], t["net_confirmed"],
                            t["forecast_total"], t["unreconciled_amount"], camp["costs"],
                            camp["profit_before_tax"]])
            u = cf["unallocated"]
            w.writerow(["unallocated", "", "Chưa gán chiến dịch", "", "", "",
                        u["commission"]["net_confirmed"], u["commission"]["forecast_total"],
                        u["commission"]["unreconciled_amount"], u["costs"],
                        u["profit_before_tax"]])
        elif kind == "summary":
            f = portfolio_finance(c)
            w.writerow(["metric", "value"])
            for k, v in (("verified_commission", f["commission"]["net_confirmed"]),
                         ("pending_commission", f["commission"]["forecast_total"]),
                         ("unreconciled_commission", f["commission"]["unreconciled_amount"]),
                         ("missing_id_rows", f["commission"]["missing_id_rows"]),
                         ("refunded", f["commission"]["refunded"]),
                         ("cancelled", f["commission"]["cancelled"]),
                         ("costs_total", f["costs"]["total"]),
                         ("profit_before_tax", f["profit_before_tax"])):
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
        warnings = []
        if not app.config["AI_MANAGER"].health().get("providers"):
            warnings.append("AI chưa cấu hình.")
        ai_ok = app.config.get("AI_LAST_OK")
        if ai_ok is False:
            warnings.append("Gemini API đang lỗi – một số tác vụ AI tạm không dùng được.")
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
            "ai_available": bool(app.config["AI_MANAGER"].health().get("providers")),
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
        ai = None
        if request.args.get("ai") == "1" and manager.health().get("providers"):
            from app import intelligence
            facts = {"tasks": [t["name"] for t in ac["tasks"][:8]],
                     "profit_before_tax": fin["profit_before_tax"],
                     "profit_per_hour": fin["profit_per_hour"],
                     "verified_commission": fin["commission"]["net_confirmed"],
                     "unreconciled_rows": fin["commission"]["missing_id_rows"]}
            res = intelligence.analyze(manager, c, {}, "operator_daily", operator_prompt(facts))
            ai = res if res.get("ok") else {"error": res.get("error"), "error_class": res.get("error_class")}
        plan["ai"] = ai
        plan["ai_available"] = bool(manager.health().get("providers"))
        return jsonify(plan)

    @app.get("/api/operator/weekly")
    def operator_weekly():
        from app.finance import period_bounds
        from app.operator import weekly_review
        period = request.args.get("period", "week")
        since, until = period_bounds(period)
        rep = weekly_review(conn(), since, until)
        rep["ai_available"] = bool(app.config["AI_MANAGER"].health().get("providers"))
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

    return app
