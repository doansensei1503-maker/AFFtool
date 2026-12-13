"""AI connection state machine (Directive 018 Addendum §VII).

A single, explicit state for the gateway connection. `api_key` existence is
NEVER evidence of a live connection: only a successful, non-mock, non-cached
real request with valid content and the selected model yields VERIFIED.

States:
  NOT_CONFIGURED, CONFIGURED_NOT_VERIFIED, VERIFYING, VERIFIED,
  LAST_REQUEST_FAILED, AUTH_ERROR, MODEL_NOT_ALLOWED, INVALID_REQUEST,
  RATE_LIMITED, GATEWAY_ERROR, TIMEOUT, BUDGET_EXHAUSTED, MOCK_ONLY
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

VERIFIED_STATES = {"VERIFIED"}

# User-facing connection statuses. All UI surfaces must map the authoritative
# backend `state` through this single table; mere key presence (`ai_active`) is
# never evidence of a verified connection.
CONNECTION_LABELS = {
    "NOT_CONFIGURED": "Chưa kết nối",
    "CONFIGURED_NOT_VERIFIED": "Đã lưu — chưa xác minh",
    "VERIFYING": "Đang kết nối",
    "VERIFIED": "AI sẵn sàng",
    "MOCK_ONLY": "Chưa kết nối",
    "LAST_REQUEST_FAILED": "Lỗi kết nối",
    "AUTH_ERROR": "Cần kết nối lại",
    "MODEL_NOT_ALLOWED": "Cần kết nối lại",
    "INVALID_REQUEST": "Lỗi kết nối",
    "RATE_LIMITED": "Giới hạn tốc độ",
    "GATEWAY_ERROR": "Lỗi kết nối",
    "TIMEOUT": "Lỗi kết nối",
    "BUDGET_EXHAUSTED": "Hết hạn mức",
}


def connection_label(state: str) -> str:
    """Friendly Vietnamese label for an authoritative backend state."""
    return CONNECTION_LABELS.get(state, "Lỗi kết nối")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class ConnectionEvidence:
    """The fingerprint of the configuration that was actually verified."""
    base_url: str = ""
    model: str = ""
    protocol: str = ""
    auth_mode: str = ""
    key_fingerprint: str = ""
    verified_at: str = ""
    reported_model: str = ""
    request_id: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    stop_reason: str = ""
    cache_status: str = ""
    thinking_tokens: int = 0
    reasoning_tokens: int = 0
    cached_tokens: int = 0
    reservation_state: str = ""
    profile: str = ""
    capability: str = ""

    def matches(self, other: "ConnectionEvidence") -> bool:
        return (self.base_url == other.base_url and self.model == other.model
                and self.protocol == other.protocol and self.auth_mode == other.auth_mode
                and self.key_fingerprint == other.key_fingerprint
                and bool(self.verified_at))


@dataclass
class ConnectionState:
    status: str = "NOT_CONFIGURED"
    last_check: str = ""
    last_error: str = ""
    error_class: str = ""
    evidence: ConnectionEvidence = field(default_factory=ConnectionEvidence)
    history: list[dict] = field(default_factory=list)

    def to_dict(self, *, key_configured: bool, active: bool, mock_only: bool = False,
                settings: dict | None = None) -> dict:
        return {
            "status": self.status,
            "state": self.status,
            "label": connection_label(self.status),
            "live_usable": self.status in VERIFIED_STATES and not mock_only,
            "mock_only": mock_only,
            "key_configured": key_configured,
            "active": active,
            "last_check": self.last_check,
            "last_error": self.last_error,
            "error_class": self.error_class,
            "last_verified_at": self.evidence.verified_at,
            "verified_model": self.evidence.reported_model or self.evidence.model,
            "settings": settings or {},
            "history": self.history[-20:],
        }


def state_from_probe(result, evidence: ConnectionEvidence, *, key_configured: bool,
                     active: bool, prior: ConnectionState | None = None) -> ConnectionState:
    """Derive state from a real probe RESULT. Never trusts `bool(api_key)`."""
    st = ConnectionState(last_check=_now(), evidence=evidence)
    if not key_configured:
        st.status = "NOT_CONFIGURED"
        return st
    if getattr(result, "mock", False):
        st.status = "MOCK_ONLY"
        st.last_error = "mock result cannot verify a live connection"
        return st
    if getattr(result, "ok", False):
        if not (getattr(result, "text", "") or "").strip():
            st.status = "LAST_REQUEST_FAILED"
            st.last_error = "empty content in successful response"
            return st
        st.status = "VERIFIED"
        st.evidence.verified_at = _now()
        st.evidence.reported_model = getattr(result, "model", "") or evidence.model
        st.evidence.input_tokens = getattr(result, "input_tokens", 0) or 0
        st.evidence.output_tokens = getattr(result, "output_tokens", 0) or 0
        st.evidence.latency_ms = getattr(result, "latency_ms", 0) or 0
        return st

    ec = (getattr(result, "error_class", "") or "").lower()
    status_code = getattr(result, "status", None)
    message = (getattr(result, "error", "") or "")[:300]
    st.last_error = message
    st.error_class = ec
    if "budget" in ec or "budget" in message.lower():
        st.status = "BUDGET_EXHAUSTED"
    elif status_code == 401 or (ec == "auth" and status_code != 403):
        st.status = "AUTH_ERROR"
    elif status_code == 403 or "model_not_allowed" in message.lower():
        st.status = "MODEL_NOT_ALLOWED"
    elif status_code == 400 or "bad_request" in message.lower() or "invalid_request" in message.lower():
        st.status = "INVALID_REQUEST"
    elif status_code == 429 or ec == "rate_limit":
        st.status = "RATE_LIMITED"
    elif (status_code is not None and status_code >= 500) or ec == "server":
        st.status = "GATEWAY_ERROR"
    elif ec == "timeout" or "timeout" in message.lower():
        st.status = "TIMEOUT"
    elif "config" in ec:
        st.status = "INVALID_REQUEST"
    else:
        st.status = "LAST_REQUEST_FAILED"
    return st


def config_invalidates_prior(prior: ConnectionState | None, current: ConnectionEvidence) -> bool:
    """A changed model/base/auth/key must never inherit a prior VERIFIED state."""
    if prior is None or not prior.evidence.verified_at:
        return False
    return not prior.evidence.matches(current)
