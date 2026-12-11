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


def create_app(config: dict | None = None) -> Flask:
    config = config or {}
    app = Flask(__name__, static_folder=None)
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
        return jsonify(status="ok", version="0.1.0", time=_now())

    # ---------- products ----------
    def _enrich(p: dict) -> dict:
        scored = score_product(p)
        p["opportunity_score"] = scored["score"]
        p["confidence"] = scored["confidence"]
        p["components"] = scored["components"]
        p["classification"] = classify(scored["score"], scored["confidence"])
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
        eid = db.execute(conn(), """INSERT INTO experiments
            (product_id, name, channel, content_angle, clicks, orders, commission_earned,
             hours_spent, status, started_at, notes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (
            data.get("product_id"), data["name"], data.get("channel"),
            data.get("content_angle"), int(data.get("clicks", 0)), int(data.get("orders", 0)),
            float(data.get("commission_earned", 0)), float(data.get("hours_spent", 0)),
            data.get("status", "running"), _now(), data.get("notes")))
        return jsonify(id=eid), 201

    @app.post("/api/experiments/<int:eid>/metrics")
    def experiment_metrics(eid):
        rows = db.query(conn(), "SELECT * FROM experiments WHERE id=?", (eid,))
        if not rows:
            return jsonify(error="not found"), 404
        e = rows[0]
        ledger = db.query(conn(), "SELECT state, amount FROM commission_ledger WHERE experiment_id=?",
                          (eid,))
        totals = commission_totals(ledger)
        confirmed = totals["confirmed_total"]  # counted once, only confirmed+paid
        pending = totals["pending"] + totals["forecast"]
        result = metrics(e["clicks"], e["orders"], confirmed, pending,
                         hours=e["hours_spent"],
                         spend=request.args.get("spend", type=float, default=0.0),
                         impressions=request.args.get("impressions", type=int, default=0))
        result["commission_totals"] = totals
        result["break_even_orders"] = break_even_point(
            request.args.get("fixed_cost", type=float, default=0.0),
            (confirmed / e["orders"]) if e["orders"] else 0.0)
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
        data = request.get_json(silent=True) or {}
        connection_changed = False
        if "api_key" in data and data["api_key"]:
            try:
                backend = ai_secrets.save_api_key(str(data["api_key"]).strip(), secret_path(),
                                                  allow_plaintext=bool(app.config.get("TESTING")))
            except OSError as exc:
                return jsonify(ok=False, error=f"secure storage unavailable: {exc}"), 500
            app.logger.info("API key stored using %s", backend)
            connection_changed = True
        if "base_url" in data and data["base_url"]:
            from urllib.parse import urlparse
            parsed = urlparse(str(data["base_url"]).strip())
            if parsed.hostname not in AI_ALLOWED_HOSTS or parsed.scheme != "https":
                return jsonify(ok=False, error="Gateway chưa được phê duyệt"), 400
        for key in AI_SETTING_KEYS:
            if key in data and data[key] is not None and str(data[key]).strip() != "":
                if str(data[key]).strip() != get_setting(f"ai_{key}", AI_SETTING_DEFAULTS.get(key, "")):
                    connection_changed = True
                set_setting(f"ai_{key}", str(data[key]).strip())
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

    # ---------- dashboard ----------
    @app.get("/api/dashboard")
    def dashboard():
        c = conn()
        total = db.query(c, "SELECT COUNT(*) AS n FROM products")[0]["n"]
        by_platform = db.query(c, "SELECT COALESCE(platform,'?') AS platform, COUNT(*) AS n FROM products GROUP BY platform")
        exps = db.query(c, "SELECT COUNT(*) AS n, COALESCE(SUM(clicks),0) AS clicks, COALESCE(SUM(orders),0) AS orders FROM experiments")[0]
        return jsonify(products=total, by_platform=by_platform, experiments=exps,
                       ai_calls=db.query(c, "SELECT COUNT(*) AS n FROM ai_usage")[0]["n"])

    # ---------- extension pairing ----------
    @app.post("/api/extension/pair")
    def pair_extension():
        # Pairing is only allowed from the extension's own origin.
        origin = request.headers.get("Origin", "")
        if not origin.startswith("chrome-extension://"):
            return jsonify(error="pairing allowed only from chrome extension"), 403
        token = app.config["EXTENSION_TOKEN"]
        if not token:
            token = secrets.token_urlsafe(24)
            app.config["EXTENSION_TOKEN"] = token
        return jsonify(token=token)

    @app.post("/api/extension/capture")
    def extension_capture():
        token = request.headers.get("X-Extension-Token", "")
        expected = app.config["EXTENSION_TOKEN"]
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
        cols = list(row.keys())
        placeholders = ", ".join("?" for _ in cols)
        pid = db.execute(conn(), f"INSERT INTO products ({', '.join(cols)}) VALUES ({placeholders})",
                        [row[c] for c in cols])
        return jsonify(id=pid), 201

    # ---------- Product Hunter ----------
    @app.get("/api/hunter")
    def hunter():
        """Ranked opportunity list with verification status and risk flags."""
        from app.scoring import classify, compliance_gate, score_product
        c = conn()
        rows = db.query(c, "SELECT * FROM products ORDER BY id DESC")
        out = []
        for p in rows:
            s = score_product(p)
            gate = compliance_gate(p)
            out.append({**p, "opportunity_score": s["score"], "confidence": s["confidence"],
                        "class": classify(s["score"], s["confidence"]),
                        "compliance": gate, "score_components": s["components"]})
        out.sort(key=lambda x: (x["opportunity_score"] or -1), reverse=True)
        return jsonify(out)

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

    @app.post("/api/products/<int:pid>/muse")
    def muse_analysis(pid):
        from app.intelligence import muse_prompt
        return _run_analysis(pid, "muse", muse_prompt)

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

    # ---------- AI Decision Engine ----------
    @app.post("/api/products/<int:pid>/decision")
    def decision(pid):
        """Combine code-computed facts with an AI recommendation.

        Financial arithmetic and scoring stay in code; the AI only explains.
        """
        from app import intelligence
        from app.profit import metrics
        from app.scoring import classify, compliance_gate, score_product
        rows = db.query(conn(), "SELECT * FROM products WHERE id=?", (pid,))
        if not rows:
            return jsonify(error="not found"), 404
        p = rows[0]
        s = score_product(p)
        gate = compliance_gate(p)
        exp = db.query(conn(), "SELECT COALESCE(SUM(clicks),0) AS clicks, COALESCE(SUM(orders),0) AS orders, "
                               "COALESCE(SUM(commission_earned),0) AS earned FROM experiments WHERE product_id=?",
                        (pid,))[0]
        m = metrics(exp["clicks"], exp["orders"], exp["earned"])
        facts = {"score": s["score"], "confidence": s["confidence"],
                 "class": classify(s["score"], s["confidence"]),
                 "compliance": gate, "performance": {k: m[k] for k in
                                                     ("clicks", "orders", "cvr", "epc", "profit", "sample_ok")}}
        prompt = (
            "Bạn là chuyên gia quyết định kinh doanh affiliate. DỮ LIỆU (tính toán đã làm bằng code, không tự tính lại):\n"
            f"{json.dumps({'product': intelligence.product_context(p), 'facts': facts}, ensure_ascii=False)}\n\n"
            "Trả lời CHỈ bằng JSON hợp lệ:\n"
            '{"recommendation": "nên bán | cần thử nghiệm | không nên bán", "reasons": ["..."], '
            '"risks": ["..."], "uncertainty": "thấp|trung bình|cao", "next_test": "...", '
            '"stop_criteria": "...", "cost_estimate_note": "..."}\n'
            "Không tự tính lại điểm số hay lợi nhuận. Nêu rõ bằng chứng, rủi ro và độ không chắc chắn. Tiếng Việt."
        )
        manager = app.config["AI_MANAGER"]
        result = intelligence.analyze(manager, conn(), p, "decision", prompt)
        result["facts"] = facts
        return jsonify(result), (200 if result.get("ok") else 400)

    # ---------- Daily Action Center ----------
    @app.get("/api/action-center")
    def action_center():
        from app.scoring import classify, compliance_gate, score_product
        c = conn()
        products = db.query(c, "SELECT * FROM products ORDER BY id DESC")
        scored = [(p, score_product(p)) for p in products]
        to_research = [p["name"] for p, s in scored if s["confidence"] < 0.5][:5]
        to_test = [p["name"] for p, s in scored if classify(s["score"], s["confidence"]) == "test_required"][:5]
        running = db.query(c, "SELECT name FROM experiments WHERE status='running' ORDER BY id DESC LIMIT 5")
        drafts = db.query(c, "SELECT title, platform, status FROM content_drafts WHERE status='draft' ORDER BY id DESC LIMIT 5")
        budget = app.config["AI_MANAGER"].health().get("budget") or {}
        warnings = []
        if not app.config["AI_MANAGER"].health().get("providers"):
            warnings.append("AI chưa cấu hình.")
        blocked = [p["name"] for p, s in scored if not compliance_gate(p)["passed"]][:5]
        if blocked:
            warnings.append(f"{len(blocked)} sản phẩm bị chặn bởi compliance gate.")
        return jsonify({
            "to_research": to_research,
            "to_test": to_test,
            "running_experiments": [r["name"] for r in running],
            "drafts_pending": drafts,
            "budget": {"cost_known": budget.get("cost_known"), "cost_spent_today": budget.get("cost_spent_today"),
                       "requests_today": budget.get("requests_today"), "request_limit": budget.get("request_limit")},
            "warnings": warnings,
            "products": len(products),
        })

    return app
