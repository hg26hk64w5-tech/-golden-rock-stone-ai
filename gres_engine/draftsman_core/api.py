from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from .agent import DigitalDraftsman
from .project_io import project_from_approved_dict


router = APIRouter(prefix="/draftsman", tags=["GRES Digital Draftsman"])


def _safe_path_segment(value: str, label: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", value or ""):
        raise ValueError(f"invalid {label}; use 1-80 letters, numbers, dot, underscore or hyphen")
    return value


@router.post("/generate")
def generate_shop_drawing(payload: Dict[str, Any], request: Request):
    try:
        lookup = getattr(request.app.state, "gres_approval_lookup", None)
        if lookup is None:
            raise HTTPException(status_code=503, detail="Authenticated approval store is not configured")
        project = project_from_approved_dict(payload, lookup)
        project_id = _safe_path_segment(project.id, "project id")
        revision = _safe_path_segment(project.revision, "revision")
        target = Path("output") / project_id / revision / f"{project_id}_{revision}.dxf"
        return DigitalDraftsman().run(project, str(target)).to_dict()
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
