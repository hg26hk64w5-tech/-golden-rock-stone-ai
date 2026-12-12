"""Fail-closed checks before any panel allocation or CAD writes."""
import math
import re
from .models import RFI


def finite_number(value, positive=False):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and (not positive or value > 0))


def validate_project(project):
    errors = []
    seen = set()
    prefixes = set()
    def fail(message, oid):
        errors.append(RFI(f"RFI-INPUT-{len(errors)+1}", "INVALID_INPUT", message, [oid]))
    def missing(message, oid):
        errors.append(RFI(f"RFI-INPUT-{len(errors)+1}", "MISSING_INPUT", message, [oid]))
    if not project.walls:
        fail("At least one wall is required", project.id)
    for wall in project.walls:
        for oid in [wall.id] + [o.id for o in wall.openings]:
            if not isinstance(oid, str) or not oid.strip() or oid in seen:
                fail("Object IDs must be nonempty and globally unique", str(oid))
            seen.add(oid)
        prefix = re.sub(r"[^A-Z0-9]+", "-", f"{wall.elevation}-{wall.id}".upper()).strip("-")
        if prefix in prefixes:
            fail("Normalized panel prefix collision", wall.id)
        prefixes.add(prefix)
        values = [(wall.width, True), (wall.height, True), (wall.stone_thickness_mm, True)]
        for op in wall.openings:
            values += [(op.x, False), (op.y, False), (op.width, True), (op.height, True)]
        if wall.panel_height_override:
            values.append((wall.panel_height_override, True))
        for value, positive in values:
            if value.unit != "mm" or not finite_number(value.value, positive):
                fail("Dimensions must be finite mm numbers; sizes must be positive", wall.id)
        if not finite_number(wall.max_panel_height_mm, True):
            fail("Invalid panel height limit", wall.id)
        if wall.kerf_mm is None:
            missing("Saw kerf (kerf_mm) is missing for this wall; enter the approved value (0 if none). It is never assumed.", wall.id)
        elif not finite_number(wall.kerf_mm) or wall.kerf_mm < 0:
            fail("Invalid kerf allowance; must be a finite mm value, zero or positive", wall.id)
        if wall.edge_trim_mm is None:
            missing("Slab edge trim (edge_trim_mm) is missing for this wall; enter the approved value (0 if none). It is never assumed.", wall.id)
        elif not finite_number(wall.edge_trim_mm) or wall.edge_trim_mm < 0:
            fail("Invalid edge trim allowance; must be a finite mm value, zero or positive", wall.id)
        pw = wall.preferred_panel_width_mm
        if pw is not None and not finite_number(pw, True):
            fail("Invalid preferred panel width", wall.id)
        if not errors:
            nx = math.ceil(wall.width.value / (pw or min(1200, wall.width.value))) + 2*len(wall.openings)
            ny = math.ceil(wall.height.value / wall.max_panel_height_mm) + 2*len(wall.openings)
            if nx*ny > 10000:
                fail("Panel count exceeds prototype limit of 10000 cells per wall", wall.id)
    return errors
