---
name: release-check
description: Pre-merge release check for Golden Rock Stone AI - runs both test suites, checks the Railway service, variables and health, and summarises what will deploy. Run before merging into main (main auto-deploys).
disable-model-invocation: true
---

# Release check

Merging into `main` deploys to Railway automatically, so check everything first.
Report each step as PASS / FAIL / SKIPPED with the reason. Change nothing on Railway.

1. **Branch and diff**
   - `git fetch origin main` then `git log --oneline origin/main..HEAD` and
     `git diff --stat origin/main...HEAD`.
   - List any change to `auth.py`, `gres_approval_store.py`, `Dockerfile`,
     `railway.toml`, `requirements.txt` separately: these need extra care.

2. **Tests** (both must pass, exactly like CI in `.github/workflows/gres.yml`)
   - `python -m unittest discover`
   - `python -m unittest discover -s gres_engine`
   - Report counts of passed / failed / skipped. A skipped test is a finding.

3. **Railway** (project/service ids are in `CLAUDE.md`)
   - `list-variables`: `GR_SECRET_KEY`, `GR_ADMIN_EMAIL`, `GR_ADMIN_PASSWORD` must exist
     (names only; never print values).
   - `describe-service`: volume `golden-rock-data` mounted at `/app/data`.
   - `list-deployments` (limit 3): status of the live deployment.
   - If the service is awake, GET `https://golden-rock-stone-ai-production.up.railway.app/health`.

4. **Drawing rules** - for changes in `drawing_engine.py`, `cladding.py`, `gres_engine/`,
   run the `drawing-rules-reviewer` agent on the diff.

5. **Summary** - what will deploy, blockers, and whether the AutoCAD add-in version must
   change with it. Ask the user before merging; never merge or redeploy on your own.
