# AFFTOOL 2.0 — AI Design System (Directive 019, Phase 05/08)

## Intelligence Blue tokens

```css
:root {
  --accent: #2563eb;      /* Intelligence Blue — primary actions, active nav */
  --soft: #dbeafe;        /* selected surfaces, chips, focus wash */
  --canvas: #f8fafc;      /* light workspace background */
  --ink: #0f172a;         /* primary text */
}
[data-theme="dark"] {
  --bg: #0b1120;          /* dark workspace */
  --accent: #60a5fa;      /* dark-mode accessible accent */
}
```

Source of truth: `public/app-shell.css`. E2E asserts `#2563eb`, `#0b1120` and `#60a5fa`; no legacy green/orange accent remains in the AI workspace.

## Workspace layout

- `.ai-workspace` is a responsive three-column shell: `.ai-side` (conversation rail), `.ai-main` (composer and messages), `.ai-result` (research/detail panel).
- `.result-hidden` and `.result-only` states keep the main reading area uncluttered while preserving a dedicated result view.
- One header, one back control and one connection badge. Duplicate chrome was removed.

## Composer and unified tool menu

A single `+` button opens seven tools:

| Tool | Status | Meaning |
|---|---|---|
| Đính kèm | `local` | Attach document/image reference as local context |
| Tìm kiếm web | `BLOCKED · chưa có web search` | Requires verified web capability |
| Sản phẩm | `READY` | Use saved local products |
| Nghiên cứu | `READY` | Use saved reports/evidence |
| Tạo ảnh | `BLOCKED · chờ capability` | Requires verified image generation |
| Quy trình | `READY` | Run existing local affiliate workflow |
| Trình duyệt | `BLOCKED · chờ pairing/capability` | Requires paired Browser Extension |

Tool status is honest: selecting a blocked tool explains the boundary and never creates a fake AI request.

## Technical detail panel

`#chat-detail-toggle` reveals model, agent, route, input tokens, output tokens and latency from `window._lastAiResult`. Data is written before the completed state transition so one click always shows the correct snapshot.

## Global search

Topbar search and Ctrl+K open one modal (`#global-search-modal`). Search is local-only, debounced 180ms, with sequence guarding against stale responses. Closing clears the topbar input.

## Acceptance evidence

- `tests/e2e/ai_workspace.spec.js` — layout, rename modal, archive via context menu.
- `tests/e2e/ai_composer_tools.spec.js` — seven tools and honest gating.
- `tests/e2e/router.spec.js`, `product_refoundation.spec.js` — Intelligence Blue tokens and sidebar labels.
- `npx playwright test` → `44 passed`.

