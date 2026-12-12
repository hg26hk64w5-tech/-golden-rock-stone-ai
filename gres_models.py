"""Pydantic request models for the guarded, 4-elevation GRES submission.

These exist purely as a friendlier API boundary: fast, clear 422s for obviously malformed
input (wrong type, missing field, not all four elevations present) before anything reaches
the real engine. They are NOT a replacement for -- and must never be treated as -- the
authoritative validation, which stays entirely inside draftsman_core.validation,
draftsman_core.policy and guarded_draftsman.generate() itself. Those re-check everything
independently (dimensions, approval binding, panel limits, the four-elevation requirement,
common kerf/trim, ASCII-only CAD labels, ...) no matter what this layer already checked, so a
bug or omission here can only ever be *more* restrictive than intended, never less.

Field names deliberately match the raw dict keys guarded_draftsman.generate() /
draftsman_core.project_io.project_from_approved_dict() expect, so to_raw_dict() is a direct
model_dump() -- see gres_engine/draftsman_core/project_io.py and gres_engine/guarded_draftsman.py
for the underlying contract this mirrors.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _finite(v: float, label: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{label} must be a finite number")
    return float(v)


class GresOpening(Strict):
    id: str = Field(min_length=1, max_length=160)
    kind: str = Field(default="OPENING", max_length=160)
    x: float
    y: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    termination: Optional[Dict[str, Any]] = None
    geometry_source: Optional[str] = Field(default=None, max_length=600,
        description="Where the geometry came from (e.g. picked in AutoCAD: file, handle, layer, who, when)")

    @field_validator("x", "y", "width", "height")
    @classmethod
    def _finite_fields(cls, v, info):
        return _finite(v, info.field_name)


class GresLevel(Strict):
    name: str = Field(min_length=1, max_length=160)
    value_m: float
    y_mm: float
    verified: bool
    source: str = Field(min_length=1, description="Where this level comes from, e.g. a survey or IFC drawing reference")

    @field_validator("value_m", "y_mm")
    @classmethod
    def _finite_fields(cls, v, info):
        return _finite(v, info.field_name)

    @model_validator(mode="after")
    def _mm_matches_m(self):
        if abs(self.y_mm - 1000 * self.value_m) > 0.01:
            raise ValueError("y_mm must equal 1000 * value_m (within 0.01mm) -- both are meant to be the same level")
        if not self.verified:
            raise ValueError("levels must be verified=True; an unverified level cannot control CAD geometry")
        return self


class GresWall(Strict):
    id: str = Field(min_length=1, max_length=160)
    elevation: Literal["A", "B", "C", "D"]
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    material_code: str = Field(min_length=1, max_length=160)
    stone_thickness_mm: float = Field(gt=0)
    openings: List[GresOpening] = Field(default_factory=list)
    installation: Optional[Dict[str, Any]] = None
    max_panel_height_mm: float = Field(default=700.0, gt=0)
    panel_height_override_approved: bool = False
    preferred_panel_width_mm: Optional[float] = Field(default=None, gt=0)
    # Left as a free string (matching draftsman_core.models.WallSpec.fixing_system exactly):
    # the vendored engine's own guarded_draftsman.py checks it is *set* and *common across all
    # four walls*, but stops short of enforcing a fixed catalog. The project's known systems
    # are L_BRACKET/Z_BRACKET/OMEGA/U_CHANNEL (see gres_engine's test fixtures and the four
    # fixing systems documented elsewhere in this project); constraining this to a Literal of
    # exactly those four once the production-approved catalog is confirmed would be a good,
    # low-risk follow-up -- deliberately not guessed here.
    fixing_system: Optional[str] = Field(default=None, max_length=80)
    substrate: Optional[str] = Field(default=None, max_length=160)
    kerf_mm: float = Field(default=0.0, ge=0)
    edge_trim_mm: float = Field(default=0.0, ge=0)
    # Wall-level details (validated in depth by the engine: verified datums or RFI).
    corners: Optional[List[Dict[str, Any]]] = None
    base: Optional[Dict[str, Any]] = None
    crown: Optional[Dict[str, Any]] = None
    typical_sections: Optional[Dict[str, Any]] = None
    movement_joints: Optional[List[Dict[str, Any]]] = None
    edge_fixing: Optional[Dict[str, Any]] = None
    fire_stops: Optional[List[Dict[str, Any]]] = None
    junctions: Optional[List[Dict[str, Any]]] = None
    stone_density_kg_m3: Optional[Dict[str, Any]] = None
    geometry_source: Optional[str] = Field(default=None, max_length=600)

    @field_validator("width", "height", "stone_thickness_mm", "max_panel_height_mm", "preferred_panel_width_mm",
                      "kerf_mm", "edge_trim_mm")
    @classmethod
    def _finite_fields(cls, v, info):
        return None if v is None else _finite(v, info.field_name)


class GresProjectSubmission(Strict):
    """The complete payload for POST /api/gres/shop-drawing. Must already carry a valid,
    unexpired, non-revoked approval_id from POST /api/gres/approvals for this *exact* content
    -- generate() recomputes the digest over everything below and rejects any mismatch."""

    id: str
    name: str = Field(min_length=1, max_length=160)
    revision: str
    unit: Literal["mm"] = "mm"
    source_file: Optional[str] = Field(default=None, max_length=200)
    source_drawing: Optional[str] = Field(default=None, max_length=200)
    client: Optional[str] = Field(default=None, max_length=200)
    # Per-project title-block data (see gres_engine/projects/<code>.json): the company shown on
    # the drawing, location, project number, sheet group and the material legend.
    owner: Optional[str] = Field(default=None, max_length=200)
    location: Optional[str] = Field(default=None, max_length=200)
    project_no: Optional[str] = Field(default=None, max_length=80)
    sheet_group: Optional[int] = Field(default=None, ge=1, le=99)
    materials: Optional[List[Dict[str, Any]]] = None
    drawing_style: Optional[Literal["DQ"]] = None
    owner_details: Optional[List[str]] = None
    drawing_prefix: str = Field(default="GR-SD", max_length=80)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    approval_id: str = Field(min_length=1)
    levels: List[GresLevel] = Field(min_length=1)
    walls: List[GresWall] = Field(min_length=4, max_length=4)

    @field_validator("id", "revision", "drawing_prefix")
    @classmethod
    def _safe_identifier(cls, v, info):
        if not _ID_RE.fullmatch(v):
            raise ValueError(f"{info.field_name} must match [A-Za-z0-9][A-Za-z0-9_-]{{0,79}} "
                              f"(letters, digits, underscore, hyphen; 1-80 chars)")
        return v

    @model_validator(mode="after")
    def _all_four_elevations_present(self):
        elevations = [w.elevation for w in self.walls]
        if sorted(elevations) != ["A", "B", "C", "D"]:
            raise ValueError("walls must contain exactly one each of elevations A, B, C and D")
        ids = [w.id for w in self.walls] + [o.id for w in self.walls for o in w.openings]
        if len(ids) != len(set(ids)):
            raise ValueError("wall and opening ids must be unique across the whole project")
        return self

    def to_raw_dict(self) -> Dict[str, Any]:
        """The exact dict shape guarded_draftsman.generate() / project_from_approved_dict()
        expect. Field names were chosen to match 1:1, so this is close to a direct dump -- see
        the module docstring for why that mapping is the load-bearing part of this file.

        exclude_none=True matters here, not just cosmetically: project_io.py reads several
        optional fields with raw.get(key, <default>) -- source_file and source_drawing in
        particular fall back to a real default string when the key is *absent*, but dict.get
        only applies that default on a missing key, not on a key present with value None. A
        model_dump() that always emits every field (including unset Optional ones as explicit
        null) was tried and breaks exactly that fallback -- see test_gres_models.py's
        test_optional_fields_omitted_still_round_trip for the real, executed proof."""
        return self.model_dump(mode="json", exclude_none=True)
