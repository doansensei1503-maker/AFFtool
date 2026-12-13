# Provider capability discovery — GenzShop/GWAI package

Date: 2026-12-13 · Used only official/public documentation. No paid generation call was made.

## Sources

- GenzShop Gemini guide: https://genzshop.vn/vi/huong-dan/gemini
- GenzShop CLI setup (official linked Notion): https://app.notion.com/p/H-ng-d-n-s-d-ng-API-GEMINI-3f81eac1481a80f09a96c32d289216ae
- GenzShop Harness setup (official linked Notion): https://app.notion.com/p/H-ng-d-n-s-d-ng-API-Gemini-427ad4c1a07180aaa772d4be3991a259
- Google Gemini image generation docs: https://ai.google.dev/gemini-api/docs/image-generation
- Google Cloud Gemini 4 Carbon model docs: https://docs.cloud.google.com/gemini/platform/models/gemini/4-carbon

## Verified current package configuration

GenzShop's official guide documents an Anthropic-compatible CLI setup:

- Base URL: `https://1gw.gwai.cloud`
- Credential: `ANTHROPIC_AUTH_TOKEN` / `sk-...` obtained from GenzShop account orders
- Documented model IDs for harness: `gemini-3.8-flash`, `gemini-4-argon`,
  `gemini-4-carbon`, `gemini-4-hydrogen`, `gemini-4-neon`
- CLI defaults include `gemini-4-carbon`

AFFtool's stored configuration matches this family: base URL `https://1gw.gwai.cloud`,
model `gemini-4-carbon`, protocol `anthropic`, auth mode `api_key`.

## Capability matrix

| Capability | Evidence | AFFtool status |
|---|---|---|
| Text generation | Documented Anthropic-compatible endpoint and model IDs | SUPPORTED via current AI Core |
| Image understanding (input) | Gemini 4 Carbon docs list image input only; not output | NOT VERIFIED on the GWAI gateway schema; do not claim live |
| Text-to-image | Google Gemini API has Nano Banana image models, but GenzShop GWAI docs do not list any image model or endpoint | NOT VERIFIED / BLOCKED for this package |
| Image editing | Google docs list Nano Banana 3 editing, but not exposed by GenzShop GWAI docs | NOT VERIFIED / BLOCKED |
| Reference images | Google docs allow up to 14 references on some models; not documented on GWAI plan | NOT VERIFIED |
| Aspect ratio / resolution controls | Google image models support configurable output on some models; not documented on GWAI plan | NOT VERIFIED |
| Quota / credit retrieval | GenzShop docs point to account orders page; no public quota API documented | NOT VERIFIED; never display fabricated credit |
| Cancellation | No documented generation job cancellation endpoint for GWAI | Treat as UNKNOWN after frontend cancel; keep reservation |
| Usage accounting | AFFtool local `ai_usage` remains authoritative | SUPPORTED locally |

## Decision

Do not assume `gemini-4-carbon` can generate images: official model docs classify it as
text output with image input only. Do not probe or batch-test candidate image endpoints
with paid generation. Do not copy Cursor activation credentials.

The Connection Manager will expose capability status from this matrix. Image mode will
expose local zero-AI tools (crop, resize, compress, format conversion, thumbnail,
Creative Brief builder, attachment management) and clearly mark outbound image
generation as NOT VERIFIED until a supported model/endpoint is documented or explicitly
approved for testing.

No new AI Manager, provider, database or bypass of the single global budget is needed.
