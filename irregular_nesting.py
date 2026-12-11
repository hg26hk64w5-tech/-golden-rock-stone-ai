"""Nesting of irregular stone parts (polygons) on slabs, with rotation only where it is allowed.

Rectangular facade panels keep the bridge-saw plan in slab_nesting.py (guillotine strips, no
rotation). This module is for parts a CNC or waterjet cuts: tops, returns, trapezoids, arch
pieces. Rules:
- A part is rotated only when it is flagged `no_grain` (the engineer states the stone has no
  grain / vein direction to keep). Every other part keeps its drawn orientation, as today.
- Parts are at least one cutting kerf apart (shortest distance between outlines) and stay
  inside the trimmed slab.
- Placement: largest parts first, bottom-left: candidate positions next to parts already on the
  slab, then slid down and left as far as the shapes allow, so sloped edges can interlock.
It is a heuristic, not an optimum. The same parts are also planned the current way (their
bounding rectangles, guillotine strips, no rotation) so the gain is visible.
Output is PRELIMINARY - NOT FOR FABRICATION.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Tuple

import numpy as np
import shapely
from pydantic import BaseModel, ConfigDict, Field, field_validator
from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.ops import polylabel
from shapely.validation import explain_validity

from slab_nesting import nest as guillotine_nest

PRELIMINARY = 'PRELIMINARY - NOT FOR FABRICATION'
MAX_INSTANCES = 300
# Finer rotation steps try many more orientations per part, so fewer parts fit in one request's time.
STEP_LIMITS = {90: 300, 45: 150, 15: 60}
EPS_AREA = 1e-3  # mm2; touching shapes are fine, overlapping ones are not


class Part(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    id: str = Field(min_length=1, max_length=40)
    # Closed outline in mm, as drawn with the grain direction along +y; last point need not repeat.
    outline_mm: List[Tuple[float, float]] = Field(min_length=3, max_length=500)
    quantity: int = Field(default=1, ge=1, le=MAX_INSTANCES)
    # True only when the stone has no grain / vein direction to keep: the part may then be rotated.
    no_grain: bool = False

    @field_validator('outline_mm')
    @classmethod
    def _valid_polygon(cls, pts):
        poly = Polygon(pts)
        if not poly.is_valid:
            raise ValueError('outline is not a simple polygon: ' + explain_validity(poly))
        if poly.area <= 0:
            raise ValueError('outline has no area')
        return pts


class Slab(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    width_mm: float = Field(gt=0, le=10000)
    height_mm: float = Field(gt=0, le=10000)
    kerf_mm: float = Field(ge=0, le=50)
    edge_trim_mm: float = Field(ge=0, le=500)


class IrregularRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    parts: List[Part] = Field(min_length=1, max_length=200)
    slab: Slab
    # Rotation steps tried for no-grain parts (0, step, 2*step ... < 360).
    rotation_step_deg: Literal[90, 45, 15] = 90


def _norm(poly: Polygon) -> Polygon:
    minx, miny, _, _ = poly.bounds
    return affinity.translate(poly, -minx, -miny)


def _rotations(part: Part, step: int) -> List[Tuple[int, Polygon]]:
    base = _norm(Polygon(part.outline_mm))
    if not part.no_grain:
        return [(0, base)]
    out, seen = [], []
    for a in range(0, 360, step):
        p = _norm(affinity.rotate(base, a, origin=(0, 0)))
        # skip orientations that give the same shape (e.g. a rectangle at 180 degrees)
        if any(abs(q.symmetric_difference(p).area) < EPS_AREA for q in seen):
            continue
        seen.append(p)
        out.append((a, p))
    return out


class _Sheet:
    def __init__(self, usable: Polygon, kerf: float):
        self.usable = usable
        self.kerf = kerf
        self.placed: List[Polygon] = []
        self._arr = np.array([], dtype=object)
        self.parts: List[Dict[str, Any]] = []
        self.failed: set = set()   # (part id, angle) that did not fit; a fuller slab cannot take them

    def free(self, poly: Polygon) -> bool:
        """Inside the trimmed slab and at least one kerf away from every part already placed."""
        if not self.usable.covers(poly):
            return False
        if not self.placed:
            return True
        if self.kerf > 0:
            return float(shapely.distance(self._arr, poly).min()) >= self.kerf - 1e-6
        return float(shapely.area(shapely.intersection(self._arr, poly)).max()) <= EPS_AREA

    def place(self, shape: Polygon) -> Optional[Tuple[float, float]]:
        """Lowest, then leftmost, free position for this shape (lower-left of its bounding box)."""
        x0, y0, x1, y1 = self.usable.bounds
        # Start points: the trim corner, just past every placed part, and also dropped in from the
        # top / right edge so a turned part can slide down into the notch beside a sloping one.
        w, h = shape.bounds[2], shape.bounds[3]
        xs = sorted({x0, max(x0, x1 - w)} | {q.bounds[2] + self.kerf for q in self.placed})
        ys = sorted({y0, max(y0, y1 - h)} | {q.bounds[3] + self.kerf for q in self.placed})
        best = None
        for x in xs:
            for y in ys:
                if best is not None and (y, x) >= best:
                    break
                if self.free(affinity.translate(shape, x, y)):
                    x2, y2 = self._slide(shape, x, y)
                    if best is None or (y2, x2) < best:
                        best = (y2, x2)
                    break
        return None if best is None else (best[1], best[0])

    def _slide(self, shape, x, y):
        moved = True
        while moved:
            moved = False
            for axis in (1, 0):
                step = 64.0
                while step >= 0.5:
                    nx, ny = (x - step, y) if axis == 0 else (x, y - step)
                    if self.free(affinity.translate(shape, nx, ny)):
                        x, y, moved = nx, ny, True
                    else:
                        step /= 2
        return x, y

    def add_obstacle(self, poly: Polygon):
        """An area no part may use (a marked slab defect); kept a kerf away like a part."""
        self.placed.append(poly)
        self._arr = np.array(self.placed, dtype=object)

    def add(self, poly: Polygon, info: Dict[str, Any]):
        self.placed.append(poly)
        self._arr = np.array(self.placed, dtype=object)
        self.parts.append(info)


def _r(v: float) -> float:
    return round(float(v), 2)


def nest_irregular(req: IrregularRequest) -> Dict[str, Any]:
    s = req.slab
    total = sum(p.quantity for p in req.parts)
    if total > MAX_INSTANCES:
        raise ValueError(f'{total} parts in one request; the limit is {MAX_INSTANCES}. Split the request.')
    if any(p.no_grain for p in req.parts) and total > STEP_LIMITS[req.rotation_step_deg]:
        raise ValueError(f'{total} parts with {req.rotation_step_deg} degree rotation steps; the limit is '
                         f'{STEP_LIMITS[req.rotation_step_deg]}. Use a coarser step or split the request.')
    usable = box(s.edge_trim_mm, s.edge_trim_mm, s.width_mm - s.edge_trim_mm, s.height_mm - s.edge_trim_mm)
    instances = []
    for p in req.parts:
        rots = _rotations(p, req.rotation_step_deg)
        for n in range(1, p.quantity + 1):
            instances.append((p, n, rots))
    instances.sort(key=lambda t: (-t[2][0][1].area, t[0].id, t[1]))

    sheets: List[_Sheet] = []
    unplaced = []
    for part, n, rots in instances:
        if not any(usable.covers(affinity.translate(shape, s.edge_trim_mm, s.edge_trim_mm)) for _, shape in rots):
            unplaced.append(dict(id=part.id, instance=n, reason='larger than the trimmed slab in every allowed '
                                 'orientation'))
            continue
        done = False
        for sheet in sheets + [None]:
            if sheet is None:
                sheet = _Sheet(usable, s.kerf_mm)
                sheets.append(sheet)
            best = None
            for angle, shape in rots:
                if (part.id, angle) in sheet.failed:
                    continue
                pos = sheet.place(shape)
                if pos is None:
                    sheet.failed.add((part.id, angle))
                if pos and (best is None or (pos[1], pos[0], angle) < (best[1][1], best[1][0], best[0])):
                    best = (angle, pos, shape)
            if best:
                angle, (x, y), shape = best
                placed = affinity.translate(shape, x, y)
                sheet.add(placed, dict(id=part.id, instance=n, rotation_deg=angle, no_grain=part.no_grain,
                                       x_mm=_r(x), y_mm=_r(y), area_m2=round(placed.area / 1e6, 4),
                                       outline_mm=[[_r(a), _r(b)] for a, b in list(placed.exterior.coords)[:-1]]))
                done = True
                break
        if not done:  # cannot happen: a fresh slab always takes a part that fits the trimmed slab
            unplaced.append(dict(id=part.id, instance=n, reason='no position found'))
    sheets = [sh for sh in sheets if sh.parts]

    slab_area = s.width_mm * s.height_mm / 1e6
    part_area = sum(p['area_m2'] for sh in sheets for p in sh.parts)
    order = slab_area * len(sheets)
    irregular = dict(slabs_required=len(sheets), stone_order_m2=round(order, 4),
                     part_area_m2=round(part_area, 4), yield_pct=round(100 * part_area / order, 2) if sheets else None)

    # The current way: bounding rectangles, guillotine strips, no rotation.
    rects = []
    for p in req.parts:
        minx, miny, maxx, maxy = Polygon(p.outline_mm).bounds
        rects += [dict(id=f'{p.id}#{n}', width_mm=maxx - minx, height_mm=maxy - miny) for n in range(1, p.quantity + 1)]
    g = guillotine_nest(rects, s.width_mm, s.height_mm, s.kerf_mm, s.edge_trim_mm)
    current = dict(slabs_required=g['slabs_required'], stone_order_m2=g['stone_order_m2'],
                   yield_pct=round(100 * part_area / g['stone_order_m2'], 2) if g['slabs_required'] else None,
                   unplaced=len(g['unplaced']),
                   method='bounding rectangles, guillotine strips (bridge saw), no rotation')
    rotated = sum(1 for sh in sheets for p in sh.parts if p['rotation_deg'])
    warnings = []
    if any(not p.no_grain for p in req.parts) and any(p.no_grain for p in req.parts):
        warnings.append('Only parts flagged no_grain were rotated; the others keep their drawn orientation.')
    return dict(
        status=PRELIMINARY,
        method=f'Polygon bottom-left fill with sliding, largest first; kerf {s.kerf_mm:g} mm between parts; '
               f'rotation in {req.rotation_step_deg} degree steps for no-grain parts only.',
        slab_size_mm=[s.width_mm, s.height_mm], kerf_mm=s.kerf_mm, edge_trim_mm=s.edge_trim_mm,
        slabs=[dict(slab=i + 1, parts=sh.parts) for i, sh in enumerate(sheets)],
        unplaced=unplaced, rotated_parts=rotated, irregular=irregular, current_method=current,
        slabs_saved=(current['slabs_required'] - irregular['slabs_required']) if not g['unplaced'] else None,
        warnings=warnings,
        limitations=['Cut by CNC / waterjet: a bridge saw cannot follow these outlines.',
                     'Heuristic placement, not a proven minimum number of slabs.',
                     'Slab defects and vein matching are not modelled.'])


def _n(count: int, word: str) -> str:
    return f'{count} {word}' + ('' if count == 1 else 's')


def _esc(text: Any) -> str:
    return str(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def nesting_svg(result: Dict[str, Any], max_slabs: int = 6) -> str:
    """Each slab with its parts; rotated parts in blue with their angle, grain-kept parts in beige
    with a grain arrow. Slabs side by side, two per row."""
    sw, sh = result['slab_size_mm']
    trim = result['edge_trim_mm']
    slabs = result['slabs'][:max_slabs]
    cols = 2 if len(slabs) > 1 else 1
    cell_w = 640.0 if cols == 2 else 1000.0
    k = cell_w / sw
    cell_h = sh * k
    margin, top, gap = 30.0, 110.0, 60.0
    rows = max(1, (len(slabs) + cols - 1) // cols)
    width = margin * 2 + cols * cell_w + (cols - 1) * gap
    height = top + rows * (cell_h + gap) + 30
    irr, cur = result['irregular'], result['current_method']
    head = (f"{_n(irr['slabs_required'], 'slab')}, yield {irr['yield_pct']}% · current way (rectangles, no "
            f"rotation): {_n(cur['slabs_required'], 'slab')}, yield {cur['yield_pct']}%")
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
           f'viewBox="0 0 {width:.0f} {height:.0f}" font-family="Helvetica, Arial, sans-serif">',
           f'<rect width="{width:.0f}" height="{height:.0f}" fill="#ffffff"/>',
           f'<text x="{margin}" y="36" font-size="26" font-weight="bold">Irregular parts on slabs</text>',
           f'<text x="{margin}" y="68" font-size="18">{_esc(head)}</text>',
           f'<text x="{margin}" y="94" font-size="15" fill="#555">Blue = no grain, may turn (angle shown) · beige = '
           f'grain kept (arrow) · {result["rotated_parts"]} turned · kerf {result["kerf_mm"]:g} mm</text>']
    for i, slab in enumerate(slabs):
        ox = margin + (i % cols) * (cell_w + gap)
        oy = top + (i // cols) * (cell_h + gap)

        def P(x, y):
            return ox + x * k, oy + (sh - y) * k
        out.append(f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" fill="#f7f7f7" '
                   f'stroke="#333" stroke-width="1.5"/>')
        tx, ty = P(trim, sh - trim)
        out.append(f'<rect x="{tx:.1f}" y="{ty:.1f}" width="{(sw - 2 * trim) * k:.1f}" height="{(sh - 2 * trim) * k:.1f}" '
                   f'fill="none" stroke="#999" stroke-dasharray="5 4"/>')
        out.append(f'<text x="{ox:.1f}" y="{oy + cell_h + 24:.1f}" font-size="16">Slab {slab["slab"]} · '
                   f'{_n(len(slab["parts"]), "part")}</text>')
        fs = 13 if cols == 2 else 16
        for p in slab['parts']:
            pts = ' '.join('%.1f,%.1f' % P(x, y) for x, y in p['outline_mm'])
            rot = p['rotation_deg'] != 0
            free = p['no_grain']
            fill, stroke = ('#d9e8fb', '#1d5fbf') if free else ('#f3e6cf', '#8a6418')
            out.append(f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
            poly = Polygon(p['outline_mm'])
            c = polylabel(poly, tolerance=1.0)
            cx, cy = P(c.x, c.y)
            label = f"{p['id']}" + (f" {p['rotation_deg']}°" if rot else '')
            out.append(f'<text x="{cx:.1f}" y="{cy:.1f}" font-size="{fs}" text-anchor="middle" fill="{stroke}" '
                       f'font-weight="bold">{_esc(label)}</text>')
            if not free:  # grain arrow, pointing up the slab
                out.append(f'<path d="M{cx:.1f},{cy + 26:.1f} L{cx:.1f},{cy + 8:.1f} M{cx - 4:.1f},{cy + 13:.1f} '
                           f'L{cx:.1f},{cy + 8:.1f} L{cx + 4:.1f},{cy + 13:.1f}" stroke="{stroke}" fill="none" '
                           f'stroke-width="1.5"/>')
    if len(result['slabs']) > max_slabs:
        out.append(f'<text x="{margin}" y="{height - 10:.0f}" font-size="14">+ {len(result["slabs"]) - max_slabs} more '
                   f'slabs in the JSON</text>')
    out.append(f'<text x="{width - margin:.0f}" y="{height - 10:.0f}" font-size="13" fill="#555" '
               f'text-anchor="end">{PRELIMINARY}</text>')
    out.append('</svg>')
    return '\n'.join(out)
