from __future__ import annotations

from typing import Iterable, List, Tuple

from .models import RFI, VerifiedValue, WallSpec


def require_controlling_value(value: VerifiedValue, label: str, object_id: str) -> List[RFI]:
    if value.usable_for_drawing:
        return []
    return [RFI(
        id=f"RFI-{object_id}-{label}".upper().replace(" ", "-"),
        category="MISSING_OR_UNVERIFIED_DIMENSION",
        question=(f"Confirm controlling {label} for {object_id}. "
                  "Scaled PDF or AI-detected geometry will not be used for Shop Drawing."),
        affected_objects=[object_id],
    )]


def validate_wall_authority(wall: WallSpec) -> List[RFI]:
    rfis: List[RFI] = []
    required: Iterable[Tuple[str, VerifiedValue]] = [
        ("width", wall.width),
        ("height", wall.height),
        ("stone thickness", wall.stone_thickness_mm),
    ]
    for label, value in required:
        rfis.extend(require_controlling_value(value, label, wall.id))
    for opening in wall.openings:
        for label, value in [
            ("x", opening.x), ("y", opening.y),
            ("width", opening.width), ("height", opening.height),
        ]:
            rfis.extend(require_controlling_value(value, f"opening {opening.id} {label}", opening.id))
        if all(v.usable_for_drawing for v in [opening.x, opening.y, opening.width, opening.height, wall.width, wall.height]):
            if opening.width.value <= 0 or opening.height.value <= 0:
                rfis.append(RFI(
                    id=f"RFI-{opening.id}-INVALID-SIZE", category="INVALID_GEOMETRY",
                    question=f"Opening {opening.id} must have positive width and height.",
                    affected_objects=[wall.id, opening.id]))
            if (opening.x.value < 0 or opening.y.value < 0 or
                    opening.x.value + opening.width.value > wall.width.value or
                    opening.y.value + opening.height.value > wall.height.value):
                rfis.append(RFI(
                    id=f"RFI-{opening.id}-OUTSIDE-WALL", category="INVALID_GEOMETRY",
                    question=f"Opening {opening.id} falls outside verified boundary of wall {wall.id}.",
                    affected_objects=[wall.id, opening.id]))
    for index, left in enumerate(wall.openings):
        for right in wall.openings[index + 1:]:
            if all(v.usable_for_drawing for v in [left.x, left.y, left.width, left.height, right.x, right.y, right.width, right.height]):
                overlap_x = min(left.x.value + left.width.value, right.x.value + right.width.value) - max(left.x.value, right.x.value)
                overlap_y = min(left.y.value + left.height.value, right.y.value + right.height.value) - max(left.y.value, right.y.value)
                if overlap_x > 0 and overlap_y > 0:
                    rfis.append(RFI(
                        id=f"RFI-{wall.id}-{left.id}-{right.id}-OVERLAP", category="OPENING_CONFLICT",
                        question=f"Openings {left.id} and {right.id} overlap on wall {wall.id}; confirm intended geometry.",
                        affected_objects=[wall.id, left.id, right.id]))
    if wall.width.usable_for_drawing and wall.width.value <= 0:
        rfis.append(RFI(f"RFI-{wall.id}-INVALID-WIDTH", "INVALID_GEOMETRY", f"Wall {wall.id} width must be positive.", [wall.id]))
    if wall.height.usable_for_drawing and wall.height.value <= 0:
        rfis.append(RFI(f"RFI-{wall.id}-INVALID-HEIGHT", "INVALID_GEOMETRY", f"Wall {wall.id} height must be positive.", [wall.id]))
    if wall.max_panel_height_mm > 700:
        override = wall.panel_height_override
        if not override or not override.usable_for_drawing or abs(override.value - wall.max_panel_height_mm) > 0.01:
            rfis.append(RFI(
                id=f"RFI-{wall.id}-PANEL-HEIGHT-OVERRIDE", category="PROJECT_OVERRIDE_REQUIRED",
                question=(f"Wall {wall.id} requests panel height {wall.max_panel_height_mm:g} mm above the 700 mm default. "
                          "Provide a controlling project approval for this exact value."),
                affected_objects=[wall.id]))
    if not wall.fixing_system:
        rfis.append(RFI(
            id=f"RFI-{wall.id}-FIXING-SYSTEM",
            category="FIXING_SYSTEM_SELECTION",
            question=f"Confirm selected installation system for wall {wall.id}.",
            affected_objects=[wall.id],
        ))
    if not wall.substrate:
        rfis.append(RFI(
            id=f"RFI-{wall.id}-SUBSTRATE",
            category="ENGINEERING_VERIFICATION_REQUIRED",
            question=f"Confirm substrate for wall {wall.id} before anchor selection.",
            affected_objects=[wall.id],
        ))
    return rfis
