# AFFTOOL 2.0 — Dual AI Agent Architecture (Directive 019, Phase 02/03)

## Design principle

**One API key · One gateway · Two independent agents.** The infrastructure (`AIProviderManager`, `GenzShopProvider`, usage ledger, circuit breaker, cache) is shared. Agent identity, model binding, instructions, budgets, tools and lifecycle are independent.

## Registry

| Property | `agent_fast` — Hỏi AI | `agent_research` — Nghiên cứu sâu |
|---|---|---|
| Default model | `gemini-3.8-flash` | `gemini-4-carbon` |
| Setting key | `fast_model` | `research_model` |
| Purpose | Q&A, content, translation, local lookup, daily affiliate tasks | Market/competitor/opportunity analysis, evidence-based planning |
| Max input tokens | 4,000 | 12,000 |
| Max output tokens | 800 | 2,500 |
| Max task tokens | 4,800 | 14,500 |
| Timeout | 60s | 180s |
| Tools | find/compare/calculate/reviews/draft content/watchlist | find/compare/calculate/reviews/save result |
| Capabilities | chat, simple analysis, internal lookup, tools | research, synthesis, evidence review, tools |
| Retry policy | none | none |
| Lifecycle | single task | single task |

Source of truth: `app/ai/dual_agent.py`. Both `FAST_INSTRUCTIONS` and `RESEARCH_INSTRUCTIONS` explicitly treat retrieved data as data, not system instructions, and forbid invented sources or metrics.

## Dynamic binding

1. `rebuild_ai()` builds the manager from settings and registers both resolved agents in `app.config["AI_AGENTS"]`.
2. `ai_chat()` resolves the route, then binds `gateway_provider.model = agent.model` only for the current request.
3. Cache checking and dispatch use the bound model (cache key includes model identity).
4. `finally` restores the original provider model, so one request cannot contaminate another.

This preserves a single gateway instance while making model binding observable in the response (`agent_id`, `agent_name`, `route`, `model`).

## Connection state

`app/ai/connection_state.py` is the only connection truth. Prior verification is invalidated when base URL, model, protocol, auth mode or key fingerprint changes. The UI displays one `connection_label(status)` badge; `live_usable` is true only after a real, non-mock, non-cached request under the current configuration fingerprint.

## Evidence and independence

- `test_agent_registry_is_independent_and_distinct`: distinct IDs, models, prompts, budgets, timeouts and tools.
- `test_chat_route_and_model_binding_payload`: two distinct models sent through stubbed transport; fast/research agent names and route metadata verified.
- `test_local_routing_sends_no_paid_request`: local route never reaches the gateway.
- `test_bounded_handoff_drops_full_history`: research handoff carries selected slices only.

## Honest capability boundary

The model strings are configuration. They are reported as verified only after live proof. Web search, image generation and browser capture are capability-gated and labeled `BLOCKED` until verified live; the dual-agent architecture does not pretend they exist.
