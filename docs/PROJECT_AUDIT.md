# PROJECT AUDIT — Phase 0
**Project:** AFFILIATE INTELLIGENCE & PROFIT SYSTEM
**Brand:** MÓN ĐÁNG MUA
**Date:** 2026-12-11
**Audited workspace:** `d:\appfilate\tool`

---

## 1. Workspace state

| Item | Finding |
|---|---|
| Workspace path | `d:\appfilate\tool` |
| Contents | **Empty** (0 files / 0 folders) |
| Previous project `D:\AI-AFFILIATE-AUTOPILOT` | **Not found** on this machine |
| Git repository | None initialized in workspace |
| Existing source code | None |
| Existing database | None |
| Existing credentials in workspace | None (nothing to leak) |

**Conclusion:** There is no existing project to upgrade. The "do not rewrite the whole project" rule is
moot because there is no code. We therefore start a clean, new project in the current workspace,
following the structure proposed by the directive.

---

## 2. Environment / capabilities

| Tool | Status |
|---|---|
| OS | Windows 10.0.26300 (win32), PowerShell |
| CPU | Intel Core i5-1135G7, 4 cores / 8 threads |
| RAM | ~8 GB total |
| Disk (D:) | ~17.6 GB free |
| Git | 2.54.0 ✓ |
| Node / npm | v26.13.1 / 11.20.0 ✓ |
| Python | 3.13.6 (via `py` launcher; `python`/`pip` not on PATH) |
| Ollama | **Not installed / not running** (port 11434 timeout) |

**Implications**
- Python and Node are available → browser-less web app + Chrome extension are feasible.
- Ollama/Qwen3 is **not** currently available → Local AI provider must run in mock/fallback mode
  until Ollama is installed by the user.
- 8 GB RAM → prefer lightweight stack (no Electron, no heavy ML frameworks).
- `python` and `pip` are not on PATH; scripts must use `py -m ...`.

---

## 3. Credentials & secrets

- No API key is present in the workspace.
- The GenzShop key that appeared in a screenshot earlier is **compromised** and must be revoked /
  replaced. This project will **not** reuse it and never prints keys.
- We will build the Gemini/GenzShop adapter with a **mock mode** first.

---

## 4. Risk register

| Risk | Severity | Mitigation |
|---|---|---|
| GenzShop API gateway undocumented / unstable (429 seen before) | High | Adapter + mock mode, retry/backoff, circuit breaker, budget cap |
| TikTok Shop / Shopee API access not granted for VN market | High | CSV import, manual capture, user-assisted capture; providers are abstractions |
| Ollama not installed (no local AI) | Medium | Fallback to heuristic analysis when AI unavailable |
| 8 GB RAM | Medium | Lightweight Python + SQLite, no heavy deps |
| `python`/`pip` not on PATH | Low | Use `py -m pip`, document in README |
| Long single-session scope (7 phases) | Medium | Work phase by phase, checkpoint with Git, update docs |

---

## 5. Decision

Proceed with **Phase 1 (API feasibility)** next, while the empty workspace becomes the root of a new
project. Stack (provisional, to be confirmed in Phase 3):

- Backend: Python + Flask (lightweight, matches previous project experience), SQLite.
- Frontend: HTML/CSS/vanilla JS (light), served by Flask.
- AI: Provider adapter (Ollama local / GenzShop Gemini / mock).
- Extension: Manifest V3, JavaScript.

No files were deleted or overwritten during Phase 0.
