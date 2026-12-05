from __future__ import annotations

from typing import List

from .models import Panel, QAItem, WallSpec


def check_panels(wall: WallSpec, panels: List[Panel]) -> List[QAItem]:
    issues: List[QAItem] = []
    if len({p.id for p in panels}) != len(panels):
        issues.append(QAItem("DUPLICATE_PANEL_ID", "ERROR", "Panel IDs are not unique.", wall.id))
    for p in panels:
        if p.height > wall.max_panel_height_mm + 0.01:
            issues.append(QAItem("PANEL_TOO_HIGH", "ERROR", f"{p.id} exceeds height rule.", p.id))
        if min(p.width, p.height) < 100:
            issues.append(QAItem("SLIVER_PANEL", "WARNING", f"{p.id} has a side below 100 mm.", p.id))
        for op in wall.openings:
            overlap_x = min(p.x+p.width, op.x.value+op.width.value) - max(p.x, op.x.value)
            overlap_y = min(p.y+p.height, op.y.value+op.height.value) - max(p.y, op.y.value)
            if overlap_x > 0.01 and overlap_y > 0.01:
                issues.append(QAItem("PANEL_CROSSES_OPENING", "ERROR", f"{p.id} overlaps {op.id}.", p.id))
    expected = wall.width.value * wall.height.value
    expected -= sum(o.width.value * o.height.value for o in wall.openings)
    actual = sum(p.width * p.height for p in panels)
    if abs(expected - actual) > 1.0:
        issues.append(QAItem("AREA_CLOSURE", "ERROR", f"Area mismatch {expected-actual:.2f} mm².", wall.id))
    return issues
