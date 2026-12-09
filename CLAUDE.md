# Golden Rock Stone AI

FastAPI app (app version in `main.py`) that analyses architectural PDFs and produces
preliminary natural-stone cladding plans, shop-drawing sheets (SVG/DXF) and the GRES
shop-drawing engine. Deployed on Railway from the `Dockerfile` (`railway.toml`, health
check `/health`). The AutoCAD add-in (`GoldenRockBridge.dll`, commands `GRLOGIN`,
`GRDETAILS`, `GRPICKWALL`, `GRPICKOPENING`) is built elsewhere; only the binary lives here.

## Run and test

Python 3.11 or 3.12, plus Poppler (`pdftotext`) on PATH.

```bash
pip install -r requirements-dev.txt
python -m unittest discover                        # root suite (app, cladding, drawing, auth, picks)
(cd gres_engine && python -m unittest discover)    # GRES engine suite: run from inside gres_engine/
python -m uvicorn main:app --host 127.0.0.1 --port 8133
```

CI (`.github/workflows/gres.yml`) runs **both** suites. Tests inside `gres_engine/`
import their modules top-level (`from guarded_draftsman import ...`), so they only work
with `gres_engine/` as the working or start directory.

`.claude/hooks/run_related_tests.py` runs the matching test file after each `.py` edit
(`X.py` -> `test_X.py`; other `gres_engine/` files -> that whole suite). A failure is
reported back to you: fix it, don't work around it.

## Layout

- `main.py`: app, upload/analyse/plan/DXF routes. `gres_routes.py`: `/api/gres/...` (approvals, shop drawing, picks).
- `analyzer.py`: PDF text evidence via `pdftotext -bbox`. `cladding.py`: wall planning. `drawing_engine.py`: sheets S01–S04, SVG + DXF layers.
- `auth.py` + `AUTH_SPEC.md`: login, roles (engineer/reviewer/admin), AutoCAD `grk_` keys.
- `gres_models.py`, `gres_picks.py`, `gres_approval_store.py`: GRES submission/approval data.
- `gres_engine/`: shop-drawing engine. `guarded_draftsman.generate()` is the entry point; `project_details.py` holds the typical details (corner, base, ...); `draftsman_core/` is the shared core. Files named `*_v2NN.py` are preserved engine versions: extend, don't rewrite.

## Rules that run through the whole codebase

- **Never infer missing geometry or engineering choices.** Wall runs, corner returns, opening
  jambs/heads/sills, material codes, dimensions, channel positions, the 3-point bracket side,
  cavity depth: if not confirmed by input, the output is `RFI_REQUIRED` with a question, not a
  default. Withhold a value rather than fall back to a typical one (e.g. never default the cavity to 110 mm).
- Outputs are preliminary. Don't add wording that claims compliance, certification, structural
  design or fabrication release.
- Sheets labelled **ECLM-01** are never proposed as external-stone zones.
- The legacy 25 mm project profile's joint/groove rules are project-specific: don't apply them to other projects.
- Uploads: keep the existing limits and ZIP safety (no extraction to disk, nested ZIPs
  catalogued only, size/member caps). See `test_upload_safety.py`.
- Every new endpoint requires login unless it is `/health`, `/login` or `/logout`.
- New behaviour comes with tests in the matching `test_*.py`. A new detail goes in
  `gres_engine/project_details.py` with its own `gres_engine/test_<name>_detail.py`.

## Data and secrets

- `data/` (users, password and key hashes, GRES approvals, picks, outputs) is private runtime
  data: gitignored and dockerignored. Never write to it or commit it. `.claude/hooks/guard_writes.py`
  blocks this, and also blocks committing a **new** `.zip`/`.dll`/`.pdf`; ask the user first.
- Env vars: `GR_SECRET_KEY` (session signing; random per start if unset), `GR_USERS_PATH`,
  `GRES_APPROVAL_STORE_PATH`, `GRES_OUTPUT_DIR`, `GR_PICKS_DIR`.

## Docs

`README.md` describes releases (written per version; keep it in step with `main.py`'s version).
Specs: `AUTH_SPEC.md`, `SLAB_PLAN_SPEC.md`. Arabic review notes: `*_AR.md`. Don't hand-write
test counts; CI reports them.
