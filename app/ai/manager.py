"""AI provider adapter layer (Directive 004).

Providers:
  - GenzShopProvider : Anthropic Messages protocol at /v1/messages (Gemini gateway)
  - OllamaProvider   : optional local model
  - MockProvider     : deterministic canned output, clearly flagged as MOCK

AIProviderManager adds: request queue (single-flight per provider), persistent
usage tracking, daily limits, rate limiting, retry policy, per-provider circuit
breaker, TTL+LRU cache, token monitoring, health check and error classification.

Cost is only reported when a verified price is configured; otherwise UNKNOWN.
The API key is never stored on the manager and never logged.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone

COST_UNKNOWN = None
_MAX_BODY = 64_000  # cap response body reads


def _today() -> str:
    # User-facing day uses Asia/Ho_Chi_Minh (UTC+7); UTC timestamp kept separately.
    from datetime import timedelta
    return datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ai_task_key(prompt: str, version: str = "v1") -> str:
    """Stable, non-reversible cache identity. Version bump invalidates old cache."""
    import hashlib
    return version + ":" + hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:24]


def _now_local() -> str:
    from datetime import timedelta
    return datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="seconds")


def usage_mismatch(max_tokens: int, usage: dict | None) -> bool:
    """Gateway reports output far above the requested cap -> flag, never rewrite.

    Also flags implausibly large input for a short payload (symptom seen on
    2026-12-12: ~70k input tokens for a 30-token probe).
    """
    if not isinstance(usage, dict):
        return False
    try:
        out = int(usage.get("output_tokens") or 0)
        inp = int(usage.get("input_tokens") or 0)
    except (TypeError, ValueError):
        return True
    return out > max(1, max_tokens) * 2 or inp > 50_000


def _error_detail(exc: urllib.error.HTTPError, secret: str = "") -> str:
    """Extract a safe, structured error summary from an HTTP error.

    Includes status, error type/code/message (secret redacted), request id and
    Retry-After. Never returns headers or the credential.
    """
    parts = [f"HTTP {exc.code}"]
    try:
        retry_after = exc.headers.get("Retry-After", "") if exc.headers else ""
    except Exception:  # noqa: BLE001
        retry_after = ""
    request_id = ""
    try:
        request_id = (exc.headers.get("x-request-id", "") or exc.headers.get("request-id", "")) if exc.headers else ""
    except Exception:  # noqa: BLE001
        request_id = ""
    try:
        body = exc.read(_MAX_BODY).decode(errors="replace")
    except Exception:  # noqa: BLE001
        body = ""
    if secret:
        body = body.replace(secret, "<REDACTED>")
    try:
        data = json.loads(body)
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            if err.get("type"):
                parts.append(f"type={err['type']}")
            if err.get("code"):
                parts.append(f"code={err['code']}")
            if err.get("message"):
                parts.append(str(err["message"])[:200])
        elif isinstance(err, str):
            parts.append(err[:200])
        elif isinstance(data, dict) and data.get("message"):
            parts.append(str(data["message"])[:200])
    except ValueError:
        if body.strip():
            parts.append(body.strip()[:200])
    if request_id:
        parts.append(f"request_id={request_id}")
    if retry_after:
        parts.append(f"retry-after={retry_after}s")
    return " | ".join(parts)


# ---------------- error classification ----------------
ERROR_CLASSES = ("auth", "not_found", "rate_limit", "server", "timeout", "network", "budget", "config")


def classify_error(status: int | None, message: str = "") -> str:
    if status in (401, 403):
        return "auth"
    if status == 404:
        return "not_found"
    if status == 429:
        return "rate_limit"
    if status == 400:
        return "config"
    if status and status >= 500:
        return "server"
    msg = message.lower()
    if "timeout" in msg or "timed out" in msg:
        return "timeout"
    if "budget" in msg:
        return "budget"
    if "not_configured" in msg:
        return "config"
    return "network"


RETRYABLE = {"server", "network"}  # timeout deliberately excluded (unknown gateway state)
# How long a provider health probe result is reused (network probes are slow).
HEALTH_TTL = 30.0
PROMPT_VERSION = "afftool-prompt-v3"  # bump when system prompt/context shape changes
_OLLAMA_PROBE: dict = {}


@dataclass
class AIResult:
    ok: bool
    text: str = ""
    provider: str = ""
    model: str = ""
    error: str = ""
    error_class: str = ""
    status: int | None = None
    cached: bool = False
    mock: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = COST_UNKNOWN
    latency_ms: int = 0
    stop_reason: str = ""
    request_id: str = ""
    usage: dict = field(default_factory=dict)


# ---------------- providers ----------------
class BaseProvider:
    name = "base"
    paid = False

    def available(self) -> bool:
        return False

    def complete(self, prompt: str, max_tokens: int = 512, timeout: float = 60) -> AIResult:
        raise NotImplementedError

    def health(self) -> dict:
        return {"provider": self.name, "available": self.available()}


class MockProvider(BaseProvider):
    name = "mock"
    is_mock = True

    def available(self) -> bool:
        return True

    def complete(self, prompt: str, max_tokens: int = 512, timeout: float = 60) -> AIResult:
        first = prompt.strip().splitlines()[0][:80] if prompt.strip() else ""
        if "JSON" in prompt and '"' in prompt:
            # Echo a minimal valid JSON object so dev mode exercises the parser.
            text = ('{"mock": true, "note": "MOCK AI - no real model configured", '
                    '"persona": "mock", "needs": [], "pain_points": [], "hypotheses": ["mock"], '
                    '"angles": [], "hooks": [], "scripts": {}, "storyboard": [], "titles": [], '
                    '"keywords": [], "hashtags": [], "platforms": {}, "image_prompt": "mock", '
                    '"video_prompt": "mock", "negative_prompt": "mock", "timeline": [], '
                    '"recommendation": "cần thử nghiệm", "reasons": ["mock"], "risks": [], '
                    '"uncertainty": "cao"}')
            return AIResult(ok=True, provider="mock", model="mock-1", mock=True, text=text)
        return AIResult(ok=True, provider="mock", model="mock-1", mock=True,
                        text=f"[MOCK AI – no real model configured] Request: {first}")


class OllamaProvider(BaseProvider):
    name = "ollama"

    def __init__(self, base_url: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.model = model

    def available(self) -> bool:
        # Module-level cache: the probe is a real network round-trip and the
        # status screen + action center both ask for it (Directive 017 §8.1).
        now = time.time()
        hit = _OLLAMA_PROBE.get(self.base_url)
        if hit and now - hit[0] < HEALTH_TTL:
            return hit[1]
        try:
            req = urllib.request.Request(self.base_url + "/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=1):
                ok = True
        except Exception:  # noqa: BLE001
            ok = False
        _OLLAMA_PROBE[self.base_url] = (now, ok)
        return ok

    def complete(self, prompt: str, max_tokens: int = 512, timeout: float = 120) -> AIResult:
        body = json.dumps({
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"num_predict": max_tokens},
        }).encode()
        req = urllib.request.Request(
            self.base_url + "/api/chat", data=body,
            headers={"Content-Type": "application/json",
                     "User-Agent": "afftool/0.3"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode())
            return AIResult(ok=True, provider="ollama", model=self.model,
                            text=(data.get("message") or {}).get("content", ""))
        except Exception as exc:  # noqa: BLE001
            return AIResult(ok=False, provider="ollama", model=self.model,
                            error=str(exc)[:200], error_class=classify_error(None, str(exc)))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects: a credential must not be forwarded to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_opener = urllib.request.build_opener(_NoRedirect)


class GenzShopProvider(BaseProvider):
    """Anthropic Messages protocol. Key is passed per call, never stored.

    auth_mode:
      - "auth_token": Authorization: Bearer <key>  (ANTHROPIC_AUTH_TOKEN, Claude Code)
      - "api_key":    x-api-key: <key>             (ANTHROPIC_API_KEY)
    """
    name = "genzshop"
    paid = True

    def __init__(self, base_url: str, model: str, api_key: str = "",
                 protocol: str = "anthropic", timeout: float = 90,
                 auth_mode: str = "auth_token"):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._api_key = api_key
        self.protocol = protocol
        self.auth_mode = auth_mode
        self.timeout = timeout

    def available(self) -> bool:
        # NOTE: this means ONLY "a credential was supplied" — NOT a live
        # connection. Verification is handled by the connection state machine
        # (app/ai/connection_state.py) which requires a real successful call.
        return bool(self._api_key)

    def set_api_key(self, key: str) -> None:
        self._api_key = key

    def _headers(self) -> dict:
        # User-Agent matters: the gateway sits behind Cloudflare and blocks
        # default Python clients (error 1010). Use a plain SDK-style UA.
        ua = "afftool/0.3 (+https://github.com/doansensei1503-maker/AFFtool)"
        if self.protocol == "openai":
            return {"Content-Type": "application/json", "User-Agent": ua,
                    "Authorization": f"Bearer {self._api_key}"}
        headers = {"Content-Type": "application/json", "anthropic-version": "2023-06-01",
                   "User-Agent": ua}
        # Auth mode is independent of protocol; exactly ONE auth header is sent.
        if self.auth_mode == "api_key":
            headers["x-api-key"] = self._api_key
        else:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _body(self, prompt: str, max_tokens: int) -> bytes:
        if self.protocol == "openai":
            return json.dumps({"model": self.model, "max_tokens": max_tokens,
                               "messages": [{"role": "user", "content": prompt}]}).encode()
        return json.dumps({"model": self.model, "max_tokens": max_tokens,
                           "messages": [{"role": "user", "content": prompt}]}).encode()

    def _path(self) -> str:
        return "/v1/chat/completions" if self.protocol == "openai" else "/v1/messages"

    def complete(self, prompt: str, max_tokens: int = 512, timeout: float | None = None) -> AIResult:
        if not self.available():
            return AIResult(ok=False, provider="genzshop", model=self.model,
                            error="not_configured", error_class="config")
        req = urllib.request.Request(
            self.base_url + self._path(), data=self._body(prompt, max_tokens),
            headers=self._headers(), method="POST")
        started = time.time()
        latency = lambda: int((time.time() - started) * 1000)  # noqa: E731
        try:
            with _opener.open(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read(_MAX_BODY).decode(errors="replace")
        except urllib.error.HTTPError as exc:
            detail = _error_detail(exc, secret=self._api_key)
            return AIResult(ok=False, provider="genzshop", model=self.model, status=exc.code,
                            error=detail, error_class=classify_error(exc.code), latency_ms=latency())
        except urllib.error.URLError as exc:
            msg = str(getattr(exc, "reason", exc))[:200]
            return AIResult(ok=False, provider="genzshop", model=self.model,
                            error=msg, error_class=classify_error(None, msg), latency_ms=latency())
        except Exception as exc:  # noqa: BLE001 - never include headers/key
            msg = str(exc)[:200]
            return AIResult(ok=False, provider="genzshop", model=self.model,
                            error=msg, error_class=classify_error(None, msg), latency_ms=latency())

        try:
            data = json.loads(raw)
        except ValueError:
            return AIResult(ok=False, provider="genzshop", model=self.model,
                            error=f"invalid json: {raw[:120]!r}", error_class="server",
                            latency_ms=latency())
        if not isinstance(data, dict):
            return AIResult(ok=False, provider="genzshop", model=self.model,
                            error="invalid response shape", error_class="server", latency_ms=latency())
        if data.get("error") or data.get("type") == "error":
            err = data.get("error") or {}
            code = err.get("code") if isinstance(err, dict) else ""
            msg = err.get("message") if isinstance(err, dict) else str(err)
            return AIResult(ok=False, provider="genzshop", model=self.model,
                            error=f"200 with error object: {code} {(msg or '')[:150]}",
                            error_class=("rate_limit" if "rate" in str(code).lower() else "server"),
                            latency_ms=latency())
        if self.protocol == "openai":
            text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "") or ""
            usage = data.get("usage") or {}
            in_tok, out_tok = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
        else:
            text = "".join(b.get("text", "") for b in data.get("content", [])
                           if isinstance(b, dict) and b.get("type") == "text")
            usage = data.get("usage") or {}
            in_tok, out_tok = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        if not text.strip():
            return AIResult(ok=False, provider="genzshop", model=self.model,
                            error="empty content in response", error_class="server",
                            latency_ms=latency())
        return AIResult(ok=True, provider="genzshop", model=data.get("model") or self.model,
                        text=text, input_tokens=in_tok, output_tokens=out_tok,
                        stop_reason=str(data.get("stop_reason") or ""),
                        request_id=str(data.get("id") or ""),
                        usage=usage if isinstance(usage, dict) else {},
                        latency_ms=latency())

    def health(self) -> dict:
        return {"provider": self.name, "available": self.available(),
                "base_url": self.base_url, "model": self.model, "protocol": self.protocol,
                "auth_mode": self.auth_mode}


# ---------------- circuit breaker (per provider) ----------------@dataclass
class CircuitBreaker:
    threshold: int = 3
    cooldown: float = 60.0
    failures: int = 0
    opened_at: float = 0.0

    def is_open(self) -> bool:
        if self.failures < self.threshold:
            return False
        if time.time() - self.opened_at > self.cooldown:
            self.failures = 0
            return False
        return True

    def record(self, ok: bool, error_class: str = "") -> None:
        if ok:
            self.failures = 0
            return
        # Auth/config/permission failures are deterministic and MUST stay
        # visible to the user; a 401 must never become `circuit_open` (D5).
        if error_class in ("auth", "not_found", "config", "budget"):
            return
        self.failures += 1
        self.opened_at = time.time()


# ---------------- persistent usage store ----------------
class UsageStore:
    """Persists each AI request to SQLite via a connection factory."""

    def __init__(self, conn_factory):
        self._conn_factory = conn_factory

    def _insert(self, result_or_fields: dict, conn=None) -> None:
        """Single write path — persistence failures are NEVER swallowed.

        With no explicit connection the caller owns the transaction; callers
        that need atomic usage+reservation settlement pass one `conn`.
        """
        own = conn is None
        conn = conn or self._conn_factory()
        try:
            conn.execute(
                """INSERT INTO ai_usage (day, ts_utc, ts_local, task_id, conversation_id,
                   module, provider, model, protocol, request_id,
                   payload_bytes, max_tokens, est_input_tokens, input_tokens, output_tokens,
                   cache_read_tokens, cache_write_tokens, stop_reason, status_code,
                   retry_count, latency_ms, estimated_cost, provider_cost, ok,
                   error, error_class, usage_mismatch)
                   VALUES (:day,:ts_utc,:ts_local,:task_id,:conversation_id,:module,
                   :provider,:model,:protocol,:request_id,:payload_bytes,:max_tokens,
                   :est_input_tokens,:input_tokens,:output_tokens,:cache_read_tokens,
                   :cache_write_tokens,:stop_reason,:status_code,:retry_count,:latency_ms,
                   :estimated_cost,:provider_cost,:ok,:error,:error_class,:usage_mismatch)""",
                result_or_fields)
            if own:
                conn.commit()
        except Exception:
            if own:
                try:
                    conn.rollback()
                except Exception:
                    pass
            raise

    @staticmethod
    def _fields(result: AIResult, cost: float | None, meta: dict | None) -> dict:
        meta = meta or {}
        usage = meta.get("usage") or {}
        return dict(
            day=_today(), ts_utc=_now_iso(), ts_local=_now_local(),
            task_id=str(meta.get("task_id") or "")[:64],
            conversation_id=str(meta.get("conversation_id") or "")[:64],
            module=str(meta.get("module") or "")[:64],
            provider=result.provider or "none", model=result.model,
            protocol=meta.get("protocol") or "anthropic",
            request_id=str(result.request_id or meta.get("request_id") or "")[:64],
            payload_bytes=int(meta.get("payload_bytes") or 0),
            max_tokens=int(meta.get("max_tokens") or 0),
            est_input_tokens=int(meta.get("est_input_tokens") or 0),
            input_tokens=int(result.input_tokens or 0),
            output_tokens=int(result.output_tokens or 0),
            cache_read_tokens=int(usage.get("cache_read_input_tokens") or 0),
            cache_write_tokens=int(usage.get("cache_creation_input_tokens") or 0),
            stop_reason=result.stop_reason or "",
            status_code=result.status if result.status is not None else None,
            retry_count=int(meta.get("retry_count") or 0),
            latency_ms=int(result.latency_ms or 0),
            estimated_cost=cost if cost is not None else -1.0,
            provider_cost=-1.0, ok=1 if result.ok and not result.mock else 0,
            error=f"{result.error_class}:{result.error}"[:300] if result.error else "",
            error_class=result.error_class or "",
            usage_mismatch=1 if meta.get("usage_mismatch") else 0,
        )

    def record(self, result: AIResult, cost: float | None, meta: dict | None = None) -> None:
        """Persist usage. Raises on failure; the caller must retain the hold."""
        self._insert(self._fields(result, cost, meta))

    def record_and_settle(self, result: AIResult, cost: float | None, meta: dict | None,
                          reservation_id: str | None) -> None:
        """Atomically persist usage AND settle the matching reservation.

        On any failure the entire transaction is rolled back and the hold is
        explicitly marked uncertain in a separate committed transaction. The
        error is re-raised so callers never report a safe budget.
        """
        conn = self._conn_factory()
        try:
            conn.execute("BEGIN IMMEDIATE")
            self._insert(self._fields(result, cost, meta), conn=conn)
            if reservation_id:
                cur = conn.execute(
                    "UPDATE ai_reservations SET settled_at=?,updated_at=? "
                    "WHERE reservation_id=? AND settled_at IS NULL",
                    (_now_iso(), _now_iso(), reservation_id))
                if cur.rowcount != 1:
                    raise RuntimeError("reservation_missing_or_already_settled")
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            if reservation_id:
                try:
                    conn.execute("UPDATE ai_reservations SET uncertain=1,updated_at=? "
                                 "WHERE reservation_id=? AND settled_at IS NULL",
                                 (_now_iso(), reservation_id))
                    conn.commit()
                except Exception:
                    pass
            raise

    def record_external(self, provider: str, model: str, input_tokens: int, output_tokens: int,
                        cost: float | None, ok: bool, error: str = "", **meta) -> None:
        """Record a billable request made outside the manager (e.g. activation probe)."""
        fields = dict(
            day=_today(), ts_utc=_now_iso(), ts_local=_now_local(),
            task_id=str(meta.get("task_id") or "activation")[:64],
            conversation_id="", module="activation", provider=provider, model=model,
            protocol="anthropic", request_id=str(meta.get("request_id") or ""),
            payload_bytes=int(meta.get("payload_bytes") or 0),
            max_tokens=int(meta.get("max_tokens") or 0),
            est_input_tokens=int(meta.get("est_input_tokens") or 0),
            input_tokens=input_tokens, output_tokens=output_tokens,
            cache_read_tokens=0, cache_write_tokens=0, stop_reason="",
            status_code=meta.get("status_code"), retry_count=0, latency_ms=int(meta.get("latency_ms") or 0),
            estimated_cost=cost if cost is not None else -1.0, provider_cost=-1.0,
            ok=1 if ok else 0, error=error[:300], error_class="" if ok else "probe",
            usage_mismatch=1 if meta.get("usage_mismatch") else 0,
        )
        self._insert(fields)

    def spent_today(self) -> float:
        """Sum of KNOWN costs today. Unknown-cost rows (stored as -1) are ignored."""
        try:
            conn = self._conn_factory()
            row = conn.execute(
                "SELECT COALESCE(SUM(estimated_cost),0) FROM ai_usage WHERE day=? AND estimated_cost>=0",
                (_today(),)).fetchone()
            return float(row[0] or 0.0)
        except Exception:  # noqa: BLE001
            return 0.0

    def tokens_today(self) -> dict:
        """Actual tokens recorded today (input/output), never None-as-zero."""
        try:
            conn = self._conn_factory()
            row = conn.execute(
                "SELECT COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0) "
                "FROM ai_usage WHERE day=?", (_today(),)).fetchone()
            return {"input": int(row[0] or 0), "output": int(row[1] or 0)}
        except Exception:  # noqa: BLE001
            return {"input": 0, "output": 0}

    def snapshot(self) -> dict:
        """One consistent read for admission. Raises on DB failure (fail closed)."""
        conn = self._conn_factory()
        row = conn.execute(
            "SELECT COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0), COUNT(*) "
            "FROM ai_usage WHERE day=?", (_today(),)).fetchone()
        rows = conn.execute("SELECT id FROM ai_usage WHERE usage_mismatch=1").fetchall()
        acknowledged = self.acknowledged_ids()
        return {"input": int(row[0] or 0), "output": int(row[1] or 0),
                "requests": int(row[2] or 0),
                "spent": self.spent_today(),
                "mismatch": sum(1 for r in rows if r[0] not in acknowledged),
                "acknowledged": 0}

    def reservation_totals(self) -> dict:
        """Active holds for admission. UNKNOWN cost is counted separately."""
        try:
            conn = self._conn_factory()
            row = conn.execute(
                "SELECT COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0), "
                "COALESCE(SUM(CASE WHEN estimated_cost IS NULL THEN 0 ELSE estimated_cost END),0), "
                "SUM(CASE WHEN estimated_cost IS NULL THEN 1 ELSE 0 END) "
                "FROM ai_reservations WHERE settled_at IS NULL").fetchone()
            return {"input": int(row[0] or 0), "output": int(row[1] or 0),
                    "cost": float(row[2] or 0.0), "unknown_cost": int(row[3] or 0)}
        except Exception:  # noqa: BLE001 - fail closed at the caller
            raise

    def admission_snapshot(self) -> dict:
        """Usage + active holds, read on ONE connection for a consistent check."""
        conn = self._conn_factory()
        row = conn.execute(
            "SELECT COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0), COUNT(*) "
            "FROM ai_usage WHERE day=?", (_today(),)).fetchone()
        # A hold whose request already produced an ai_usage row is NOT a second
        # request: it is the same request awaiting settlement.
        res = conn.execute(
            "SELECT COALESCE(SUM(r.input_tokens),0), COALESCE(SUM(r.output_tokens),0), "
            "COALESCE(SUM(CASE WHEN r.estimated_cost IS NULL THEN 0 ELSE r.estimated_cost END),0), "
            "SUM(CASE WHEN r.estimated_cost IS NULL THEN 1 ELSE 0 END), COUNT(*) "
            "FROM ai_reservations r WHERE r.settled_at IS NULL AND NOT EXISTS "
            "(SELECT 1 FROM ai_usage u WHERE u.day=? AND u.request_id=r.request_id)",
            (_today(),)).fetchone()
        mismatches = conn.execute(
            "SELECT id FROM ai_usage WHERE usage_mismatch=1").fetchall()
        spent = conn.execute(
            "SELECT COALESCE(SUM(estimated_cost),0) FROM ai_usage "
            "WHERE day=? AND estimated_cost>=0", (_today(),)).fetchone()[0]
        acknowledged = self.acknowledged_ids()
        return {
            "input": int(row[0] or 0), "output": int(row[1] or 0),
            "requests": int(row[2] or 0) + int(res[4] or 0),
            "requests_recorded": int(row[2] or 0),
            "requests_reserved": int(res[4] or 0),
            "spent": float(spent or 0.0),
            "mismatch": sum(1 for r in mismatches if r[0] not in acknowledged),
            "reserved_input": int(res[0] or 0), "reserved_output": int(res[1] or 0),
            "reserved_cost": float(res[2] or 0.0),
            "reserved_unknown_cost": int(res[3] or 0),
        }

    def reserve(self, reservation_id: str, *, task_id: str, request_id: str,
                estimated_cost: float | None, input_tokens: int, output_tokens: int,
                policy) -> str | None:
        """Atomically check policy and insert a persistent hold. Returns error or None."""
        conn = self._conn_factory()
        conn.execute("BEGIN IMMEDIATE")
        try:
            snap = self.admission_snapshot()
            err = policy(snap)
            if err:
                conn.rollback()
                return err
            now = _now_iso()
            conn.execute(
                """INSERT INTO ai_reservations
                   (reservation_id,task_id,request_id,estimated_cost,input_tokens,
                    output_tokens,uncertain,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,0,?,?)""",
                (reservation_id, str(task_id or "")[:64], str(request_id or "")[:64],
                 estimated_cost, int(input_tokens), int(output_tokens), now, now))
            conn.commit()
            return None
        except Exception:
            conn.rollback()
            raise

    def settle_reservation(self, reservation_id: str, *, uncertain: bool = False) -> bool:
        """Settle a persistent hold; uncertain holds stay active for user review."""
        conn = self._conn_factory()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT reservation_id FROM ai_reservations WHERE reservation_id=? "
                "AND settled_at IS NULL", (reservation_id,)).fetchone()
            if not row:
                conn.commit()
                return False
            now = _now_iso()
            if uncertain:
                conn.execute("UPDATE ai_reservations SET uncertain=1,updated_at=? "
                             "WHERE reservation_id=?", (now, reservation_id))
            else:
                conn.execute("UPDATE ai_reservations SET settled_at=?,updated_at=? "
                             "WHERE reservation_id=?", (now, now, reservation_id))
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise

    def reconcile_reservation(self, reservation_id: str, *, task_id: str, request_id: str,
                              input_tokens: int = 0, output_tokens: int = 0,
                              cost: float | None = None, note: str = "") -> bool:
        """Explicit user reconciliation. Never touches HELD/generation state.

        Records ACTUAL usage when supplied and releases the hold in ONE
        transaction. Returns True only when the database confirmed the update.
        """
        conn = self._conn_factory()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM ai_reservations WHERE reservation_id=? AND settled_at IS NULL",
                (reservation_id,)).fetchone()
            if not row:
                conn.rollback()
                return False
            if input_tokens or output_tokens or cost is not None:
                conn.execute(
                    """INSERT INTO ai_usage
                       (day,ts_utc,ts_local,task_id,conversation_id,module,provider,model,protocol,
                        request_id,payload_bytes,max_tokens,est_input_tokens,input_tokens,output_tokens,
                        cache_read_tokens,cache_write_tokens,stop_reason,status_code,retry_count,
                        latency_ms,estimated_cost,provider_cost,ok,error,error_class,usage_mismatch)
                       VALUES (?,?,?,?,'','reconcile','unknown','unknown','anthropic',?,0,0,0,?,?,
                               0,0,'',NULL,0,0,?, -1,0,?, 'reconcile',0)""",
                    (_today(), _now_iso(), _now_local(), task_id[:64], request_id[:64],
                     int(input_tokens or 0), int(output_tokens or 0),
                     cost if cost is not None else -1.0, note[:300]))
            cur = conn.execute("UPDATE ai_reservations SET settled_at=?,updated_at=? "
                               "WHERE reservation_id=? AND settled_at IS NULL",
                               (_now_iso(), _now_iso(), reservation_id))
            confirmed = cur.rowcount == 1
            conn.commit() if confirmed else conn.rollback()
            return confirmed
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            return False

    def reservations_for(self, *, task_id: str = "", request_id: str = "") -> list[dict]:
        conn = self._conn_factory()
        if task_id:
            rows = conn.execute(
                "SELECT * FROM ai_reservations WHERE settled_at IS NULL AND task_id=?",
                (task_id,)).fetchall()
        elif request_id:
            rows = conn.execute(
                "SELECT * FROM ai_reservations WHERE settled_at IS NULL AND request_id=?",
                (request_id,)).fetchall()
        else:
            rows = []
        return [dict(r) for r in rows]

    def mark_reservations_uncertain(self, task_ids: list[str]) -> int:
        """Startup recovery: keep holds, but label them unresolved, never free them."""
        if not task_ids:
            return 0
        conn = self._conn_factory()
        conn.execute("BEGIN IMMEDIATE")
        try:
            marks = 0
            for task_id in task_ids:
                cur = conn.execute(
                    "UPDATE ai_reservations SET uncertain=1,updated_at=? "
                    "WHERE settled_at IS NULL AND task_id=?", (_now_iso(), task_id))
                marks += cur.rowcount
            conn.commit()
            return marks
        except Exception:
            conn.rollback()
            raise

    def acknowledged_ids(self) -> set[int]:
        try:
            conn = self._conn_factory()
            row = conn.execute("SELECT value FROM settings WHERE key='ai_anomaly_ack_ids'").fetchone()
            ids = json.loads(row[0] or "[]") if row else []
            return {int(i) for i in ids}
        except Exception:  # noqa: BLE001
            return set()

    def acknowledge_mismatch_ids(self, ids: list[int]) -> int:
        """Only explicitly reviewed anomaly IDs are acknowledged (survives restart/day change)."""
        try:
            conn = self._conn_factory()
            current = self.acknowledged_ids() | {int(i) for i in ids}
            conn.execute("INSERT OR REPLACE INTO settings (key,value,updated_at) VALUES (?,?,datetime('now'))",
                         ("ai_anomaly_ack_ids", json.dumps(sorted(current))))
            conn.commit()
            return len(ids)
        except Exception:  # noqa: BLE001
            return 0

    def unacknowledged_mismatch_ids(self) -> list[int]:
        try:
            conn = self._conn_factory()
            ack = self.acknowledged_ids()
            return [int(r[0]) for r in conn.execute(
                "SELECT id FROM ai_usage WHERE COALESCE(usage_mismatch,0)=1").fetchall()
                    if int(r[0]) not in ack]
        except Exception:  # noqa: BLE001
            return []

    def recent_mismatch(self) -> int:
        """Compatibility: unacknowledged anomalies across all days."""
        return len(self.unacknowledged_mismatch_ids())

    def acknowledged_mismatch(self) -> int:
        return len(self.acknowledged_ids())

    def requests_today(self, provider: str | None = None) -> int:
        try:
            conn = self._conn_factory()
            if provider:
                row = conn.execute("SELECT COUNT(*) FROM ai_usage WHERE day=? AND provider=?",
                                   (_today(), provider)).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) FROM ai_usage WHERE day=?", (_today(),)).fetchone()
            return int(row[0] or 0)
        except Exception:  # noqa: BLE001
            return 0


# ---------------- manager ----------------
@dataclass
class CacheEntry:
    result: AIResult
    expires_at: float


@dataclass
class AIProviderManager:
    providers: list = field(default_factory=list)
    breakers: dict = field(default_factory=dict)
    cache: OrderedDict = field(default_factory=OrderedDict)
    cache_ttl: float = 300.0
    cache_max: int = 100
    daily_cost_budget: float = 1.0
    daily_request_limit: int = 30
    min_interval: float = 1.5            # seconds between paid requests
    max_retries: int = 0                 # no blind retries for billable calls
    max_concurrent: int = 1
    default_provider: str | None = None  # used when caller does not prefer one
    usage_store: UsageStore | None = None
    price_per_1k_input: float | None = None   # only if verified
    price_per_1k_output: float | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _sem: threading.Semaphore | None = None
    _last_paid_call: float = 0.0
    _rate_blocked_until: float = 0.0
    # Reservations are persisted in SQLite. The fields below are a fallback
    # only for managers constructed without a UsageStore (unit tests); they are
    # never used by the running application.
    _reserved_cost: float = 0.0
    _reserved_input: int = 0
    _reserved_output: int = 0
    _reservations: dict = field(default_factory=dict)
    daily_input_token_limit: int = 60_000
    daily_output_token_limit: int = 24_000
    strict_usd_budget: bool = False

    def __post_init__(self):
        self._sem = threading.Semaphore(self.max_concurrent)

    def register(self, provider: BaseProvider) -> None:
        self.providers.append(provider)
        self.breakers.setdefault(provider.name, CircuitBreaker())

    def get(self, name: str) -> BaseProvider | None:
        for p in self.providers:
            if p.name == name:
                return p
        return None

    # ---- cost ----
    def known_cost(self, result: AIResult) -> float | None:
        # Both sides must be known: a missing input OR output price is UNKNOWN,
        # never zero. Strict mode will block instead of assuming $0.
        if self.price_per_1k_input is None or self.price_per_1k_output is None:
            return COST_UNKNOWN
        cost = ((result.input_tokens / 1000.0) * (self.price_per_1k_input or 0.0)
                + (result.output_tokens / 1000.0) * (self.price_per_1k_output or 0.0))
        return round(cost, 6)

    # ---- cache ----
    def _cache_get(self, key):
        entry = self.cache.get(key)
        if not entry:
            return None
        if entry.expires_at < time.time():
            self.cache.pop(key, None)
            return None
        self.cache.move_to_end(key)
        return entry.result

    def _cache_put(self, key, result):
        self.cache[key] = CacheEntry(result, time.time() + self.cache_ttl)
        self.cache.move_to_end(key)
        while len(self.cache) > self.cache_max:
            self.cache.popitem(last=False)

    # ---- budget / rate ----
    def estimate_tokens(self, prompt: str) -> int:
        """Conservative estimate (CJK/Vietnamese text is denser than 4 chars/token)."""
        return max(1, int(len(prompt) / 2.5) + 1)

    def estimate_cost(self, prompt: str, max_tokens: int) -> float | None:
        """Pre-request estimate. None means UNKNOWN — never treated as 0."""
        if self.price_per_1k_input is None or self.price_per_1k_output is None:
            return None
        in_tok = self.estimate_tokens(prompt)
        return round((in_tok / 1000.0) * (self.price_per_1k_input or 0.0)
                     + (max_tokens / 1000.0) * (self.price_per_1k_output or 0.0), 6)

    def _admission_error(self, snap: dict, est_in: int, max_tokens: int,
                         est_cost: float | None) -> str | None:
        """Single admission policy used by probes, checks and real reservations."""
        if snap.get("mismatch", 0) > 0:
            return "usage_mismatch_circuit_open"
        if snap.get("requests", 0) >= self.daily_request_limit:
            return "daily_request_limit"
        if snap["input"] + est_in + snap.get("reserved_input", 0) > self.daily_input_token_limit:
            return "daily_input_token_limit"
        if snap["output"] + max_tokens + snap.get("reserved_output", 0) > self.daily_output_token_limit:
            return "daily_output_token_limit"
        if self.strict_usd_budget:
            if est_cost is None or snap.get("reserved_unknown_cost", 0):
                return "cost_unknown_strict"
            if snap["spent"] + snap.get("reserved_cost", 0.0) + est_cost > self.daily_cost_budget:
                return "daily_cost_budget"
        return None

    def _fallback_snapshot(self) -> dict:
        return {"input": 0, "output": 0, "requests": 0, "spent": 0.0, "mismatch": 0,
                "reserved_input": self._reserved_input,
                "reserved_output": self._reserved_output,
                "reserved_cost": self._reserved_cost,
                "reserved_unknown_cost": 0}

    def admission_error(self, prompt: str, max_tokens: int) -> str | None:
        """Read-only check using the SAME policy as admit(); never reserves."""
        est_in = self.estimate_tokens(prompt)
        est_cost = self.estimate_cost(prompt, max_tokens)
        with self._lock:
            try:
                snap = (self.usage_store.admission_snapshot() if self.usage_store
                        else self._fallback_snapshot())
            except Exception:  # noqa: BLE001 - never fail open on DB errors
                return "usage_db_unavailable"
            return self._admission_error(snap, est_in, max_tokens, est_cost)

    def admit(self, prompt: str, max_tokens: int, *, task_id: str = "",
              request_id: str = "", reservation_id: str = "") -> tuple[str | None, str | None]:
        """Atomically check the shared policy and persist a budget hold in SQLite.

        Every hold is linked to a Task ID and Request ID. With no UsageStore
        (unit tests only) the legacy in-memory fallback is used.
        """
        est_in = self.estimate_tokens(prompt)
        est_cost = self.estimate_cost(prompt, max_tokens)  # None = UNKNOWN, never 0
        task_id = str(task_id or "")[:64]
        request_id = str(request_id or "")[:64]
        with self._lock:
            rid = reservation_id or ai_task_key(
                f"{time.time()}|{est_in}|{max_tokens}|{task_id}|{request_id}")
            snap = None
            if self.usage_store:
                def policy(s):
                    return self._admission_error(s, est_in, max_tokens, est_cost)
                try:
                    err = self.usage_store.reserve(
                        rid, task_id=task_id, request_id=request_id,
                        estimated_cost=est_cost, input_tokens=est_in,
                        output_tokens=max_tokens, policy=policy)
                except Exception:  # noqa: BLE001 - never fail open on DB errors
                    return None, "usage_db_unavailable"
                return (rid, None) if not err else (None, err)
            err = self._admission_error(self._fallback_snapshot(), est_in, max_tokens, est_cost)
            if err:
                return None, err
            self._reservations[rid] = (est_cost, est_in, max_tokens, False)
            if est_cost is not None:
                self._reserved_cost += est_cost
            self._reserved_input += est_in
            self._reserved_output += max_tokens
            return rid, None

    def settle(self, rid: str | None, *, uncertain: bool = False) -> None:
        """Settle a persistent hold, or keep it when the gateway outcome is UNKNOWN."""
        if not rid:
            return
        with self._lock:
            if self.usage_store:
                try:
                    if self.usage_store.settle_reservation(rid, uncertain=uncertain):
                        return
                except Exception:  # noqa: BLE001 - fail closed: keep the hold
                    return
            r = self._reservations.get(rid)
            if not r:
                return
            cost, inp, out, _ = r
            if uncertain:
                self._reservations[rid] = (cost, inp, out, True)
                return
            self._reservations.pop(rid, None)
            if cost is not None:
                self._reserved_cost = max(0.0, self._reserved_cost - cost)
            self._reserved_input = max(0, self._reserved_input - inp)
            self._reserved_output = max(0, self._reserved_output - out)

    def release_uncertain(self, rid: str | None) -> None:
        """Only an explicit user reconciliation may release an uncertain hold."""
        if not rid:
            return
        with self._lock:
            if self.usage_store:
                try:
                    self.usage_store.settle_reservation(rid)
                except Exception:  # noqa: BLE001 - keep the hold on DB failure
                    return
            r = self._reservations.pop(rid, None)
            if r:
                cost, inp, out, _ = r
                if cost is not None:
                    self._reserved_cost = max(0.0, self._reserved_cost - cost)
                self._reserved_input = max(0, self._reserved_input - inp)
                self._reserved_output = max(0, self._reserved_output - out)

    def release_task_reservations(self, *, task_id: str = "", request_id: str = "") -> int:
        """Explicit reconciliation release for every hold linked to one task."""
        if not task_id and not request_id:
            return 0
        with self._lock:
            if not self.usage_store:
                return 0
            rows = self.usage_store.reservations_for(task_id=task_id, request_id=request_id)
            for row in rows:
                self.usage_store.settle_reservation(row["reservation_id"])
            return len(rows)

    def mark_task_reservations_uncertain(self, task_ids: list[str]) -> int:
        """Startup recovery keeps holds but marks them unresolved."""
        if not task_ids or not self.usage_store:
            return 0
        with self._lock:
            return self.usage_store.mark_reservations_uncertain(task_ids)

    def _budget_blocked(self, prompt: str = "", max_tokens: int = 0) -> str | None:
        """Compatibility wrapper — checks budget WITHOUT reserving."""
        return self.admission_error(prompt, max_tokens)

    def _reserve(self, prompt: str, max_tokens: int) -> tuple[float, int, int]:
        """Legacy reservation tuple wrapper around admit()."""
        rid, err = self.admit(prompt, max_tokens)
        if err:
            raise RuntimeError(err)
        est_cost = self.estimate_cost(prompt, max_tokens) or 0.0
        return est_cost, self.estimate_tokens(prompt), max_tokens

    def _release(self, est_cost: float, est_in: int, est_out: int) -> None:
        # Legacy callers no longer reserve through this path; no-op keeps tests stable.
        return None

    def _rate_wait(self) -> None:
        while True:
            now = time.time()
            wait = max(self._rate_blocked_until - now, self.min_interval - (now - self._last_paid_call))
            if wait <= 0:
                return
            time.sleep(min(wait, 5.0))

    # ---- main entry ----
    def _cache_key(self, prompt: str, max_tokens: int, prefer: str | None = None):
        prefer = prefer or self.default_provider
        provider = self.get(prefer)
        model_version = getattr(provider, "model", "") if provider else ""
        # Protocol/base/auth identity belongs in the key: changing them without
        # changing the model must never replay an old answer (D14).
        identity = (
            getattr(provider, "base_url", ""), getattr(provider, "protocol", ""),
            getattr(provider, "auth_mode", ""),
        )
        return (prefer, model_version, identity, ai_task_key(prompt), max_tokens, PROMPT_VERSION)

    def peek_cache(self, prompt: str, max_tokens: int, prefer: str | None = None) -> bool:
        return bool(self._cache_get(self._cache_key(prompt, max_tokens, prefer)))

    def will_generate(self, prompt: str, max_tokens: int, prefer: str | None = None) -> bool:
        """True only when a real outbound paid call is about to be dispatched."""
        if self.peek_cache(prompt, max_tokens, prefer):
            return False
        provider = self.get(prefer or self.default_provider)
        if not provider or not provider.available() or getattr(provider, "is_mock", False):
            return False
        breaker = self.breakers.get(provider.name)
        if breaker and breaker.is_open():
            return False
        if provider.paid:
            try:
                if self._budget_blocked(prompt, max_tokens):
                    return False
            except Exception:  # noqa: BLE001 - fail closed
                return False
        return True

    def complete(self, prompt: str, prefer: str | None = None, max_tokens: int = 512,
                 use_cache: bool = True, allow_fallback: bool = False,
                 max_input_tokens: int | None = None,
                 meta: dict | None = None) -> AIResult:
        prefer = prefer or self.default_provider
        if max_input_tokens is not None and self.estimate_tokens(prompt) > max_input_tokens:
            # Full outbound payload check (system + question + context), not only
            # the context slice. No provider call, no reservation, no task slot.
            return AIResult(ok=False, error="full_payload_exceeds_task_cap",
                            error_class="TOKEN_LIMIT", provider=prefer or "")
        if not allow_fallback and not prefer:
            # Production policy: the single primary GenzShop pipeline. In tests,
            # the first registered provider stands in for it explicitly.
            prefer = "genzshop" if self.get("genzshop") else (
                self.providers[0].name if self.providers else "")
        key = self._cache_key(prompt, max_tokens, prefer)
        if use_cache:
            cached = self._cache_get(key)
            if cached:
                out = AIResult(**cached.__dict__)
                out.cached = True
                return out

        ordered = sorted(self.providers, key=lambda p: 0 if p.name == prefer else 1)
        real_configured = any(p.available() and not getattr(p, "is_mock", False) for p in ordered)
        if not allow_fallback:
            # Only the preferred provider may be used (verification path).
            ordered = [p for p in ordered if p.name == prefer]
        elif real_configured:
            # A real provider is configured: never silently mask its failure with mock.
            ordered = [p for p in ordered if not getattr(p, "is_mock", False)]
        last = AIResult(ok=False, error="no_provider", error_class="config")
        for provider in ordered:
            if not provider.available():
                continue
            breaker = self.breakers.setdefault(provider.name, CircuitBreaker())
            if breaker.is_open():
                last = AIResult(ok=False, provider=provider.name, error="circuit_open",
                                error_class="server")
                continue
            # Admission is atomic inside _call_with_retry (no check/reserve gap).
            result = self._call_with_retry(provider, prompt, max_tokens, breaker, meta)
            if result.ok:
                cost = self.known_cost(result) if provider.paid else 0.0
                result.cost = cost
                # Usage was persisted inside _call_with_retry BEFORE reservation release.
                if use_cache:
                    self._cache_put(key, result)
                return result
            if result.error_class == "rate_limit":
                self._rate_blocked_until = time.time() + 30.0
            last = result
        return last

    def complete_probe(self, provider: BaseProvider, prompt: str, max_tokens: int = 16,
                       meta: dict | None = None) -> AIResult:
        """Single billable connection probe through the SAME budget guard.

        No cache, no fallback, no retry. Tiny prompt only — never product data.
        """
        meta = meta or dict(module="activation_probe", task_id="probe")
        task_id = str(meta.get("task_id") or "probe-" + ai_task_key(str(time.time()))[:16])
        request_id = str(meta.get("request_id") or "probe-req-" + ai_task_key(str(time.time()))[:16])
        meta = dict(meta, task_id=task_id, request_id=request_id)
        rid, err = self.admit(prompt, max_tokens, task_id=task_id, request_id=request_id)
        if err:
            return AIResult(ok=False, provider=provider.name, error=err, error_class="budget")
        try:
            with self._sem:
                self._rate_wait()
                result = provider.complete(prompt, max_tokens=max_tokens)
            if self.usage_store:
                em = dict(meta, payload_bytes=len(prompt.encode("utf-8")),
                          est_input_tokens=self.estimate_tokens(prompt), max_tokens=max_tokens,
                          usage_mismatch=usage_mismatch(max_tokens, result.usage))
            mismatch = usage_mismatch(max_tokens, result.usage)
            usage_known = (isinstance(result.usage, dict)
                           and "input_tokens" in result.usage
                           and "output_tokens" in result.usage)
            uncertain = ((not result.ok and result.error_class in ("timeout", "network"))
                         or (result.ok and (mismatch or not usage_known)))
            if uncertain:
                self.settle(rid, uncertain=True)
            elif self.usage_store:
                # Usage and settlement are one transaction. A persist error
                # propagates and leaves the hold uncertain.
                self.usage_store.record_and_settle(
                    result, self.known_cost(result) if result.ok else None, em, rid)
            else:
                self.settle(rid)
            return result
        except Exception as exc:  # noqa: BLE001
            self.settle(rid, uncertain=True)
            return AIResult(ok=False, provider=provider.name, error=str(exc)[:200],
                            error_class=classify_error(None, str(exc)))

    def _call_with_retry(self, provider, prompt, max_tokens, breaker, meta=None) -> AIResult:
        """ONE outbound generation. No automatic retry, ever (P0 policy)."""
        rid = None
        if provider.paid:
            meta = dict(meta or {})
            task_id = str(meta.get("task_id") or "gen-" + ai_task_key(str(time.time()))[:20])
            request_id = str(meta.get("request_id") or "req-" + ai_task_key(task_id)[:20])
            meta.update(task_id=task_id, request_id=request_id)
            rid, err = self.admit(
                prompt, max_tokens, task_id=task_id, request_id=request_id,
                reservation_id=str(meta.get("reservation_id") or ""))
            if err:
                return AIResult(ok=False, provider=provider.name, error=err, error_class="budget")
        try:
            with self._sem:
                self._rate_wait()
                self._last_paid_call = time.time()
                result = provider.complete(prompt, max_tokens=max_tokens)
            if provider.paid and self.usage_store:
                em = dict(meta or {}, model=result.model,
                          payload_bytes=len(prompt.encode("utf-8")),
                          est_input_tokens=self.estimate_tokens(prompt),
                          max_tokens=max_tokens,
                          usage_mismatch=usage_mismatch(max_tokens, result.usage))
            breaker.record(result.ok, result.error_class)
            if result.error_class == "rate_limit":
                self._rate_blocked_until = time.time() + 60.0
            mismatch = usage_mismatch(max_tokens, result.usage)
            usage_known = (isinstance(result.usage, dict)
                           and "input_tokens" in result.usage
                           and "output_tokens" in result.usage)
            # Uncertain transport outcome or unmeasurable usage keeps the hold;
            # only explicit user reconciliation may release it.
            uncertain = provider.paid and (
                (not result.ok and result.error_class in ("timeout", "network"))
                or (result.ok and mismatch) or (result.ok and not usage_known))
            if uncertain:
                self.settle(rid, uncertain=True)
            elif provider.paid and self.usage_store:
                # Persist usage + release reservation atomically. Any DB error
                # re-raises to the outer handler which keeps the hold uncertain.
                self.usage_store.record_and_settle(
                    result, self.known_cost(result) if result.ok else None, em, rid)
            elif provider.paid:
                self.settle(rid)
            return result
        except Exception as exc:  # noqa: BLE001
            breaker.record(False)
            self.settle(rid, uncertain=provider.paid)
            return AIResult(ok=False, provider=provider.name, error=str(exc)[:200],
                            error_class=classify_error(None, str(exc)))

    # ---- health / status ----
    def health(self, fresh: bool = False) -> dict:
        """Provider status. Cached for HEALTH_TTL seconds: `available()` for
        network providers performs a real probe, and calling it on every
        request made the whole app (and tests) slow (Directive 017 §8.1)."""
        now = time.time()
        cached = getattr(self, "_health_cache", None)
        if not fresh and cached and now - cached[0] < HEALTH_TTL:
            return json.loads(json.dumps(cached[1]))
        out = []
        for p in self.providers:
            h = p.health()
            b = self.breakers.get(p.name)
            h["circuit"] = "open" if b and b.is_open() else "closed"
            out.append(h)
        result = {
            "providers": out,
            "default_provider": self.default_provider,
            "cache_size": len(self.cache),
            "budget": {
                "cost_budget": self.daily_cost_budget,
                "cost_spent_today": self.usage_store.spent_today() if self.usage_store else 0.0,
                "cost_known": self.price_per_1k_input is not None or self.price_per_1k_output is not None,
                "request_limit": self.daily_request_limit,
                "requests_today": self.usage_store.requests_today() if self.usage_store else 0,
            },
        }
        self._health_cache = (now, result)
        return json.loads(json.dumps(result))


def build_manager_from_env(env=None, api_key: str = "", usage_store=None,
                           settings: dict | None = None) -> AIProviderManager:
    env = env or os.environ
    settings = settings or {}
    default_provider = settings.get("default_provider") or None
    manager = AIProviderManager(
        daily_cost_budget=float(settings.get("daily_cost_budget", env.get("GENZSHOP_DAILY_BUDGET", "1.0"))),
        daily_request_limit=int(settings.get("daily_request_limit", env.get("GENZSHOP_DAILY_REQUEST_LIMIT", "30"))),
        daily_input_token_limit=int(settings.get("daily_input_tokens", env.get("GENZSHOP_DAILY_INPUT_TOKENS", "60000"))),
        daily_output_token_limit=int(settings.get("daily_output_tokens", env.get("GENZSHOP_DAILY_OUTPUT_TOKENS", "24000"))),
        strict_usd_budget=str(settings.get("strict_usd_budget", env.get("GENZSHOP_STRICT_USD", "0"))).lower() in ("1", "true", "yes"),
        min_interval=float(settings.get("min_interval", "1.5")),
        cache_ttl=float(settings.get("cache_ttl", "300")),
        usage_store=usage_store,
        default_provider=default_provider,
    )
    manager.register(GenzShopProvider(
        base_url=settings.get("base_url", env.get("GENZSHOP_BASE_URL", "https://1gw.gwai.cloud")),
        model=settings.get("model", env.get("GENZSHOP_MODEL", "gemini-4-argon")),
        api_key=api_key or env.get("GENZSHOP_API_KEY", ""),
        protocol=settings.get("protocol", env.get("GENZSHOP_API_PROTOCOL", "anthropic")),
        auth_mode=settings.get("auth_mode", env.get("GENZSHOP_AUTH_MODE", "auth_token")),
        timeout=float(settings.get("timeout", "90")),
    ))
    manager.register(OllamaProvider(
        base_url=env.get("OLLAMA_BASE_URL", "http://localhost:11434"),
        model=env.get("OLLAMA_MODEL", "qwen3:1.7b"),
    ))
    manager.register(MockProvider())
    return manager
