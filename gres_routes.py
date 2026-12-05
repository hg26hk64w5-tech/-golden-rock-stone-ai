"""FastAPI router for the guarded, 4-elevation GRES generation path (item 5 of the
19-Sep-2026 request: "wire the interface to guarded_draftsman.py and a trusted approval
service; do not use the synthetic example's approval for real projects").

Mounted separately from the existing /api/cladding/* endpoints in main.py -- those remain the
older, single-wall planner (cladding.py's PlanRequest) with its own hand-rolled DXF writer
(export_dxf) and are untouched by this file. They are NOT wired to GRES's approval/evidence
model; that was true before this change and remains true after it -- see the delivery report
for why folding them into this path was out of scope for a same-day change (their input shape
is a single wall, not GRES's mandatory 4-elevation project).

Trust model, stated plainly: POST /api/gres/approvals is gated by a single shared secret
(X-GRES-Approval-Key, read from the GRES_APPROVAL_KEY environment variable). That is a minimum
viable control, not real operator authentication -- anyone holding the key can approve
anything. Wiring this to the project's real login/SSO before a genuine client project is
approved through it is an open item, not done here (this codebase currently has no
authentication anywhere, on any endpoint -- see main.py). POST /api/gres/shop-drawing itself
requires no key because generation is worthless without a matching prior approval anyway: it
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
from hmac import compare_digest
import re
import sys
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

_ENGINE_DIR = Path(__file__).resolve().parent / "gres_engine"
if str(_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(_ENGINE_DIR))

from gres_approval_store import ApprovalStore, ApprovalError  # noqa: E402
from gres_models import GresProjectSubmission  # noqa: E402
from guarded_draftsman import generate as guarded_generate  # noqa: E402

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


def _require_reviewer_key(x_gres_approval_key: Optional[str]) -> None:
    """INTERIM control only -- see the module docstring's Trust model section."""
    expected = os.environ.get("GRES_APPROVAL_KEY")
    if not expected:
        raise HTTPException(status_code=503, detail="GRES_APPROVAL_KEY is not configured on the server; "
                                                      "the approval endpoint is disabled until it is set")
    if not x_gres_approval_key or not compare_digest(x_gres_approval_key.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Missing or incorrect X-GRES-Approval-Key header")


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
    actor: str = Field(min_length=1, description="The real reviewer's name/role, e.g. 'Jane Doe, PE'")
    expires_at: str = Field(description="ISO-8601 timestamp, timezone-aware, in the future")
    notes: Optional[str] = None


@router.post("/approvals")
def create_approval(body: CreateApprovalRequest, x_gres_approval_key: Optional[str] = Header(default=None)):
    """Record a real approval for one exact project payload, ahead of generation. The digest is
    computed here, server-side, from `submission` as given -- never accepted as a value from
    the caller. Returns the minted approval_id; the caller must set the *generation* payload's
    own approval_id to this value before calling POST /api/gres/shop-drawing (they are not
    required to be, and generally will not be, the same request)."""
    _require_reviewer_key(x_gres_approval_key)
    raw = body.submission.to_raw_dict()
    try:
        record = get_store().create_approval(raw, actor=body.actor, expires_at=body.expires_at, notes=body.notes)
    except ApprovalError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "approval_id": record["approval_id"], "actor": record["actor"], "expires_at": record["expires_at"],
        "project_id": record["project_id"], "project_revision": record["project_revision"],
        "note": "Set the generation submission's approval_id to this value before calling "
                "POST /api/gres/shop-drawing -- it is not applied automatically.",
    }


@router.get("/approvals/{approval_id}")
def get_approval(approval_id: str, x_gres_approval_key: Optional[str] = Header(default=None)):
    _require_reviewer_key(x_gres_approval_key)
    record = get_store().get_approval(approval_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No such approval")
    return record


@router.post("/approvals/{approval_id}/revoke")
def revoke_approval(approval_id: str, revoked_by: str, x_gres_approval_key: Optional[str] = Header(default=None)):
    _require_reviewer_key(x_gres_approval_key)
    if not get_store().revoke_approval(approval_id, revoked_by=revoked_by):
        raise HTTPException(status_code=404, detail="No such approval")
    return {"approval_id": approval_id, "revoked": True, "revoked_by": revoked_by}


@router.post("/shop-drawing")
def generate_shop_drawing(submission: GresProjectSubmission,
                          x_gres_approval_key: Optional[str] = Header(default=None)):
    """Calls the real, guarded generation path (guarded_draftsman.generate). Every check --
    approval binding, dimension authority, the four-elevation requirement, common kerf/trim,
    ASCII-only CAD labels, independent panel QA, an ezdxf audit of the written file -- happens
    inside that call, identically to a direct Python caller; this endpoint adds no shortcuts.
    Returns the same result shape generate() returns: status is one of RFI_REQUIRED,
    QA_FAILED, CAD_GENERATED or (on a repeat call for the same id+revision) OUTPUT_EXISTS."""
    _require_reviewer_key(x_gres_approval_key)
    raw = submission.to_raw_dict()
    try:
        result = guarded_generate(raw, get_store().lookup, str(OUTPUT_DIR), language="en")
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result.get("status") == "CAD_GENERATED":
        result["download_url"] = f"/api/gres/shop-drawing/{submission.id}/{submission.revision}/dxf"
    return result


@router.get("/shop-drawing/{project_id}/{revision}/dxf")
def download_shop_drawing(project_id: str, revision: str,
                          x_gres_approval_key: Optional[str] = Header(default=None)):
    _require_reviewer_key(x_gres_approval_key)
    project_id = _safe_segment(project_id, "project_id")
    revision = _safe_segment(revision, "revision")
    target = OUTPUT_DIR / f"{project_id}_{revision}_DRAFT.dxf"
    if not target.is_file():
        raise HTTPException(status_code=404, detail="No generated DXF for this project/revision")
    return FileResponse(str(target), media_type="application/dxf", filename=target.name)
