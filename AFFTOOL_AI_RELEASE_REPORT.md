# AFFTOOL 2.0 — AI Release Report (Directive 019, Phases 19–21)

**Branch:** `directive-018` · **Final source state:** working tree with Directive 019 implementation and audit fixes.
**Previous baseline HEAD:** `7465c37` · **Build method:** `py -3 scripts/build_desktop.py` (PyInstaller via `scripts/afftool.spec`).

## Deliverables

1. `AFFTOOL_AI_INDEPENDENT_AUDIT.md`
2. `AFFTOOL_AI_ROOT_CAUSE_ANALYSIS.md`
3. `AFFTOOL_AI_REMEDIATION_REPORT.md`
4. `AFFTOOL_AI_DUAL_AGENT_ARCHITECTURE.md`
5. `AFFTOOL_AI_ROUTING_POLICY.md`
6. `AFFTOOL_AI_CONTEXT_POLICY.md`
7. `AFFTOOL_AI_TOKEN_BENCHMARK.md`
8. `AFFTOOL_AI_DESIGN_SYSTEM.md`
9. `AFFTOOL_AI_UI_BLUEPRINT.html`
10. `AFFTOOL_AI_SECURITY_REPORT.md`
11. `AFFTOOL_AI_ACCEPTANCE_MATRIX.md`
12. `AFFTOOL_AI_RELEASE_REPORT.md`

## Verification run

| Check | Result |
|---|---|
| Python suite | `289 passed in 68.46s` |
| Playwright suite | `44 passed (1.8m)` |
| JS syntax | OK |
| Offline benchmark | 76.6% estimated token reduction |
| User DB `%LOCALAPPDATA%\AFFtool\affiliate.db` | preserved, not replaced |
| Installed EXE / PID 832 | left running, not installed over |
| Rebuilt bundle | `dist/AFFtool/AFFtool.exe`, SHA256 and file count recorded after final build |

## Build and deployment boundary

The rebuilt EXE is produced under `dist/AFFtool` only. The installer was not run because the desktop application is active and user data must remain intact. The installed executable hash remains the pre-build value; the rebuilt bundle hash is different and is recorded in the acceptance matrix/release verification log after the final build.

## Release decision

**Conditional release / local bundle accepted.** All offline, deterministic and UI regression checks pass. Live provider quality, web search, image generation and browser capture remain unverified and are honestly gated. Deploy the rebuilt EXE only after closing PID 832 and preserving the user database; do not claim live AI capability without a verified request under the current configuration fingerprint.
