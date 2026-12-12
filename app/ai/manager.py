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
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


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


RETRYABLE = {"server", "timeout", "network"}
# How long a provider health probe result is reused (network probes are slow).
HEALTH_TTL = 30.0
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

    def record(self, ok: bool) -> None:
        if ok:
            self.failures = 0
        else:
            self.failures += 1
            self.opened_at = time.time()


# ---------------- persistent usage store ----------------
class UsageStore:
    """Persists each AI request to SQLite via a connection factory."""

    def __init__(self, conn_factory):
        self._conn_factory = conn_factory

    def record(self, result: AIResult, cost: float | None) -> None:
        try:
            conn = self._conn_factory()
            conn.execute(
                """INSERT INTO ai_usage (day, provider, model, input_tokens, output_tokens,
                   estimated_cost, ok, error) VALUES (?,?,?,?,?,?,?,?)""",
                (_today(), result.provider or "none", result.model, result.input_tokens,
                 result.output_tokens, cost if cost is not None else -1.0,
                 1 if result.ok else 0, f"{result.error_class}:{result.error}"[:300]))
            conn.commit()
        except Exception:  # noqa: BLE001 - usage logging must never break the app
            pass

    def record_external(self, provider: str, model: str, input_tokens: int, output_tokens: int,
                        cost: float | None, ok: bool, error: str = "") -> None:
        """Record a billable request made outside the manager (e.g. activation probe)."""
        try:
            conn = self._conn_factory()
            conn.execute(
                """INSERT INTO ai_usage (day, provider, model, input_tokens, output_tokens,
                   estimated_cost, ok, error) VALUES (?,?,?,?,?,?,?,?)""",
                (_today(), provider, model, input_tokens, output_tokens,
                 cost if cost is not None else -1.0, 1 if ok else 0, error[:300]))
            conn.commit()
        except Exception:  # noqa: BLE001
            pass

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
    daily_request_limit: int = 200
    min_interval: float = 1.5            # seconds between paid requests
    max_retries: int = 2
    max_concurrent: int = 1
    default_provider: str | None = None  # used when caller does not prefer one
    usage_store: UsageStore | None = None
    price_per_1k_input: float | None = None   # only if verified
    price_per_1k_output: float | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _sem: threading.Semaphore | None = None
    _last_paid_call: float = 0.0
    _rate_blocked_until: float = 0.0
    _reserved_cost: float = 0.0   # estimated cost of in-flight requests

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
        if self.price_per_1k_input is None and self.price_per_1k_output is None:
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
    def estimate_cost(self, prompt: str, max_tokens: int) -> float | None:
        """Conservative pre-request estimate (only when price is verified)."""
        if self.price_per_1k_input is None and self.price_per_1k_output is None:
            return None
        input_tokens = max(1, len(prompt) // 4)  # rough, deliberately conservative
        return round((input_tokens / 1000.0) * (self.price_per_1k_input or 0.0)
                     + (max_tokens / 1000.0) * (self.price_per_1k_output or 0.0), 6)

    def _budget_blocked(self, estimate: float | None = None) -> str | None:
        if not self.usage_store:
            return None
        if self.usage_store.requests_today("genzshop") >= self.daily_request_limit:
            return "daily_request_limit"
        spent = self.usage_store.spent_today() + self._reserved_cost
        if estimate is not None and spent + estimate > self.daily_cost_budget:
            return "daily_cost_budget"
        if spent >= self.daily_cost_budget:
            return "daily_cost_budget"
        return None

    def _rate_wait(self) -> None:
        while True:
            now = time.time()
            wait = max(self._rate_blocked_until - now, self.min_interval - (now - self._last_paid_call))
            if wait <= 0:
                return
            time.sleep(min(wait, 5.0))

    # ---- main entry ----
    def complete(self, prompt: str, prefer: str | None = None, max_tokens: int = 512,
                 use_cache: bool = True, allow_fallback: bool = True) -> AIResult:
        prefer = prefer or self.default_provider
        key = (prefer, prompt, max_tokens)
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
            if provider.paid:
                blocked = self._budget_blocked(self.estimate_cost(prompt, max_tokens))
                if blocked:
                    last = AIResult(ok=False, provider=provider.name, error=blocked,
                                    error_class="budget")
                    continue
            result = self._call_with_retry(provider, prompt, max_tokens, breaker)
            if result.ok:
                cost = self.known_cost(result) if provider.paid else 0.0
                result.cost = cost
                if self.usage_store:
                    self.usage_store.record(result, cost)
                if use_cache:
                    self._cache_put(key, result)
                return result
            if self.usage_store:
                self.usage_store.record(result, COST_UNKNOWN)
            last = result
        return last

    def _call_with_retry(self, provider, prompt, max_tokens, breaker) -> AIResult:
        last = AIResult(ok=False, provider=provider.name, error="unknown", error_class="network")
        for attempt in range(self.max_retries + 1):
            if provider.paid:
                estimate = self.estimate_cost(prompt, max_tokens) or 0.0
                with self._sem:
                    with self._lock:
                        self._reserved_cost += estimate
                    try:
                        self._rate_wait()
                        self._last_paid_call = time.time()
                        result = provider.complete(prompt, max_tokens=max_tokens)
                    finally:
                        with self._lock:
                            self._reserved_cost = max(0.0, self._reserved_cost - estimate)
            else:
                result = provider.complete(prompt, max_tokens=max_tokens)
            breaker.record(result.ok)
            if result.ok:
                return result
            last = result
            if result.error_class == "rate_limit":
                # Honour retry-after if present, else cool down. Never hammer.
                delay = 60.0
                if "retry-after=" in result.error:
                    try:
                        delay = float(result.error.split("retry-after=")[1].rstrip("s"))
                    except ValueError:
                        pass
                self._rate_blocked_until = time.time() + min(max(delay, 30.0), 300.0)
                return result
            if result.error_class not in RETRYABLE or attempt == self.max_retries:
                return result
            time.sleep(min(2 ** attempt * 1.0, 8.0))
        return last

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
        daily_request_limit=int(settings.get("daily_request_limit", env.get("GENZSHOP_DAILY_REQUEST_LIMIT", "200"))),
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
