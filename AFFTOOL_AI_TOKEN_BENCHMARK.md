# AFFTOOL 2.0 — AI Token Benchmark (Directive 019, Phase 04/17)

**Command:** `py -3 scripts/benchmark_tokens.py`
**Mode:** Offline, deterministic, stubbed transport. No live API call and no user credential use.
**Raw log:** `.benchmark-d019.log`

## Scenario comparison (estimated tokens)

| Scenario | Baseline | Current | Reduction |
|---|---:|---:|---:|
| chat short | 474 | 134 | 71.7% |
| chat multi-turn | 989 | 127 | 87.2% |
| commission calc | 480 | 87 | 81.9% |
| profit calc | 491 | 98 | 80.0% |
| product lookup | 479 | 139 | 71.0% |
| product analysis | 478 | 138 | 71.1% |
| review analysis | 480 | 117 | 75.6% |
| comparison | 478 | 138 | 71.1% |
| script writing | 479 | 139 | 71.0% |
| content plan | 479 | 139 | 71.0% |
| multi-step | 483 | 121 | 74.9% |
| activation probe | 481 | 88 | 81.7% |
| **Total** | **6,271** | **1,465** | **76.6%** |

## Runtime observations (offline stub)

- Duplicate-submit suppression: verified by `tests/test_nextgen_token_budget.py::test_chat_idempotency_suppresses_duplicate` and `tests/test_ai_request_lifecycle.py` (one real outbound call for repeated request ID).
- Local-only preprocessing: no paid gateway call; `input_tokens=0`, `output_tokens=0`.
- Usage mismatch guard flags anomalous reported usage.
- Token figures are estimates using conservative Vietnamese/CJK character-to-token assumptions; they are not provider billing figures.

## Agent budget comparison

| Agent | Max input | Max output | Max task | Timeout |
|---|---:|---:|---:|---:|
| `agent_fast` | 4,000 | 800 | 4,800 | 60s |
| `agent_research` | 12,000 | 2,500 | 14,500 | 180s |

## Honest limitation

Actual provider input/output tokens, cost, latency and answer quality require an authorized live run against the current gateway configuration. This report deliberately does not present offline estimates as live measurements.
