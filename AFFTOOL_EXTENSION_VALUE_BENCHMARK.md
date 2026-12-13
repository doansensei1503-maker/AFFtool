# AFFTOOL_EXTENSION_VALUE_BENCHMARK.md

## 1. Purpose

Define a repeatable product-value benchmark for identical affiliate tasks with and without AFFtool Browser Copilot. Targets below are acceptance goals, **not measured achievements**.

## 2. Method

- Same task, same product set, same output quality rubric in both arms.
- **Without extension**: user works in browser tabs plus AFFtool Desktop screens, manually copying fields and switching modules.
- **With extension**: user stays on the marketplace/social page and uses Side Panel actions; Core handles AI/orchestration behind the scenes.
- Record: wall-clock time, clicks, tab/app switches, manually typed fields, AI requests, token usage, task success, output quality.
- Quality rubric: factual fields traceable to page source; no invented commission/sales/score; output contains requested hook/caption/CTA/script/hashtags/channel fit; affiliate link is the user-supplied official link; saved result links to correct product/task.

## 3. Workflow 1 — Save one product and Affiliate link

| Metric | Without extension | With extension | Target |
| --- | --- | --- | --- |
| Time | Measure | Measure | ≥50% reduction |
| Actions/clicks | Measure | Measure | ≥50% reduction |
| Tab/app switches | Measure | Measure | Near zero for capture/save |
| Manual fields | Name, price, ID, URL, link retyped | User pastes only official affiliate link; page fields prefilled | No re-entry of readable fields |
| AI requests | 0 expected | 0 expected | No AI call |
| Success | Product + link in Core | Product + link in Core via outbox/idempotency | Both succeed |

## 4. Workflow 2 — Create one Facebook post

| Metric | Without extension | With extension | Target |
| --- | --- | --- | --- |
| Time | Measure | Measure | ≥50% reduction |
| Actions/clicks | Measure | Measure | ≥50% reduction |
| Tab switches | Browser ↔ Content Studio | Stay on page; Side Panel | No desktop switch |
| Manual fields | Product brief retyped | Snapshot/context reused | No re-entry |
| AI requests | 1 | 1 (Fast Assistant) | No duplicate generation |
| Quality | Rubric | Rubric | Equal or better |

## 5. Workflow 3 — Create a TikTok script

| Metric | Without extension | With extension | Target |
| --- | --- | --- | --- |
| Time | Measure | Measure | ≥50% reduction |
| Actions/clicks | Measure | Measure | ≥50% reduction |
| Manual fields | Product/angle retyped | Channel-aware generate from context | No re-entry |
| AI requests | 1 | 1 (`agent_fast`) | Research only on explicit selection |
| Output | Hook, caption, CTA, script, hashtags | Same + source-bound context | Equal or better |

## 6. Workflow 4 — Compare five products

| Metric | Without extension | With extension | Target |
| --- | --- | --- | --- |
| Time | Measure | Measure | ≥50% reduction |
| Actions/clicks | Measure | Measure | ≥50% reduction |
| Manual fields | Five products entered | User selects five open tabs | No manual entry |
| AI requests | Often 1+ | 0 (local arithmetic) | Zero when arithmetic suffices |
| Output | Manual table | Structured table with price spread/min/max, missing fields | Equal or better |

## 7. Workflow 5 — Prepare multi-product promotion content

| Metric | Without extension | With extension | Target |
| --- | --- | --- | --- |
| Time | Measure | Measure | ≥50% reduction |
| Actions/clicks | Measure | Measure | ≥50% reduction |
| Manual fields | Multiple briefs retyped | Selected context reused | No re-entry |
| AI requests | 1 per product, often duplicated | Core-orchestrated, single-flight per request | No redundant calls |
| Output | Separate drafts | Review + save/copy + publishing package per channel | Equal or better |

## 8. Measurement instrumentation already present

- Core `/api/ai/usage` and `ai_request_ledger` give AI request and token counts.
- Extension outbox and capture responses show created vs duplicate-suppressed writes.
- Compare handler reports selected/read/failed tabs, missing fields, source, timestamp, and "số học local, không gọi AI".
- ChatSession emits request/task/conversation IDs and token totals in the status text.
- E2E suite verifies no implicit AI calls on opening workspaces/chat/settings and single outbound request per question.

## 9. Current status of targets

| Target | Status |
| --- | --- |
| ≥50% fewer actions in supported workflows | TARGET — not measured with live users |
| No re-entry of already readable fields | PASS by design + E2E; live marketplace measurement BLOCKED |
| No desktop opening for ordinary tasks | PASS by architecture + E2E fixture; live marketplace BLOCKED |
| No AI when not needed | PASS by design/tests for comparison and opportunity; live end-to-end timing BLOCKED |
| Equal or better output quality | TARGET — requires side-by-side human/live rubric run |

## 10. Conclusion

The benchmark is fully specified and instrumentable with existing Core/extension telemetry. Numeric improvement claims are deliberately withheld: no fixture, mock, or local E2E result is substituted for a real-user timed comparison on authenticated marketplaces.
