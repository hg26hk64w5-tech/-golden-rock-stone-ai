# Golden Rock Stone AI — guide for Claude Code

FastAPI web app (app version in `main.py`) for stone cladding shop drawings: PDF analysis,
panelization, SVG/DXF sheets, the GRES guarded generation engine, login/roles, and the
GoldenRockBridge AutoCAD add-in (`GRLOGIN`, `GRPICKWALL`, `GRPICKOPENING`, `GRDETAILS`).
The add-in is built elsewhere; only the binary (`GoldenRockBridge.dll`) lives here.
Deployed on Railway from the `Dockerfile` (`railway.toml`, health check `/health`).

## Run and test

Python 3.11 or 3.12, plus Poppler (`pdftotext`) on PATH.

```bash
pip install -r requirements-dev.txt
python -m unittest discover                        # root suite (app, cladding, drawing, auth, picks)
python -m unittest discover -s gres_engine         # GRES engine suite
uvicorn main:app --port 8133
```

CI (`.github/workflows/gres.yml`) runs **both** suites on Python 3.11 and 3.12, an
errors-only `ruff` lint, and a Docker build + `/health` check. Tests inside `gres_engine/`
import their modules top-level (`from guarded_draftsman import ...`): run them with
`-s gres_engine` or from inside that folder, never one by one from the root.

## Map: project part → tool / skill to use

| Part of the project | Files | Use |
|---|---|---|
| Stone detailing (sections, corners, crowns, sills, base) | `gres_engine/project_details.py`, `drawing_engine.py`, `gres_engine/test_*_detail.py` | Skill **golden-rock-stone-detailing** (drafting method) + project skill **add-gres-detail** (code workflow) |
| Facade workflow: architect drawings → frame layout → numbering → ordering / fabrication lists | `cladding.py`, `slab_nesting.py`, `gres_picks.py`, `gres_engine/` | Skill **stone-facade-design-workflow** |
| RFI / open-items list for the consultant | plan or GRES output | Project skill **rfi-report** |
| Before merging into `main` | — | Project skill **/release-check** |
| Deployment, logs, variables, volume | `Dockerfile`, `railway.toml` | **Railway MCP** (see below) |
| 3D massing / facade model | `gres_engine/architectural_massing_v290.py` output | **Trimble SketchUp MCP** (`build_model`, `save_model`) |
| Library / API facts (FastAPI, pydantic, ezdxf, uvicorn) | `requirements*.txt` | **Context7** before writing code against a library |
| Sending drawings / RFIs / approval notices to the client or consultant | — | **Gmail MCP**; draft first, send only when the user says so |
| Reports, review notes, RFI lists for others | `*_AR.md`, `TEST_REPORT.md` | **Claude Docs / Artifacts** (publish and give the link) |
| PDFs (architect sets, preliminary details) | `fixtures/`, `*.pdf` | Skill **anthropic-skills:pdf** |
| Fabrication / ordering schedules as Excel | — | Skill **anthropic-skills:xlsx** |
| Charts of quantities / yield | — | Skill **dataviz** |
| Code changes | everything | Skills **test-driven-development**, **code-review**, **security-review** (auth) |

## Layout

- `main.py`: app, upload/analyse/plan/DXF routes. `gres_routes.py`: `/api/gres/...` (approvals, shop drawing, picks).
- `analyzer.py`: PDF text evidence via `pdftotext -bbox`. `cladding.py`: wall planning. `drawing_engine.py`: sheets S01–S04, SVG + DXF layers.
- `auth.py` + `AUTH_SPEC.md`: login, roles (engineer/reviewer/admin), AutoCAD `grk_` keys.
- `gres_models.py`, `gres_picks.py`, `gres_approval_store.py`: GRES submission/approval data.
- `gres_engine/`: shop-drawing engine. `guarded_draftsman.generate()` is the entry point; `project_details.py` holds the typical details (corner, base, ...); `draftsman_core/` is the shared core. Files named `*_v2NN.py` are preserved engine versions: extend, don't rewrite.

## Project automations (`.claude/`, `.mcp.json`, `.github/`)

- Hook `SessionStart` (`.claude/hooks/session-start.sh`): installs `requirements-dev.txt`
  in cloud sessions so both test suites run.
- Hook `PreToolUse` (`.claude/hooks/protect-files.py`): blocks edits to `*.dll`, `*.zip`,
  `*.pdf`, `data/`, and writing `GR_SECRET_KEY` / `GR_ADMIN_PASSWORD` values into files.
- Hook `PreToolUse` (`.claude/hooks/guard_writes.py`): blocks writing `data/` or `.env`, and
  `git add` / `git commit` of `data/`, `.env` or a **new** `.zip`/`.dll`/`.pdf`.
- Hook `PostToolUse` (`.claude/hooks/run_related_tests.py`): after each `.py` edit runs the
  matching test (`X.py` -> `test_X.py`; other `gres_engine/` files -> that whole suite). A
  failure is reported back to you: fix it, don't work around it.
- Skills: `/release-check`, `rfi-report`, `add-gres-detail`.
- Agents: `drawing-rules-reviewer` (drawing / cladding / GRES changes), `gres-rules-reviewer`
  (all project rules incl. uploads, auth, private data, tests), `auth-security-reviewer`
  (auth, approvals, routes, uploads).
- MCP `playwright` (`.mcp.json`): open and screenshot the app pages and SVG sheets.
- Workflow `.github/workflows/smoke.yml`: after each push to `main` waits until production's
  `/health` reports that commit, then checks login enforcement; also daily and on demand.

## Railway

- Project `Golden Rock Stone AI` (id `6a25dd30-0692-43a2-b263-a0b636194696`), environment
  `production` (`d335c290-7d0d-4cef-806e-1c20da1ce2b3`), service `golden-rock-stone-ai`
  (`17fcd1e3-248b-4502-aac1-c611723004ce`).
- Source: this repo, branch `main` (auto-deploys on push to `main`). Domain:
  `golden-rock-stone-ai-production.up.railway.app`. Health check `/health` (also reports the
  deployed commit from `RAILWAY_GIT_COMMIT_SHA`). The service sleeps when idle.
- Volume `golden-rock-data` mounted at `/app/data` (users, approvals) — never delete it.
- Variables: `GR_SECRET_KEY` (required). `GR_ADMIN_EMAIL`, `GR_ADMIN_PASSWORD` (12+ chars),
  optional `GR_ADMIN_NAME`: only used to create the first admin while there are no users
  (`auth.bootstrap_admin`), so their absence is fine once users exist. Never write values into the repo.
- Ask the user before redeploying, restarting, rolling back or changing variables.

## Rules that must hold

- **Never infer missing geometry or engineering choices.** Wall runs, corner returns, opening
  jambs/heads/sills, material codes, dimensions, channel positions, the 3-point bracket side,
  cavity depth: if not confirmed by input, the output is `RFI_REQUIRED` with a question, not a
  default. Withhold a value rather than fall back to a typical one (e.g. never default the cavity to 110 mm).
- Coordinate reference is the structural wall face (see README "Confirmed connection geometry").
- Output is preliminary: no wording that claims compliance, certification, structural design
  or fabrication release.
- Sheets labelled **ECLM-01** are never proposed as external-stone zones.
- The legacy 25 mm project profile's joint/groove rules are project-specific: don't apply them to other projects.
- Uploads: keep the existing limits and ZIP safety (no extraction to disk, nested ZIPs
  catalogued only, size/member caps). See `test_upload_safety.py`.
- Every page and API needs login except `/health`, `/login`, `/logout`; keep `test_auth.py` passing.
- New behaviour comes with tests in the matching `test_*.py`. A new detail goes in
  `gres_engine/project_details.py` with its own `gres_engine/test_<name>_detail.py`.

## Data and secrets

- `data/` (users, password and key hashes, GRES approvals, picks, outputs) is private runtime
  data: gitignored and dockerignored. Never write to it or commit it.
- App env vars: `GR_SECRET_KEY` (session signing; random per start if unset), `GR_USERS_PATH`,
  `GRES_APPROVAL_STORE_PATH`, `GRES_OUTPUT_DIR`, `GR_PICKS_DIR`, plus the admin bootstrap
  variables above.

## Docs

`README.md` describes releases (written per version; keep it in step with `main.py`'s version).
Specs: `AUTH_SPEC.md`, `SLAB_PLAN_SPEC.md`. Arabic review notes: `*_AR.md`. Don't hand-write
test counts; CI reports them.
