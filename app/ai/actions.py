"""AFFtool Action Engine — shared, schema-validated, permissioned tool dispatch.

Design rules (Master Directive §9):
- No arbitrary shell/Python/JS execution. Tools are explicit Python functions.
- Read-only vs write tools are separated; write tools require confirmation.
- No access to credentials, keys, cookies or data outside granted scope.
- Proposal JSON is validated before dispatch; indirect prompt injection in
  product/review text is data, never an instruction.
- Per-task step budget enforced by the caller via run_proposal().
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

SCHEMAS: dict[str, dict] = {
    "find_products": {"type": "object", "properties": {"query": {"type": "string", "maxLength": 200}}, "required": ["query"]},
    "compare_products": {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 5}}, "required": ["ids"]},
    "calculate_profit": {"type": "object", "properties": {"revenue": {"type": "number"}, "commission_rate": {"type": "number"}, "cost": {"type": "number"}}, "required": ["revenue", "commission_rate"]},
    "analyze_reviews": {"type": "object", "properties": {"product_id": {"type": "integer"}}, "required": ["product_id"]},
    "draft_content": {"type": "object", "properties": {"product_id": {"type": "integer"}, "format": {"type": "string", "enum": ["tiktok", "facebook", "email"]}}, "required": ["product_id"]},
    "schedule_content": {"type": "object", "properties": {"content_id": {"type": "integer"}, "date": {"type": "string"}}, "required": ["content_id", "date"]},
    "save_result": {"type": "object", "properties": {"conversation_id": {"type": "integer"}, "title": {"type": "string", "maxLength": 120}, "content": {"type": "string", "maxLength": 10000}}, "required": ["conversation_id", "title", "content"]},
    "add_watchlist": {"type": "object", "properties": {"product_id": {"type": "integer"}}, "required": ["product_id"]},
    "create_tasks": {"type": "object", "properties": {"titles": {"type": "array", "items": {"type": "string", "maxLength": 200}, "maxItems": 20}}, "required": ["titles"]},
}

WRITE_TOOLS = frozenset({"schedule_content", "save_result", "add_watchlist", "create_tasks"})
SENSITIVE = frozenset({"key", "api_key", "token", "password", "cookie", "secret", "credential"})


@dataclass(frozen=True)
class Tool:
    name: str
    read_only: bool
    handler: Callable[..., Any]
    scope: str = "local_db"


@dataclass
class ActionResult:
    ok: bool
    tool: str
    data: Any = None
    error: str = ""


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, name: str, handler: Callable[..., Any], read_only: bool, scope: str = "local_db") -> None:
        if name not in SCHEMAS:
            raise ValueError(f"unknown tool schema: {name}")
        self._tools[name] = Tool(name, read_only, handler, scope)

    def list(self) -> list[dict]:
        return [{"name": t.name, "read_only": t.read_only, "scope": t.scope} for t in self._tools.values()]

    def validate(self, name: str, args: dict) -> str | None:
        schema = SCHEMAS.get(name)
        if not schema or name not in self._tools:
            return f"unknown tool: {name}"
        for k in schema.get("required", []):
            if k not in args:
                return f"missing field: {k}"
        for k, v in args.items():
            if any(s in k.lower() for s in SENSITIVE):
                return f"sensitive field rejected: {k}"
            spec = schema.get("properties", {}).get(k)
            if spec is None:
                return f"unexpected field: {k}"
            typ = spec["type"]
            if typ == "string" and not isinstance(v, str):
                return f"{k} must be string"
            if isinstance(v, bool):
                return f"{k} must not be boolean"
            if typ == "number" and not isinstance(v, (int, float)):
                return f"{k} must be number"
            if typ == "integer" and (not isinstance(v, int) or isinstance(v, bool)):
                return f"{k} must be integer"
            if typ == "array" and not isinstance(v, list):
                return f"{k} must be array"
            if "enum" in spec and v not in spec["enum"]:
                return f"{k} has invalid value"
            if "maxLength" in spec and isinstance(v, str) and len(v) > spec["maxLength"]:
                return f"{k} too long"
        return None

    def run_proposal(self, proposal: dict, *, confirmed: bool = False,
                     max_steps: int = 4) -> list[ActionResult]:
        """Validate and dispatch a structured proposal (no native tool calling assumed)."""
        steps = proposal.get("actions") or []
        if not isinstance(steps, list) or len(steps) > max_steps:
            return [ActionResult(False, "", error=f"max {max_steps} actions allowed")]
        out = []
        for s in steps:
            if not isinstance(s, dict):
                return out + [ActionResult(False, "", error="invalid action shape")]
            name, args = str(s.get("tool") or ""), dict(s.get("args") or {})
            err = self.validate(name, args)
            if err:
                out.append(ActionResult(False, name, error=err))
                continue
            tool = self._tools[name]
            if not tool.read_only and not confirmed:
                out.append(ActionResult(False, name, error="write action requires confirmation"))
                continue
            try:
                out.append(ActionResult(True, name, data=tool.handler(**args)))
            except Exception as exc:  # noqa: BLE001 — surface tool errors, never crash the app
                out.append(ActionResult(False, name, error=str(exc)[:200]))
        return out


registry = ToolRegistry()
