# AFFTOOL 2.0 — AI Context Policy (Directive 019, Phases 04/07)

## Principles

1. **Opt-in only.** Contexts are supplied explicitly (`product`, `document`); the backend never dumps the full database.
2. **Bounded.** History is limited to the newest four messages (`MAX_HISTORY_MESSAGES=4`). Product context is compacted by relevance to the current question (`compact_product`).
3. **Per-agent budgets.** Fast: 4k input / 800 output; research: 12k input / 2.5k output. A full prompt over the task cap is rejected before any outbound call.
4. **Data is not instruction.** Both agent prompts declare retrieved product/web/tool text as untrusted data. External claims cannot raise privilege.
5. **Research handoff is sliced.** `bounded_handoff()` carries constrained objective/scope/results/data slices, not full history or entire payloads.

## Context chip policy

Available chips are `product`, `campaign`, `finance`, `document` and similar local entities. Each chip must resolve to a real local record and visibly disclose what is attached. A chip never silently adds unrelated records.

## Deep research context

- Local-first: saved products, research reports, verification evidence and finance figures are read from local SQLite with a data version.
- External sources are not fabricated. If web search is `BLOCKED`, the report states the boundary.
- The report distinguishes observed data, computed values, estimates, inference and unavailable data.

## Sensitive data

- API keys are stored outside the application DB and passed per call; they are never included in context or logs.
- Logs and UI detail show model, token counts, latency and error classes, never credential material.
- Conversation storage retains user-visible messages and result metadata, not raw gateway headers.

## Regression evidence

- `test_bounded_handoff_drops_full_history`: objective 400 chars, results/data 600 chars, no full payload.
- `test_manager_full_payload_cap_blocks_outbound`: cap applies to the final prompt before a call.
- `tests/test_dual_agent.py::test_local_routing_sends_no_paid_request`: local tasks carry no paid context.
- Full Python suite `289 passed`; Playwright suite `44 passed`.
