from __future__ import annotations

import math
import re
from typing import Iterable, List

from .models import OpeningSpec, Panel, WallSpec


def _cuts(length: float, preferred: float, forced: Iterable[float]) -> List[float]:
    points = {0.0, float(length)}
    for p in forced:
        if 0 < p < length:
            points.add(float(p))
    anchors = sorted(points)
    result = {0.0, float(length), *anchors}
    for a, b in zip(anchors, anchors[1:]):
        span = b - a
        count = max(1, math.ceil(span / preferred))
        step = span / count
        for i in range(1, count):
            result.add(round(a + step * i, 6))
    return sorted(result)


def _inside_opening(x0: float, y0: float, x1: float, y1: float, openings: List[OpeningSpec]) -> bool:
    for op in openings:
        ox0, oy0 = op.x.value, op.y.value
        ox1, oy1 = ox0 + op.width.value, oy0 + op.height.value
        if x0 >= ox0 and x1 <= ox1 and y0 >= oy0 and y1 <= oy1:
            return True
    return False


def panelize_wall(wall: WallSpec) -> List[Panel]:
    width, height = wall.width.value, wall.height.value
    max_h = float(wall.max_panel_height_mm or 700)
    preferred_w = float(wall.preferred_panel_width_mm or min(1200.0, width))
    forced_x, forced_y = [], []
    for op in wall.openings:
        forced_x.extend([op.x.value, op.x.value + op.width.value])
        forced_y.extend([op.y.value, op.y.value + op.height.value])
    xs = _cuts(width, preferred_w, forced_x)
    ys = _cuts(height, max_h, forced_y)
    panels: List[Panel] = []
    number = 1
    prefix = re.sub(r"[^A-Z0-9]+", "-", f"{wall.elevation}-{wall.id}".upper()).strip("-")
    for row in range(len(ys) - 1):
        for col in range(len(xs) - 1):
            x0, x1, y0, y1 = xs[col], xs[col + 1], ys[row], ys[row + 1]
            if _inside_opening(x0, y0, x1, y1, wall.openings):
                continue
            panels.append(Panel(
                id=f"{prefix}-{number:03d}", wall_id=wall.id,
                x=x0, y=y0, width=x1-x0, height=y1-y0,
                material_code=wall.material_code,
            ))
            number += 1
    return panels
