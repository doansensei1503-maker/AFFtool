"""AI provider adapter layer.

Providers:
  - OllamaProvider    : local Qwen3 (OpenAI-ish /api/chat)
  - GenzShopProvider  : Anthropic Messages protocol at /v1/messages
  - MockProvider      : deterministic canned output, used without credentials

AIProviderManager adds: routing, retry with exponential backoff, circuit
breaker, response cache, daily budget cap and usage tracking.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

MASK = "***"


@dataclass
class AIResult:
    ok: bool
    text: str = ""
    provider: str = ""
    model: str = ""
    error: str = ""
    cached: bool = False
    input_tokens: int = 0
    output_tokens: int = 0


class BaseProvider:
    name = "base"

    def available(self) -> bool:
        return False

    def complete(self, prompt: str, max_tokens: int = 512) -> AIResult:
        raise NotImplementedError


class MockProvider(BaseProvider):
    name = "mock"

    def available(self) -> bool:
        return True

    def complete(self, prompt: str, max_tokens: int = 512) -> AIResult:
        short = prompt.strip().splitlines()[0][:80] if prompt.strip() else ""
        return AIResult(
            ok=True,
            provider="mock",
            model="mock-1",
            text=f"[MOCK AI] Không có AI thật được cấu hình. Yêu cầu: {short}",
        )


class OllamaProvider(BaseProvider):
    name = "ollama"

    def __init__(self, base_url: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.model = model

    def available(self) -> bool:
        try:
            req = urllib.request.Request(self.base_url + "/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=2):
                return True
        except Exception:
            return False

    def complete(self, prompt: str, max_tokens: int = 512) -> AIResult:
        body = json.dumps({
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"num_predict": max_tokens},
        }).encode()
        req = urllib.request.Request(
            self.base_url + "/api/chat", data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read().decode())
            return AIResult(ok=True, provider="ollama", model=self.model,
                            text=(data.get("message") or {}).get("content", ""))
        except Exception as exc:  # noqa: BLE001
            return AIResult(ok=False, provider="ollama", model=self.model, error=str(exc)[:200])


class GenzShopProvider(BaseProvider):
    """Anthropic Messages protocol (/v1/messages). Key is never logged."""
    name = "genzshop"

    def __init__(self, base_url: str, api_key: str, model: str, mode: str = "mock"):
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model = model
        self.mode = mode

    def available(self) -> bool:
        return bool(self._api_key) and self.mode != "mock"

    def complete(self, prompt: str, max_tokens: int = 512) -> AIResult:
        if not self.available():
            return AIResult(ok=False, provider="genzshop", model=self.model,
                            error="not_configured")
        body = json.dumps({
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }).encode()
        req = urllib.request.Request(
            self.base_url + "/v1/messages", data=body,
            headers={
                "Content-Type": "application/json",
                "x-api-key": self._api_key,
                "anthropic-version": "2023-06-01",
            },
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode())
            text = "".join(
                block.get("text", "") for block in data.get("content", [])
                if isinstance(block, dict) and block.get("type") == "text")
            usage = data.get("usage") or {}
            return AIResult(ok=True, provider="genzshop", model=self.model, text=text,
                            input_tokens=usage.get("input_tokens", 0),
                            output_tokens=usage.get("output_tokens", 0))
        except urllib.error.HTTPError as exc:
            return AIResult(ok=False, provider="genzshop", model=self.model,
                            error=f"HTTP {exc.code}")
        except Exception as exc:  # noqa: BLE001
            # Never include headers/key in error text.
            return AIResult(ok=False, provider="genzshop", model=self.model, error=str(exc)[:200])


@dataclass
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


@dataclass
class AIProviderManager:
    providers: list = field(default_factory=list)
    cache: dict = field(default_factory=dict)
    breaker: CircuitBreaker = field(default_factory=CircuitBreaker)
    daily_budget: float = 1.0
    spent_today: float = 0.0
    usage_log: list = field(default_factory=list)
    max_retries: int = 2

    def register(self, provider: BaseProvider) -> None:
        self.providers.append(provider)

    def _cost(self, result: AIResult) -> float:
        # Rough estimate; real pricing must come from provider docs.
        return (result.input_tokens + result.output_tokens) * 1e-6

    def complete(self, prompt: str, prefer: str | None = None, max_tokens: int = 512) -> AIResult:
        cache_key = (prefer, prompt, max_tokens)
        if cache_key in self.cache:
            cached = self.cache[cache_key]
            return AIResult(**{**cached.__dict__, "cached": True})

        ordered = sorted(self.providers, key=lambda p: 0 if p.name == prefer else 1)
        last = AIResult(ok=False, error="no_provider")
        for provider in ordered:
            if not provider.available():
                continue
            if provider.name != "mock" and provider.name != "ollama" and self.breaker.is_open():
                continue
            if provider.name == "genzshop" and self.spent_today >= self.daily_budget:
                last = AIResult(ok=False, provider="genzshop", error="daily_budget_exceeded")
                continue
            for attempt in range(self.max_retries + 1):
                result = provider.complete(prompt, max_tokens=max_tokens)
                self.usage_log.append({"provider": provider.name, "ok": result.ok,
                                       "error": result.error})
                if result.ok:
                    self.breaker.record(True)
                    if provider.name == "genzshop":
                        self.spent_today += self._cost(result)
                    self.cache[cache_key] = result
                    return result
                self.breaker.record(False)
                last = result
                if "HTTP 4" in result.error:  # 401/403/404/429: don't hammer
                    break
                time.sleep(min(2 ** attempt * 0.5, 4))
        return last


def build_manager_from_env(env=None) -> AIProviderManager:
    env = env or os.environ
    manager = AIProviderManager(daily_budget=float(env.get("GENZSHOP_DAILY_BUDGET", "1.0")))
    manager.register(GenzShopProvider(
        base_url=env.get("GENZSHOP_BASE_URL", "https://1gw.gwai.cloud"),
        api_key=env.get("GENZSHOP_API_KEY", ""),
        model=env.get("GENZSHOP_MODEL", "gemini-3.8-flash"),
        mode=env.get("GENZSHOP_API_MODE", "mock"),
    ))
    manager.register(OllamaProvider(
        base_url=env.get("OLLAMA_BASE_URL", "http://localhost:11434"),
        model=env.get("OLLAMA_MODEL", "qwen3:1.7b"),
    ))
    manager.register(MockProvider())
    return manager
