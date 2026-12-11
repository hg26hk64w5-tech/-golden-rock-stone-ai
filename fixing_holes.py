"""Fixing hole / pin coordinates on every stone (PRELIMINARY - NOT FOR FABRICATION).

Modelled on what stone CAD add-ins publish (back-bolt holes placed on each stone, HS toolbox;
drilling coordinates per panel, HiCAD): the holes are placed from the edge distances of the
approved fixing detail, never from typical values. A value that is not given is an RFI and
no hole is produced, for any stone, until it is.

Two hole kinds:
- back_anchor: a hole drilled into the back face (undercut / back-bolt anchors). Placed at
  side_offset_mm from the left and right edges and bottom_offset_mm / top_offset_mm from the
  bottom and top edges. depth_mm must be less than the stone thickness.
- edge_pin: a hole drilled into the top and bottom edges (pin / dowel / kerf-pin fixings).
  Placed at side_offset_mm from the left and right ends of the edge, edge_hole_from_back_mm from
  the back face into the thickness, depth_mm deep into the stone.

3 holes per stone: three_point_side says which side (top or bottom) keeps the pair and
single_hole_position where the lone hole sits on the other side (left, centre or right). Both
are engineering choices with no default (same rule as cladding.BracketLayout).

Coordinates are per stone, in mm, origin at the stone's lower-left corner seen from the FRONT
(elevation view). x_back_view_mm is the same hole seen from the BACK (stone face down on the
CNC bed): x mirrored. Offsets, diameter and holes per stone may come from the wall plan
(fabrication.fixing_*_offset_mm, fabrication.hole_diameter_mm, stone_fixings_per_piece,
bracket_layout.three_point_side); every value records where it came from.
"""
from __future__ import annotations

import csv
import io
import math
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field

STATUS_NOTE = 'PRELIMINARY - NOT FOR FABRICATION - hole positions follow the stated fixing detail only'
CONVENTION = ('Per stone, mm. Origin = stone lower-left corner seen from the front. '
              'x_back_view_mm = the same hole seen from the back (x mirrored).')
FACES = ('BACK', 'BOTTOM_EDGE', 'TOP_EDGE')


class HolePattern(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    hole_type: Optional[Literal['back_anchor', 'edge_pin']] = None
    holes_per_stone: Optional[Literal[3, 4]] = None
    three_point_side: Optional[Literal['top', 'bottom']] = None
    single_hole_position: Optional[Literal['left', 'centre', 'right']] = None
    side_offset_mm: Optional[float] = Field(default=None, gt=0)
    top_offset_mm: Optional[float] = Field(default=None, gt=0)
    bottom_offset_mm: Optional[float] = Field(default=None, gt=0)
    diameter_mm: Optional[float] = Field(default=None, gt=0)
    depth_mm: Optional[float] = Field(default=None, gt=0)
    edge_hole_from_back_mm: Optional[float] = Field(default=None, gt=0)
    min_edge_distance_mm: Optional[float] = Field(default=None, gt=0)
    min_hole_spacing_mm: Optional[float] = Field(default=None, gt=0)
    source: Optional[str] = Field(default=None, max_length=200)


# value name -> (plan attribute path, label) used when the pattern leaves it empty
_PLAN_FALLBACK = {
    'side_offset_mm': ('fabrication.fixing_side_offset_mm',),
    'top_offset_mm': ('fabrication.fixing_top_offset_mm',),
    'bottom_offset_mm': ('fabrication.fixing_bottom_offset_mm',),
    'diameter_mm': ('fabrication.hole_diameter_mm',),
    'holes_per_stone': ('stone_fixings_per_piece',),
    'three_point_side': ('bracket_layout.three_point_side',),
}


def _from_plan(request, path: str):
    if request is None:
        return None
    if path.startswith('fabrication.'):
        value = request.fabrication.get(path.split('.', 1)[1])
        return value if value is not None and math.isfinite(value) and value > 0 else None
    obj = request
    for part in path.split('.'):
        obj = getattr(obj, part, None)
        if obj is None:
            return None
    return obj


def resolve(pattern: HolePattern, request=None) -> Tuple[Dict[str, Any], Dict[str, str], List[dict]]:
    """The values to drill with, where each came from, and RFIs for what is missing/in conflict."""
    rfis: List[dict] = []
    values: Dict[str, Any] = {}
    sources: Dict[str, str] = {}
    label = f'hole pattern: {pattern.source}' if pattern.source else 'hole pattern'

    def rfi(field, message):
        rfis.append({'id': f'HOLE-{len(rfis) + 1:03d}', 'field': 'holes.' + field, 'status': 'RFI_REQUIRED',
                     'message': message})

    for name in HolePattern.model_fields:
        if name in ('source',):
            continue
        value = getattr(pattern, name)
        if value is not None:
            values[name], sources[name] = value, label
        elif name in _PLAN_FALLBACK:
            plan_value = _from_plan(request, _PLAN_FALLBACK[name][0])
            if plan_value is not None:
                values[name], sources[name] = plan_value, 'plan ' + _PLAN_FALLBACK[name][0]

    kind = values.get('hole_type')
    needed = ['hole_type', 'holes_per_stone', 'side_offset_mm', 'diameter_mm', 'depth_mm']
    if kind == 'back_anchor':
        needed += ['top_offset_mm', 'bottom_offset_mm']
    if kind == 'edge_pin':
        needed += ['edge_hole_from_back_mm']
    if values.get('holes_per_stone') == 3:
        needed += ['three_point_side', 'single_hole_position']
    for name in needed:
        if name not in values:
            rfi(name, f'{name} is not in the approved fixing detail input; holes are withheld until it is given.')
    return values, sources, rfis


def _holes_for(stone: Dict[str, Any], v: Dict[str, Any]) -> Tuple[List[dict], List[str]]:
    """Holes of one stone, or ([], problems) when the stated values do not fit this stone."""
    w, h, t = stone['width_mm'], stone['height_mm'], stone['thickness_mm']
    side, d, depth = v['side_offset_mm'], v['diameter_mm'], v['depth_mm']
    problems: List[str] = []
    kind = v['hole_type']
    if 2 * side >= w:
        problems.append(f'side offsets 2 x {side:g} reach across the {w:g} mm width')
    if kind == 'back_anchor':
        bottom_y, top_y, faces = v['bottom_offset_mm'], h - v['top_offset_mm'], ('BACK', 'BACK')
        if v['bottom_offset_mm'] + v['top_offset_mm'] >= h:
            problems.append(f"top + bottom offsets {v['top_offset_mm']:g} + {v['bottom_offset_mm']:g} reach across the {h:g} mm height")
    else:
        bottom_y, top_y, faces = 0.0, h, ('BOTTOM_EDGE', 'TOP_EDGE')
        if 2 * depth >= h:
            problems.append(f'two pins {depth:g} mm deep meet inside the {h:g} mm height')
    if problems:
        return [], problems

    left, right, centre = side, w - side, w / 2
    single_x = {'left': left, 'centre': centre, 'right': right}.get(v.get('single_hole_position'))
    if v['holes_per_stone'] == 4:
        spots = [(left, bottom_y, faces[0]), (right, bottom_y, faces[0]), (left, top_y, faces[1]), (right, top_y, faces[1])]
    elif v['three_point_side'] == 'top':
        spots = [(single_x, bottom_y, faces[0]), (left, top_y, faces[1]), (right, top_y, faces[1])]
    else:
        spots = [(left, bottom_y, faces[0]), (right, bottom_y, faces[0]), (single_x, top_y, faces[1])]

    holes = []
    for i, (x, y, face) in enumerate(spots, 1):
        hole = dict(id=f'H{i}', face=face, x_mm=round(x, 3), y_mm=round(y, 3), x_back_view_mm=round(w - x, 3),
                    diameter_mm=d, depth_mm=depth)
        if face != 'BACK':
            hole['from_back_mm'] = v['edge_hole_from_back_mm']
        holes.append(hole)

    edge_min = v.get('min_edge_distance_mm')
    if edge_min is not None:
        for hole in holes:
            if hole['face'] == 'BACK':
                dist = min(hole['x_mm'], w - hole['x_mm'], hole['y_mm'], h - hole['y_mm'])
            else:
                dist = min(hole['x_mm'], w - hole['x_mm'], hole['from_back_mm'], t - hole['from_back_mm'])
            if dist < edge_min - 1e-9:
                problems.append(f"{hole['id']} is {dist:g} mm from an edge, less than the {edge_min:g} mm minimum")
    spacing = v.get('min_hole_spacing_mm')
    if spacing is not None:
        for i, a in enumerate(holes):
            for b in holes[i + 1:]:
                if a['face'] == b['face'] or a['face'] == 'BACK':
                    gap = math.hypot(a['x_mm'] - b['x_mm'], a['y_mm'] - b['y_mm'])
                    if gap < spacing - 1e-9:
                        problems.append(f"{a['id']}-{b['id']} are {gap:g} mm apart, less than the {spacing:g} mm minimum")
    return ([], problems) if problems else (holes, [])


def hole_layout(stones: List[Dict[str, Any]], pattern: HolePattern, request=None) -> Dict[str, Any]:
    values, sources, rfis = resolve(pattern, request)

    def rfi(field, message):
        rfis.append({'id': f'HOLE-{len(rfis) + 1:03d}', 'field': 'holes.' + field, 'status': 'RFI_REQUIRED',
                     'message': message})

    complete = not rfis
    if complete:  # whole-pattern conflicts against the stone thickness
        for t in sorted({s['thickness_mm'] for s in stones}):
            if values['hole_type'] == 'back_anchor' and values['depth_mm'] >= t:
                rfi('depth_mm', f"Back-anchor depth {values['depth_mm']:g} mm reaches through the {t:g} mm stone.")
            if values['hole_type'] == 'edge_pin':
                if values['diameter_mm'] >= t:
                    rfi('diameter_mm', f"Pin hole diameter {values['diameter_mm']:g} mm is not less than the {t:g} mm stone.")
                fb, r = values['edge_hole_from_back_mm'], values['diameter_mm'] / 2
                if fb - r <= 0 or fb + r >= t:
                    rfi('edge_hole_from_back_mm', f'A {values["diameter_mm"]:g} mm hole {fb:g} mm from the back breaks out of the {t:g} mm stone.')
        complete = not rfis

    out = []
    for s in stones:
        holes, problems = _holes_for(s, values) if complete else ([], [])
        for p in problems:
            rfi(s['panel_id'], f"{s['panel_id']} ({s['mark']}, {s['width_mm']:g} x {s['height_mm']:g}): {p}; holes withheld for this stone.")
        out.append({**s, 'holes': holes})
    return dict(status='RFI_REQUIRED' if rfis else 'REVIEW_REQUIRED', note=STATUS_NOTE, convention=CONVENTION,
                values=values, sources=sources, stones=out, hole_count=sum(len(s['holes']) for s in out), rfis=rfis)


CSV_FIELDS = ['panel_id', 'wall_id', 'mark', 'hole_id', 'face', 'x_mm', 'y_mm', 'x_back_view_mm', 'from_back_mm',
              'diameter_mm', 'depth_mm', 'stone_width_mm', 'stone_height_mm', 'stone_thickness_mm']


def holes_csv(layout: Dict[str, Any]) -> str:
    """One row per hole (Excel / CNC friendly). Stones whose holes are withheld have no rows."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator='\n')
    writer.writeheader()
    for s in layout['stones']:
        for h in s['holes']:
            writer.writerow(dict(panel_id=s['panel_id'], wall_id=s['wall_id'], mark=s['mark'], hole_id=h['id'],
                                 face=h['face'], x_mm=h['x_mm'], y_mm=h['y_mm'], x_back_view_mm=h['x_back_view_mm'],
                                 from_back_mm=h.get('from_back_mm', ''), diameter_mm=h['diameter_mm'],
                                 depth_mm=h['depth_mm'], stone_width_mm=s['width_mm'], stone_height_mm=s['height_mm'],
                                 stone_thickness_mm=s['thickness_mm']))
    return buf.getvalue()


def _esc(text: Any) -> str:
    return str(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _fmt(v: float) -> str:
    return f'{v:.1f}'.rstrip('0').rstrip('.')


def holes_sheet_svg(layout: Dict[str, Any], max_marks: int = 24) -> str:
    """One drawing per mark: stone outline seen from the front, every hole at true size with
    its x/y from the stone's lower-left corner, edge pins shown dashed into the edge."""
    groups: Dict[str, Dict[str, Any]] = {}
    for s in layout['stones']:
        g = groups.setdefault(s['mark'] or s['panel_id'], {'stone': s, 'count': 0, 'withheld': 0})
        g['count'] += 1
        g['withheld'] += not s['holes']
    marks = list(groups.items())[:max_marks]
    cell_w, cell_h = 1500.0, 1250.0
    cols = 1 if len(marks) <= 1 else 2
    rows = max(1, math.ceil(len(marks) / cols))
    width, height = cols * cell_w, rows * cell_h + 260
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:g} {height:g}" width="{width / 2:g}" height="{height / 2:g}" '
             'font-family="DejaVu Sans, Arial, sans-serif">',
             '<style>.o{fill:#f4efe6;stroke:#222;stroke-width:3}.hole{fill:#fff;stroke:#c00000;stroke-width:3}'
             '.pin{stroke:#c00000;stroke-width:4;stroke-dasharray:12 8}.dim{stroke:#1f4e79;stroke-width:2}'
             '.t{fill:#222}.d{fill:#1f4e79}.r{fill:#c00000}</style>',
             f'<rect width="{width:g}" height="{height:g}" fill="#fff"/>',
             '<text x="40" y="70" font-size="46" class="t" font-weight="bold">Fixing holes per stone - view from FRONT</text>',
             f'<text x="40" y="125" font-size="30" class="r">{_esc(layout["note"])}</text>',
             '<text x="40" y="170" font-size="28" class="t">mm from each stone\'s lower-left corner. '
             'CNC (face down): use x_back_view_mm.</text>']
    for n, (mark, g) in enumerate(marks):
        s = g['stone']
        ox, oy = (n % cols) * cell_w, 260 + (n // cols) * cell_h
        w, h = s['width_mm'], s['height_mm']
        k = min((cell_w - 360) / w, (cell_h - 420) / h)
        x0, y0 = ox + 230, oy + 150 + h * k  # stone lower-left on the sheet

        def X(x):
            return x0 + x * k

        def Y(y):
            return y0 - y * k
        parts.append(f'<text x="{ox + 40:g}" y="{oy + 60:g}" font-size="40" class="t" font-weight="bold">'
                     f'{_esc(mark)}  x {g["count"]}   {_fmt(w)} x {_fmt(h)} x {_fmt(s["thickness_mm"])}</text>')
        parts.append(f'<rect class="o" x="{X(0):.2f}" y="{Y(h):.2f}" width="{w * k:.2f}" height="{h * k:.2f}"/>')
        if not s['holes']:
            parts.append(f'<text x="{X(w / 2):.2f}" y="{Y(h / 2):.2f}" font-size="40" class="r" text-anchor="middle">'
                         f'RFI - holes withheld ({g["withheld"]} stone(s))</text>')
            xs, ys = [0.0, w], [0.0, h]
        else:
            for hole in s['holes']:
                cx, cy = X(hole['x_mm']), Y(hole['y_mm'])
                r = max(hole['diameter_mm'] / 2 * k, 1)
                if hole['face'] != 'BACK':
                    into = hole['depth_mm'] * k * (1 if hole['face'] == 'BOTTOM_EDGE' else -1)
                    parts.append(f'<line class="pin" x1="{cx:.2f}" y1="{cy:.2f}" x2="{cx:.2f}" y2="{cy - into:.2f}"/>')
                parts.append(f'<circle class="hole" cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.3f}"/>')
                parts.append(f'<line class="dim" x1="{cx - 3 * r - 10:.2f}" y1="{cy:.2f}" x2="{cx + 3 * r + 10:.2f}" y2="{cy:.2f}"/>'
                             f'<line class="dim" x1="{cx:.2f}" y1="{cy - 3 * r - 10:.2f}" x2="{cx:.2f}" y2="{cy + 3 * r + 10:.2f}"/>')
                if hole['face'] == 'BOTTOM_EDGE':
                    label_y = cy - hole['depth_mm'] * k - 20
                elif hole['face'] == 'TOP_EDGE':
                    label_y = cy + hole['depth_mm'] * k + 45
                else:
                    label_y = cy + (52 if hole['y_mm'] <= h / 2 else -30)
                parts.append(f'<text x="{cx:.2f}" y="{label_y:.2f}" font-size="30" class="t" text-anchor="middle" font-weight="bold">{hole["id"]}</text>')
            xs = sorted({0.0, w, *(hl['x_mm'] for hl in s['holes'])})
            ys = sorted({0.0, h, *(hl['y_mm'] for hl in s['holes'])})
            first = s['holes'][0]
            kind = 'back anchor' if first['face'] == 'BACK' else f"edge pin, {_fmt(first['from_back_mm'])} from back"
            parts.append(f'<text x="{ox + 40:g}" y="{oy + 108:g}" font-size="30" class="t">'
                         f'{len(s["holes"])} x {kind}, dia {_fmt(first["diameter_mm"])}, depth {_fmt(first["depth_mm"])}</text>')
        # chain dimensions: hole x positions under the stone, y positions left of it
        base = Y(0) + 70
        parts.append(f'<line class="dim" x1="{X(0):.2f}" y1="{base:.2f}" x2="{X(w):.2f}" y2="{base:.2f}"/>')
        for a, b in zip(xs, xs[1:]):
            parts.append(f'<line class="dim" x1="{X(a):.2f}" y1="{base - 14:.2f}" x2="{X(a):.2f}" y2="{base + 14:.2f}"/>'
                         f'<text x="{X((a + b) / 2):.2f}" y="{base - 14:.2f}" font-size="30" class="d" text-anchor="middle">{_fmt(b - a)}</text>')
        parts.append(f'<line class="dim" x1="{X(w):.2f}" y1="{base - 14:.2f}" x2="{X(w):.2f}" y2="{base + 14:.2f}"/>')
        side = X(0) - 70
        parts.append(f'<line class="dim" x1="{side:.2f}" y1="{Y(0):.2f}" x2="{side:.2f}" y2="{Y(h):.2f}"/>')
        for a, b in zip(ys, ys[1:]):
            my = Y((a + b) / 2)
            parts.append(f'<line class="dim" x1="{side - 14:.2f}" y1="{Y(a):.2f}" x2="{side + 14:.2f}" y2="{Y(a):.2f}"/>'
                         f'<text x="{side - 16:.2f}" y="{my:.2f}" font-size="30" class="d" text-anchor="middle" '
                         f'transform="rotate(-90 {side - 16:.2f} {my:.2f})">{_fmt(b - a)}</text>')
        parts.append(f'<line class="dim" x1="{side - 14:.2f}" y1="{Y(h):.2f}" x2="{side + 14:.2f}" y2="{Y(h):.2f}"/>')
        parts.append(f'<text x="{X(w / 2):.2f}" y="{base + 50:.2f}" font-size="30" class="t" text-anchor="middle">overall {_fmt(w)} x {_fmt(h)}</text>')
    if len(groups) > max_marks:
        parts.append(f'<text x="40" y="{height - 30:g}" font-size="28" class="r">{len(groups) - max_marks} more marks not drawn; see the CSV.</text>')
    rfis = layout['rfis']
    if rfis:
        parts.append(f'<text x="40" y="215" font-size="26" class="r">{len(rfis)} RFI(s): '
                     f'{_esc("; ".join(r["field"] for r in rfis[:6]))}{" ..." if len(rfis) > 6 else ""}</text>')
    parts.append('</svg>')
    return ''.join(parts)
