from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from .models import ProjectSpec, WallSpec


@dataclass
class RevisionImpact:
    changed_objects: List[str] = field(default_factory=list)
    affected_sheets: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)


def _wall_signature(wall: WallSpec):
    openings = tuple((o.id, o.x.value, o.y.value, o.width.value, o.height.value) for o in wall.openings)
    return (wall.width.value, wall.height.value, wall.material_code, wall.stone_thickness_mm.value,
            wall.fixing_system, wall.substrate, wall.max_panel_height_mm,
            wall.preferred_panel_width_mm, openings)


def compare_revisions(old: ProjectSpec, new: ProjectSpec) -> RevisionImpact:
    impact = RevisionImpact()
    old_walls = {wall.id: wall for wall in old.walls}
    new_walls = {wall.id: wall for wall in new.walls}
    for wall_id in sorted(set(old_walls) | set(new_walls)):
        if wall_id not in old_walls:
            impact.changed_objects.append(wall_id)
            impact.reasons.append(f"{wall_id} added")
        elif wall_id not in new_walls:
            impact.changed_objects.append(wall_id)
            impact.reasons.append(f"{wall_id} removed")
        elif _wall_signature(old_walls[wall_id]) != _wall_signature(new_walls[wall_id]):
            impact.changed_objects.append(wall_id)
            impact.reasons.append(f"{wall_id} geometry/material/fixing changed")
    if impact.changed_objects:
        impact.affected_sheets = ["SD-01", "SD-02", "SD-03", "SD-04", "SD-05"]
    return impact
