# AFFTOOL 2.0 — AI Routing Policy (Directive 019, Phase 04)

## Zero-token rule

Routing is performed by local rule/regex and explicit UI mode only. **No LLM call is used to choose an LLM.** Every route decision reports `llm_calls_for_routing: 0`.

## Decision table

| Input | Execution | Agent | Rationale |
|---|---|---|---|
| `/calc …` or pure arithmetic expression | `LOCAL` | none | Pure calculation in code |
| `tính `, `hoa hồng `, `commission `, `lợi nhuận `, `roi ` | `LOCAL` (or bounded hybrid) | none / fast | Deterministic local SQL/arithmetic first |
| `tìm sản phẩm`, `tra cứu sản phẩm`, `sắp xếp`, `lọc`, `thống kê`, `đếm`, `trùng sản phẩm` | `LOCAL` | none | Local product SQL and pure functions |
| `Viết caption`, dịch thuật, hỏi đáp, tóm tắt ngắn | `FAST` | `agent_fast` | Daily affiliate work; 4k input / 800 output budget |
| `nghiên cứu`, `phân tích đối thủ`, `chiến lược`, `đánh giá thị trường`, `deep research` or mode `deep_research` | `RESEARCH` | `agent_research` | Evidence pipeline; 12k input / 2.5k output budget |
| Mode `image` | `IMAGE` | none | No verified image capability → UI `BLOCKED` |
| Mode `chat` without local/research hints | `FAST` | `agent_fast` | Safe default for daily assistant work |

`LOCAL_HINTS` and `RESEARCH_HINTS` are ordered; explicit mode wins over ambiguous text. Tool selection from the `+` menu changes mode/prompt without creating an AI request (E2E `ai_composer_tools.spec.js`).

## Local-first calculation

Local execution uses SQL/pure Python in `app/ai/task_router.py` (`local_query`, `try_local`) and finance/analytics endpoints. It never calls the paid gateway merely to compute revenue, commission, ranking, deduplication or filtering.

## Model binding after routing

Only after a route selects an agent does `ai_chat()` bind that agent's model on the single gateway, check cache under that model identity, dispatch one completion, and restore the original model in `finally`.

## Audit surface

The API response and UI detail panel show `agent_id`, `agent_name`, `execution`, `reason`, `tool_hints`, `mode` and `llm_calls_for_routing`. This makes the zero-token routing claim independently checkable.

## Regression evidence

`tests/test_dual_agent.py` asserts:
- local arithmetic and commission → `execution=LOCAL`, zero paid calls;
- short content → `agent_fast`;
- deep research mode → `agent_research`, `execution=RESEARCH`;
- image mode → `execution=IMAGE`, `agent_id=None`.
