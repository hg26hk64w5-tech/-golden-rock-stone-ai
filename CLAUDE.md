# Golden Rock Stone AI — guide for Claude Code

FastAPI web app (Python 3.12) for stone cladding shop drawings: PDF analysis, panelization,
SVG/DXF sheets, the GRES guarded generation engine, login/roles, and the GoldenRockBridge
AutoCAD add-in (`GRLOGIN`, `GRPICKWALL`, `GRPICKOPENING`, `GRDETAILS`).

## Map: project part → tool / skill to use

| Part of the project | Files | Use |
|---|---|---|
| Stone detailing (sections, corners, crowns, sills, base) | `gres_engine/project_details.py`, `drawing_engine.py`, `gres_engine/test_*_detail.py` | Skill **golden-rock-stone-detailing** |
| Facade workflow: architect drawings → frame layout → numbering → ordering / fabrication lists | `cladding.py`, `slab_nesting.py`, `gres_picks.py`, `gres_engine/` | Skill **stone-facade-design-workflow** |
| Deployment, logs, variables, volume | `Dockerfile`, `railway.toml` | **Railway MCP** (see below) |
| 3D massing / facade model | `gres_engine/architectural_massing_v290.py` output | **Trimble SketchUp MCP** (`build_model`, `save_model`) |
| Library / API facts (FastAPI, pydantic, ezdxf, uvicorn) | `requirements*.txt` | **Context7** before writing code against a library |
| Sending drawings / RFIs / approval notices to the client or consultant | — | **Gmail MCP**; draft first, send only when the user says so |
| Reports, review notes, RFI lists for others | `*_AR.md`, `TEST_REPORT.md` | **Claude Docs / Artifacts** (publish and give the link) |
| PDFs (architect sets, preliminary details) | `fixtures/`, `*.pdf` | Skill **anthropic-skills:pdf** |
| Fabrication / ordering schedules as Excel | — | Skill **anthropic-skills:xlsx** |
| Charts of quantities / yield | — | Skill **dataviz** |
| Code changes | everything | Skills **test-driven-development**, **code-review**, **security-review** (auth) |

## Project automations (`.claude/`, `.mcp.json`)

- Hook `SessionStart` (`.claude/hooks/session-start.sh`): installs `requirements-dev.txt`
  in cloud sessions so both test suites run.
- Hook `PreToolUse` (`.claude/hooks/protect-files.py`): blocks edits to `*.dll`, `*.zip`,
  `*.pdf`, `data/`, and writing `GR_SECRET_KEY` / `GR_ADMIN_PASSWORD` values into files.
- Skill `/release-check`: run before merging into `main` (tests, Railway variables, health).
- Skill `/rfi-report`: collect `RFI_REQUIRED` / open items into a consultant RFI list.
- Agent `drawing-rules-reviewer`: run after changing drawing / cladding / GRES code.
- Agent `auth-security-reviewer`: run after changing auth, approvals, routes or uploads.
- MCP `playwright` (`.mcp.json`): open and screenshot the app pages and SVG sheets.

## Railway

- Project `Golden Rock Stone AI` (id `6a25dd30-0692-43a2-b263-a0b636194696`), environment
  `production` (`d335c290-7d0d-4cef-806e-1c20da1ce2b3`), service `golden-rock-stone-ai`
  (`17fcd1e3-248b-4502-aac1-c611723004ce`).
- Source: this repo, branch `main` (auto-deploys on push to `main`). Domain:
  `golden-rock-stone-ai-production.up.railway.app`. Health check `/health`.
- Volume `golden-rock-data` mounted at `/app/data` (users, approvals) — never delete it.
- Required variables: `GR_SECRET_KEY`, `GR_ADMIN_EMAIL`, `GR_ADMIN_PASSWORD` (12+ chars),
  optional `GR_ADMIN_NAME`. Never write their values into the repo.
- Ask the user before redeploying, restarting, rolling back or changing variables.

## Run and test

```text
pip install -r requirements-dev.txt          # needs poppler-utils (pdftotext) on PATH
python -m unittest discover                   # root suite
python -m unittest discover -s gres_engine    # GRES engine suite
uvicorn main:app --port 8133
```

CI: `.github/workflows/gres.yml` runs both suites on every push.

## Rules that must hold

- Never invent geometry: missing jamb/head/sill/corner/return dimensions stay `RFI_REQUIRED`.
- Output is preliminary, not a structural design or fabrication release.
- Coordinate reference is the structural wall face (see README "Confirmed connection geometry").
- Every page and API except `/health` needs login; keep tests in `test_auth.py` passing.
