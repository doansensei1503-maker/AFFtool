# AFFTOOL 2.0 — Independent Audit Baseline

**Audit start (UTC+7):** 2026-12-13 21:36  
**Repository:** `D:/appfilate/tool` (existing project; no new project created)  
**Branch:** `directive-018`  
**Method:** local git objects, working tree, installed EXE hash, live health endpoint, source inspection. No user data was deleted and no remote content was overwritten.

## 1. Git reconciliation

| Item | Evidence |
|---|---|
| Initial local HEAD | `a1130aea1ce768e626f160013ce872afb1155b6c` (`a1130ae`) |
| `origin/directive-018` / remote HEAD | `3682548fee9d315160130f5a859cdf094bf2f589` (`3682548`) |
| Upstream tracking | `origin/directive-018` at `3682548`; local branch **ahead 5, behind 0** |
| Unpushed commits | `683e9d9` feat AI 2.0 state/UX; `2259a7b` fix tablet overflow; `a56f35a`, `7d69c1f` visual evidence; `a1130ae` docs |
| Delta | 23 files, +1565/-111: `app/__init__.py`, `app/ai/connection_state.py`, `public/index.html`, `public/app-shell.css`, AI 2.0 report, visual evidence |
| Tracked working-tree changes | None at audit start |
| Untracked files | 50+ generated logs and screenshots (`*.log`, `evidence/ai2-visual/*`) — inspect before any cleanup; no deletion performed |
| Other local branches | `master` `69aa6dc`, `directive-016` `980df69`; not merged into this baseline |

**Conclusion:** the Cursor checkpoint `a1130ae` is real and contains 5 legitimate commits not present on the audited remote checkpoint. The independent audit's `3682548` is the remote baseline; the difference is exactly the AI 2.0 connection/UX batch above. No reset/overwrite was performed; both checkpoints are reconciled in this document.

## 2. Runtime / installer reconciliation

| Item | Evidence |
|---|---|
| Running process | `AFFtool.exe`, PID 832, path `C:\Users\Lapto\AppData\Local\Programs\AFFtool\AFFtool.exe` |
| Health endpoint | `http://127.0.0.1:5010/api/health` → HTTP 200, `{"status":"ok","database":{"status":"ok","writable":true},"version":"1.0.0-rc1","ai":{"providers":["genzshop","ollama","mock"],"active":null}}` |
| Installed EXE SHA256 | `0778DBD462E71A95DF3F2F90F033B62CFF7D81369FDEE087E3A0B14E19435FDA` |
| Local build EXE SHA256 (`dist/AFFtool/AFFtool.exe`) | identical hash — installed binary matches local build |
| Build provenance | binary was built from the AI 2.0 batch and installed via `scripts/install_windows.ps1` (per prior evidence); source of truth still verified by hash only, reproducible build pending |
| UI/version metadata | health reports `1.0.0-rc1`; version is not evidence of acceptance level |

## 3. Prior claims requiring independent re-verification

- Prior report (`docs/AFFTOOL_AI_2.0_COMPLETION_REPORT.md`) claimed 276/276 pytest passed and 32/32 visual probes. This audit treats those claims as **unverified until re-run**.
- Prior report admits live provider calls = 0; therefore **no live service verification** for model discovery, capability, token benchmark or image generation exists.
- Claimed AI state fix must be re-tested: source inspection shows `/api/ai/chat` returns a successful real response without persisting/updating connection state; `/api/ai/verify` and `/api/ai/test` are the only state writers. This is a P0 candidate pending reproduction.
- Windows process safety: `scripts/run_server.py` still contains `os.kill(pid, 0)`; prior desktop guard uses a Win32 mutex. P1 candidate (PID reuse / wrong-process risk).

## 4. Scope and status convention

Modules in audit scope: desktop shell/installer, frontend, backend/API, DB/migrations, AI provider/orchestration, background workers, extension, marketplace capture, Product Intelligence, Market Research, Content Studio, Campaign, Finance, Dashboard, Work Log, Tasks, Settings, Search, import/export, backup/restore, security, tests/docs.

Status labels used in later reports: PASS (evidence), PARTIAL, FAIL, BLOCKED (external prerequisite missing), NOT TESTED. Code verified ≠ automated test verified ≠ runtime verified ≠ live verified ≠ production acceptance.

Baseline established; remediation and regression evidence follow in `AFFTOOL_2.0_FULL_AUDIT_REPORT.md` and `AFFTOOL_2.0_REMEDIATION_REPORT.md`.
