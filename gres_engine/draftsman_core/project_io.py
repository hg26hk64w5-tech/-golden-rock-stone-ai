from __future__ import annotations

from typing import Any, Dict

from .models import EvidenceType, OpeningSpec, ProjectSpec, SourceRef, VerificationState, VerifiedValue, WallSpec


def project_from_approved_dict(raw: Dict[str, Any], approval_lookup=None) -> ProjectSpec:
    """Convert an approval payload into controlling GRES geometry.

    The host must supply an authenticated approval lookup. Raw AI extraction must never use this
    adapter; it remains UNVERIFIED until a human approval action is recorded.
    """
    from .approvals import verify_approval
    approved_by = verify_approval(raw, approval_lookup)
    if raw.get("unit", "mm") != "mm":
        raise ValueError("Only explicit mm input is supported; convert and reapprove other units")

    source_file = raw.get("source_file", "verified-input.json")
    source_drawing = raw.get("source_drawing", "USER VERIFIED INPUT")

    def vv(value: Any, note: str) -> VerifiedValue:
        from .validation import finite_number
        if not finite_number(value):
            raise ValueError("Dimensions must be finite JSON numbers, not strings or booleans")
        return VerifiedValue(
            value=float(value), evidence_type=EvidenceType.USER_VERIFIED,
            verification_state=VerificationState.VERIFIED, controlling=True,
            source=SourceRef(source_file, source_drawing, note=f"{note}; approved by {approved_by}"),
        )

    walls = []
    for item in raw.get("walls", []):
        from .validation import finite_number
        if not finite_number(item.get("max_panel_height_mm", 700), positive=True):
            raise ValueError("Panel height must be a positive finite JSON number")
        for allowance_field in ("kerf_mm", "edge_trim_mm"):
            allowance_value = item.get(allowance_field)
            if allowance_value is None:
                continue  # never assumed; validate_project raises the RFI
            if not finite_number(allowance_value) or float(allowance_value) < 0:
                raise ValueError(f"{allowance_field} must be a finite, non-negative JSON number")
        openings = [OpeningSpec(
            id=o["id"], kind=o.get("kind", "OPENING"),
            x=vv(o["x"], f"{o['id']} x"), y=vv(o["y"], f"{o['id']} y"),
            width=vv(o["width"], f"{o['id']} width"),
            height=vv(o["height"], f"{o['id']} height"),
        ) for o in item.get("openings", [])]
        walls.append(WallSpec(
            id=item["id"], elevation=item["elevation"],
            width=vv(item["width"], f"{item['id']} width"),
            height=vv(item["height"], f"{item['id']} height"),
            material_code=item["material_code"],
            stone_thickness_mm=vv(item["stone_thickness_mm"], "stone thickness"),
            openings=openings,
            max_panel_height_mm=float(item.get("max_panel_height_mm", 700)),
            panel_height_override=(
                vv(item["max_panel_height_mm"], "approved panel-height project override")
                if float(item.get("max_panel_height_mm", 700)) > 700 and item.get("panel_height_override_approved") is True
                else None
            ),
            preferred_panel_width_mm=item.get("preferred_panel_width_mm"),
            fixing_system=item.get("fixing_system"), substrate=item.get("substrate"),
            kerf_mm=None if item.get("kerf_mm") is None else float(item["kerf_mm"]),
            edge_trim_mm=None if item.get("edge_trim_mm") is None else float(item["edge_trim_mm"]),
        ))
    if not walls:
        raise ValueError("at least one wall is required")
    return ProjectSpec(
        id=raw["id"], name=raw["name"], revision=raw["revision"], walls=walls,
        client=raw.get("client"), drawing_prefix=raw.get("drawing_prefix", "GR-SD"),
        metadata={**raw.get("metadata", {}), "approved_by": approved_by},
    )
