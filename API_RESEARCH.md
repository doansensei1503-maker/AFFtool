# API RESEARCH & FEASIBILITY — Phase 1 (partial, first pass)

> This is a first pass based on what can be checked from this machine. Live documentation pages
> and live API calls are marked **PENDING** where they need a network/browser check or a valid key.

---

## 1. GenzShop / Gemini Gateway

Known (historical, may be outdated):

| Field | Value |
|---|---|
| Gateway | `https://1gw.gwai.cloud` |
| Endpoint tried | Anthropic Messages API `/v1/messages` |
| Model tried | `gemini-3.8-flash` |
| Observed errors | HTTP 429 on some attempts; `/v1/models` returned Claude models; direct call with the model returned 200 once |

**What this means:** the gateway is very likely an **Anthropic-compatible gateway** that routes to
multiple backends (Claude + Gemini models) selected by the `model` field. That is a common shape for
reseller gateways. We must **verify**, not assume.

**Verification plan**
1. Read the official GenzShop docs (PENDING — user must supply the doc link or PDF).
2. With a **new, valid** key, call `GET {base}/v1/models` and record the returned model list.
3. Send one minimal `POST {base}/v1/messages` with `model=gemini-...` and inspect the response.
4. Measure quota / rate-limit headers from a 429 response.

**Design decision:** build `GenzShopProvider` speaking the Anthropic Messages protocol
(`x-api-key`/`Authorization` header + `anthropic-version`), configurable base URL and model, with a
`MOCK` mode. If verification shows OpenAI-compatible instead, we add a second protocol variant.

---

## 2. TikTok Shop Open API

References to read (PENDING network check):
- `https://partner.tiktokshop.com/docv2/page/affiliate-integration`
- Creator Affiliate product search / orders / commission / promotion links / OAuth.

Key facts to confirm: Creator vs Seller token, app approval, VN market availability, rate limits.
**Until access is granted**, use CSV import / manual capture.

---

## 3. Shopee Affiliate Open API

Reference: `https://open-api.affiliate.shopee.vn/explorer/v2`
APIs of interest: `productOfferV2`, `shopOfferV2`, `conversionReport`, `validatedReport`,
`generateShortLink`, `listItemFeeds`. Auth + quota PENDING confirmation.

---

## 4. Summary matrix (see DATA_FEASIBILITY_MATRIX.md for detail)

| Source | Have access now? | Fallback |
|---|---|---|
| GenzShop Gemini | No key (old one compromised) | Mock mode |
| Ollama local | Not installed | Heuristic/no-AI |
| TikTok Shop | Unknown / probably not | CSV / manual |
| Shopee | Unknown / probably not | CSV / manual |

**No paid API call will be made without the user's explicit go-ahead and a valid key.**
