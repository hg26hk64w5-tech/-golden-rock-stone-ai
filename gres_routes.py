"""FastAPI router for the guarded, 4-elevation GRES generation path (item 5 of the
19-Sep-2026 request: "wire the interface to guarded_draftsman.py and a trusted approval
service; do not use the synthetic example's approval for real projects").

Mounted separately from the existing /api/cladding/* endpoints in main.py -- those remain the
older, single-wall planner (cladding.py's PlanRequest) with its own hand-rolled DXF writer
(export_dxf) and are untouched by this file. They are NOT wired to GRES's approval/evidence
model; that was true before this change and remains true after it -- see the delivery report
for why folding them into this path was out of scope for a same-day change (their input shape
is a single wall, not GRES's mandatory 4-elevation project).

Trust model (8 Dec 2026, see AUTH_SPEC.md): every endpoint here needs a signed-in user
(auth.auth_middleware in main.py). Creating or revoking an approval needs the reviewer or admin
role, and the approval records the SIGNED-IN user as the actor -- the caller can no longer type
who approved. The old shared X-GRES-Approval-Key / GRES_APPROVAL_KEY is no longer used.
Generating and downloading need any signed-in user, because generation is worthless without a
matching prior approval anyway: it
always re-verifies the approval (actor, scope, digest, expiry, revocation) against the
real draftsman_core.approvals.verify_approval() contract, independent of anything the caller
claims -- see gres_approval_store.py and test_gres_approval_store.py.

NOT executed end-to-end where this file was written: fastapi and ezdxf are both unavailable in
that sandbox (see the delivery report). Everything this router calls into -- ApprovalStore,
GresProjectSubmission, and the full guarded_draftsman.generate() pipeline up to the real DXF
write -- was independently, really executed and tested there (test_gres_approval_store.py,
test_gres_models.py, test_joint_allowances.py all pass for real). Run test_gres_routes.py
(a TestClient-based suite included in this delivery) in the project's normal Windows venv,
where fastapi/ezdxf are installed, before relying on this router in production.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

_ENGINE_DIR = Path(__file__).resolve().parent / "gres_engine"
if str(_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(_ENGINE_DIR))

from gres_approval_store import ApprovalStore, ApprovalError  # noqa: E402
import auth  # noqa: E402
import gres_picks  # noqa: E402
from gres_models import GresProjectSubmission  # noqa: E402
from guarded_draftsman import generate as guarded_generate  # noqa: E402
from fabrication_schedule import XLSX_MEDIA_TYPE, schedule_from_gres, workbook_bytes  # noqa: E402

router = APIRouter(prefix="/api/gres", tags=["GRES guarded generation"])

OUTPUT_DIR = Path(os.environ.get("GRES_OUTPUT_DIR", str(Path(__file__).resolve().parent / "data" / "gres_output")))
_SAFE_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")

# One process-local store instance. See gres_approval_store.py's module docstring: a JSON
# file behind a threading.Lock is enough for one uvicorn worker, not for several -- swap in a
# real database behind the same lookup(approval_id) -> record contract for a multi-worker
# deployment, this module is the one place that would need to change.
# GRES_APPROVAL_STORE_PATH lets a deployment (or a test suite) point this at a specific file
# instead of the default golden-rock-stone-ai/data/gres_approvals.json -- e.g. so tests don't
# read or write the same on-disk store real requests use.
_store_path = os.environ.get("GRES_APPROVAL_STORE_PATH")
_store = ApprovalStore(_store_path) if _store_path else ApprovalStore()


def get_store() -> ApprovalStore:
    return _store


def _safe_segment(value: str, label: str) -> str:
    if not _SAFE_SEGMENT.fullmatch(value or ""):
        raise HTTPException(status_code=422, detail=f"invalid {label}: letters, digits, underscore, "
                                                      f"hyphen only, 1-80 characters")
    return value


class CreateApprovalRequest(BaseModel):
    submission: GresProjectSubmission = Field(
        description="The complete, exact payload being approved. Its own approval_id field is "
                    "ignored here (any placeholder is fine) -- payload_digest() excludes it, so "
                    "it plays no part in what is actually being approved.")
    actor: Optional[str] = Field(default=None, description="Ignored: the approval always records the "
                                                            "signed-in reviewer as the actor.")
    expires_at: str = Field(description="ISO-8601 timestamp, timezone-aware, in the future")
    notes: Optional[str] = None


@router.post("/approvals")
def create_approval(body: CreateApprovalRequest, user: dict = Depends(auth.require_roles("reviewer", "admin"))):
    """Record a real approval for one exact project payload, ahead of generation. The digest is
    computed here, server-side, from `submission` as given -- never accepted as a value from
    the caller. Returns the minted approval_id; the caller must set the *generation* payload's
    own approval_id to this value before calling POST /api/gres/shop-drawing (they are not
    required to be, and generally will not be, the same request)."""
    raw = body.submission.to_raw_dict()
    try:
        record = get_store().create_approval(raw, actor=auth.actor_label(user), expires_at=body.expires_at, notes=body.notes)
    except ApprovalError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "approval_id": record["approval_id"], "actor": record["actor"], "expires_at": record["expires_at"],
        "project_id": record["project_id"], "project_revision": record["project_revision"],
        "note": "Set the generation submission's approval_id to this value before calling "
                "POST /api/gres/shop-drawing -- it is not applied automatically.",
    }


@router.get("/approvals/{approval_id}")
def get_approval(approval_id: str):
    record = get_store().get_approval(approval_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No such approval")
    return record


@router.post("/approvals/{approval_id}/revoke")
def revoke_approval(approval_id: str, user: dict = Depends(auth.require_roles("reviewer", "admin"))):
    revoked_by = auth.actor_label(user)
    if not get_store().revoke_approval(approval_id, revoked_by=revoked_by):
        raise HTTPException(status_code=404, detail="No such approval")
    return {"approval_id": approval_id, "revoked": True, "revoked_by": revoked_by}


@router.post("/shop-drawing")
def generate_shop_drawing(submission: GresProjectSubmission):
    """Calls the real, guarded generation path (guarded_draftsman.generate). Every check --
    approval binding, dimension authority, the four-elevation requirement, common kerf/trim,
    ASCII-only CAD labels, independent panel QA, an ezdxf audit of the written file -- happens
    inside that call, identically to a direct Python caller; this endpoint adds no shortcuts.
    Returns the same result shape generate() returns: status is one of RFI_REQUIRED,
    QA_FAILED, CAD_GENERATED or (on a repeat call for the same id+revision) OUTPUT_EXISTS."""
    raw = submission.to_raw_dict()
    try:
        result = guarded_generate(raw, get_store().lookup, str(OUTPUT_DIR), language="en")
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result.get("status") == "CAD_GENERATED":
        result["download_url"] = f"/api/gres/shop-drawing/{submission.id}/{submission.revision}/dxf"
        # Excel schedules next to the DXF, from the same detail package (PRELIMINARY - NOT FOR
        # ORDERING). Same id/revision as the DXF, which generate() just created exclusively.
        schedule = schedule_from_gres(result["detail_package"], project=submission.name, revision=submission.revision)
        with _schedule_path(submission.id, submission.revision).open("xb") as out:
            out.write(workbook_bytes(schedule))
        result["schedule_download_url"] = f"/api/gres/shop-drawing/{submission.id}/{submission.revision}/xlsx"
    return result


def _schedule_path(project_id: str, revision: str) -> Path:
    return OUTPUT_DIR / f"{project_id}_{revision}_SCHEDULES_PRELIMINARY.xlsx"


@router.get("/shop-drawing/{project_id}/{revision}/dxf")
def download_shop_drawing(project_id: str, revision: str):
    project_id = _safe_segment(project_id, "project_id")
    revision = _safe_segment(revision, "revision")
    target = OUTPUT_DIR / f"{project_id}_{revision}_DRAFT.dxf"
    if not target.is_file():
        raise HTTPException(status_code=404, detail="No generated DXF for this project/revision")
    return FileResponse(str(target), media_type="application/dxf", filename=target.name)


@router.get("/shop-drawing/{project_id}/{revision}/xlsx")
def download_schedules(project_id: str, revision: str):
    target = _schedule_path(_safe_segment(project_id, "project_id"), _safe_segment(revision, "revision"))
    if not target.is_file():
        raise HTTPException(status_code=404, detail="No Excel schedules for this project/revision")
    return FileResponse(str(target), media_type=XLSX_MEDIA_TYPE, filename=target.name)


# --- geometry picked in AutoCAD (add-in GRPICKWALL / GRPICKOPENING) ---------------------------
def _picks_call(fn):
    try:
        return fn()
    except gres_picks.PickError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/picks/wall")
def pick_wall(body: dict, user: dict = Depends(auth.require_roles("engineer", "reviewer", "admin"))):
    """Store one rectangular wall elevation picked in AutoCAD, with its drawing source."""
    return _picks_call(lambda: gres_picks.get_store().put_wall(user["id"], auth.actor_label(user), body))


@router.post("/picks/opening")
def pick_opening(body: dict, user: dict = Depends(auth.require_roles("engineer", "reviewer", "admin"))):
    """Store one opening picked in AutoCAD, relative to its wall's lower-left corner."""
    return _picks_call(lambda: gres_picks.get_store().put_opening(user["id"], auth.actor_label(user), body))


@router.get("/picks")
def picks_draft(user: dict = Depends(auth.require_roles("engineer", "reviewer", "admin"))):
    """The signed-in user's picked geometry, shaped as GRES walls/openings."""
    return _picks_call(lambda: gres_picks.get_store().draft(user["id"]))


@router.delete("/picks/wall/{wall_id}")
def picks_delete_wall(wall_id: str, user: dict = Depends(auth.require_roles("engineer", "reviewer", "admin"))):
    if not _picks_call(lambda: gres_picks.get_store().delete_wall(user["id"], wall_id)):
        raise HTTPException(status_code=404, detail="wall not picked")
    return {"deleted": wall_id}


@router.delete("/picks")
def picks_clear(user: dict = Depends(auth.require_roles("engineer", "reviewer", "admin"))):
    _picks_call(lambda: gres_picks.get_store().clear(user["id"]))
    return {"cleared": True}


@router.post("/picks/submission")
def picks_submission(body: dict, user: dict = Depends(auth.require_roles("engineer", "reviewer", "admin"))):
    """Build a GRES submission from the user's picked geometry + one confirmed system template."""
    def run():
        out = gres_picks.build_submission(gres_picks.get_store().draft(user["id"]), auth.actor_label(user), body)
        try:
            GresProjectSubmission(**out["submission"])
        except Exception as exc:  # pydantic ValidationError -> readable 422
            raise gres_picks.PickError(f"built submission is not valid: {exc}") from exc
        return out
    return _picks_call(run)
