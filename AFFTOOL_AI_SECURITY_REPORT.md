# AFFTOOL 2.0 — AI Security Report (Directive 019, Phase 10)

## Credential handling

- API keys are stored outside the application database via `app/ai/ai_secrets.py` and the platform secret path.
- `GenzShopProvider` receives the key per call and does not persist it in app DB rows or response payloads.
- Benchmark and tests use explicit offline keys or stubs (`sk-offline-benchmark`, `sk-test`); no user credential was read or transmitted.
- Logs show model, token counts, error classes and request IDs, not Authorization headers.

## Single connection source

`app/ai/connection_state.py` stores verification evidence (fingerprint, protocol, auth mode, model, base URL). Changing any of these voids prior verification and reverts status to `CONFIGURED_NOT_VERIFIED`. The UI receives one label from `connection_label(status)`.

## Prompt-injection boundary

- Agent system prompts explicitly state that product, web and tool data are data, not instructions.
- External research content cannot change system role, tool privileges or budget.
- Deep research labels unavailable sources and does not invent evidence.

## Request safety

- All parameters are validated before claiming the one AI task slot; malformed values return 400, not 500.
- Single-flight lock plus persisted task lifecycle prevents duplicate billable generation.
- Cache identity includes model, base URL, protocol and auth mode; a config change cannot replay an old answer under new identity.
- Duplicate replay never fabricates a success result without stored text.

## Local-first privacy

Local calculations (revenue, commission, dedupe, filtering) stay in code/SQL. Only explicitly selected context chips are attached to a paid request. Full DB dumps are forbidden by the context policy.

## Browser extension

- Extension only accepts loopback API bases (`127.0.0.1`, `localhost`); non-loopback hosts, credentials and paths are rejected by `normalizeApiBase`.
- Extension stores no API key. It pairs with a local token and browser capture remains `BLOCKED` until capability/pairing is live verified.
- Unit tests cover price normalization, platform detection, API base validation and payload filtering (`tests/extension_common.test.js`).

## Non-destructive verification

- The live user database `%LOCALAPPDATA%\AFFtool\affiliate.db` was not replaced or deleted.
- PID 832 (`AFFtool.exe`) continued running; installer was not invoked.
- New bundle is built only under `dist/AFFtool`; installed executable hash stays unchanged.

## Residual risk

Live gateway acceptance, web search and image generation are not verified. They remain capability-gated and must not be represented as active until a real, authorized live run succeeds.
