"""Walls whose panels are given explicitly (verified data, e.g. an approved shop drawing's parts)
instead of being divided by the engine: irregular parts, return and TOP strips, shaped stones.

wall['panels'] = {"value": [{"id", "bbox_mm": [x0, y0, x1, y1], "top_strip"?, "strip"?, "poly_mm"?}],
                  "verified": true, "source": "..."}   (mm, wall-local; width / height = the part's size)

The engine then draws, numbers and schedules exactly these panels. Checks: verified + sourced,
finite, positive, inside the wall, no two panels overlapping, ids unique. Panels over the
project's size limits are listed as warnings (they are the source's; the RFI register asks).
"""
from __future__ import annotations

import math
import re
from typing import Dict, List, Tuple


CORNER_MM = 60.0   # crossing returns drawn as a small square at a corner: as drawn, not a clash


def _shape(p):
    from shapely.geometry import Polygon, box
    if p.get('poly_mm'):
        g = Polygon(p['poly_mm'])
        return g if g.is_valid else g.buffer(0)
    return box(*p['bbox_mm'])


def _overlaps(wall_id, panels, warnings) -> List[str]:
    """True-shape overlaps (L-shaped stones use their outline). Slivers under 1 mm wide are drawing
    rounding; a corner square up to CORNER_MM a side is where two returns cross (warning); anything
    else is an error."""
    errors = []
    rects = sorted(panels, key=lambda p: p['bbox_mm'][0])
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            if b['bbox_mm'][0] >= a['bbox_mm'][2]:
                break
            ab, bb = a['bbox_mm'], b['bbox_mm']
            if min(ab[2], bb[2]) - max(ab[0], bb[0]) <= 1 or min(ab[3], bb[3]) - max(ab[1], bb[1]) <= 1:
                continue
            ov = _shape(a).intersection(_shape(b))
            if ov.area <= 1.0:
                continue
            x0, y0, x1, y1 = ov.bounds
            if min(x1 - x0, y1 - y0) <= 1:
                continue
            if max(x1 - x0, y1 - y0) <= CORNER_MM:
                warnings.append(f"{wall_id}: panels {a['id']} and {b['id']} cross at a corner ({x1 - x0:.0f} x {y1 - y0:.0f} mm, as drawn)")
            else:
                errors.append(f"{wall_id}: panels {a['id']} and {b['id']} overlap ({ov.area:.0f} mm2)")
    return errors


def validate(wall: dict) -> Tuple[List[dict], List[str], List[str]]:
    """Returns (panels, errors, warnings) for a wall's explicit panels; ([], [], []) if none."""
    d = wall.get('panels')
    if d is None:
        return [], [], []
    errors, warnings = [], []
    if not isinstance(d, dict) or d.get('verified') is not True or not isinstance(d.get('source'), str) or not d['source'].strip():
        return [], [f"{wall.get('id')}: explicit panels must be verified and carry a source"], []
    panels = d.get('value')
    if not isinstance(panels, list) or not panels:
        return [], [f"{wall.get('id')}: explicit panel list is empty"], []
    W, H = wall.get('width'), wall.get('height')
    seen, out = set(), []
    for p in panels:
        pid, b = p.get('id'), p.get('bbox_mm')
        if not isinstance(pid, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,40}', pid) or pid in seen:
            errors.append(f'{wall.get("id")}: panel id {pid!r} missing, unsafe or duplicated')
            continue
        seen.add(pid)
        if not (isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in b)):
            errors.append(f'{wall.get("id")}: panel {pid} bbox must be four finite mm numbers')
            continue
        if b[2] - b[0] <= 0 or b[3] - b[1] <= 0:
            errors.append(f'{wall.get("id")}: panel {pid} has no size')
            continue
        if b[0] < -1 or b[1] < -1 or b[2] > W + 1 or b[3] > H + 1:
            errors.append(f'{wall.get("id")}: panel {pid} outside the {W} x {H} mm part')
            continue
        out.append(p)
    errors += _overlaps(wall.get('id'), out, warnings)
    limit_h = wall.get('max_panel_height_mm', 700)
    for p in out:
        a = p['bbox_mm']
        if not p.get('top_strip') and not p.get('strip') and a[3] - a[1] > limit_h + 1:
            warnings.append(f"{wall.get('id')}: panel {p['id']} {a[2] - a[0]:.0f} x {a[3] - a[1]:.0f} mm over the {limit_h:g} mm panel height")
    return out, errors, warnings


def apply(pkg: dict, raw_walls: List[dict]) -> Dict[str, object]:
    """Replace the engine's panelization of every wall that carries explicit panels."""
    models = {m['facade']['id']: m for m in pkg['facade_models']}
    result = dict(explicit_walls=[], errors=[], warnings=[])
    for w in raw_walls:
        panels, errors, warnings = validate(w)
        result['errors'] += errors
        result['warnings'] += warnings
        if not panels or errors:
            continue
        model = models.get(w['elevation'])
        if model is None:
            result['errors'].append(f"{w['id']}: no facade model for elevation {w['elevation']}")
            continue
        prefix = re.sub(r'[^A-Z0-9]+', '-', str(w['elevation']).upper()).strip('-')
        new = []
        for p in panels:
            a = p['bbox_mm']
            q = dict(id=f"{prefix}-{p['id']}", bbox_mm=[float(v) for v in a], net_area_mm2=(a[2] - a[0]) * (a[3] - a[1]),
                     top_strip=bool(p.get('top_strip')), strip=bool(p.get('strip')))
            if p.get('poly_mm'):
                q['poly_mm'] = p['poly_mm']
            new.append(q)
        model['panelization'] = dict(panels=new, explicit=True, source=w['panels']['source'])
        model['facade']['draw_outline'] = False
        result['explicit_walls'].append(w['id'])
    return result
