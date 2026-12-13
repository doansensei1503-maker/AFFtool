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
## Final build verification (recorded)

- Final commit: `f74fc08` (`feat(ai): Directive 019 dual agents, workspace, audit fixes and deliverables`).
- Rebuild command: `py -3 scripts/build_desktop.py` → exit 0, 148 files hashed.
- Rebuilt `dist/AFFtool/AFFtool.exe`: SHA256 `340F93EB196D5F7DFDF46D79710C30F922021C83C6152B1CEA4C5FF835BD6ED1`, size 7,170,938 bytes.
- Installed/running `C:\Users\Lapto\AppData\Local\Programs\AFFtool\AFFtool.exe`: SHA256 `0778DBD462E71A95DF3F2F90F033B62CFF7D81369FDEE087E3A0B14E19435FDA`, unchanged; PID 832 preserved.
- Smoke test of rebuilt bundle on loopback `http://127.0.0.1:5010/api/health`: HTTP 200, `status=ok`, `database.writable=true`, version `1.0.0-rc1`; process stopped cleanly after the probe.
- User DB `%LOCALAPPDATA%\AFFtool\affiliate.db`: length 315,392 bytes, last modified `2026-12-14 02:08:21` before and after build/verification.
