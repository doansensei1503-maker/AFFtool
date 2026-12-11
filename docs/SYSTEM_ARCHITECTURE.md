# SYSTEM ARCHITECTURE

```
                 ┌─────────────────────────────────────────────────┐
                 │                 Chrome Extension (MV3)          │
                 │ popup / side panel / background service worker  │
                 │  capture · quick analysis · watchlist           │
                 └───────────────┬─────────────────────────────────┘
                                 │ localhost HTTP + pairing token
                 ┌───────────────▼─────────────────────────────────┐
                 │              Flask app (127.0.0.1:5000)         │
                 │  REST API  ·  dashboard (public/)                │
                 ├──────────────┬───────────────┬──────────────────┤
                 │  Product     │  Scoring      │  Profit /        │
                 │  Import/CSV  │  Engine       │  Experiment      │
                 ├──────────────┴───────────────┴──────────────────┤
                 │            AI Provider Manager                  │
                 │  router · retry/backoff · circuit breaker ·      │
                 │  cache · budget cap · usage tracker             │
                 │   ├─ GenzShopProvider (Anthropic /v1/messages)  │
                 │   ├─ OllamaProvider (local Qwen3)                │
                 │   └─ MockProvider (no key)                      │
                 ├─────────────────────────────────────────────────┤
                 │            SQLite (data/affiliate.db)            │
                 │  products · experiments · commission_ledger ·   │
                 │  ai_usage · watchlist                           │
                 └─────────────────────────────────────────────────┘
```

## Nguyên tắc
- **Local-first**, nhẹ (8 GB RAM), không phụ thuộc framework nặng.
- **Provider adapter**: AI và commerce data tách biệt; thêm provider = thêm class.
- **Provenance**: mọi record có source, source_url, collected_at, data_status, confidence.
- **Không bịa dữ liệu**: scoring chỉ dùng input có thật, trọng số còn lại được tái chuẩn hóa,
  confidence báo riêng.
- **An toàn chi phí**: budget cap ngày, cache, circuit breaker, không retry vô hạn.
- **Không credential trong code/extension**: key chỉ đọc từ `.env`/env.

## Data flow
CONNECTOR (CSV/Extension/API) → VALIDATION (`importer.parse_row`) → NORMALIZATION (schema) →
PROVENANCE → PRODUCT DB → SCORING (`scoring.score_product`) → AI ANALYSIS (`manager.complete`).
