"""Stone marks on the elevation sheets (SD-xx), DRAFT.

annotate_numbering writes each stone's mark under its panel id in model space only, so the SD
sheets showed just the small panel id. This adds, on every SD sheet that shows panels:
  - the mark (ST-xx) under each panel id, in black and larger than the id,
  - a light solid fill per panel, one colour per mark, drawn under the joint lines and text,
  - a legend in the title column: each mark on that sheet with its face size and count there.
Marks come from the detail package (project_details.compile_package); nothing is inferred. A panel
id with no package row, or outside every joint outline, is left as it is.
"""
from __future__ import annotations

import collections
from typing import Any, Dict, List, Optional, Tuple

from drafting_standards import snap_text_height  # ISO 3098 lettering sizes (the drafting audit checks them)

LEGEND_TITLE = 'STONE MARKS ON THIS SHEET'
# Light ACI tints that stay readable behind black text; cycled if a project has more marks.
PALETTE = (51, 131, 211, 31, 91, 171, 241, 11, 71, 151, 231, 41, 111, 191, 21, 81, 161, 221, 61, 141, 201,
           1, 3, 4, 5, 6, 30, 40, 50, 70, 90, 110, 130, 150, 170, 190, 210, 230, 250, 8)
TITLE_X, LEGEND_TOP, LEGEND_BOTTOM, COLUMN_GAP = 694.0, 344.0, 260.0, 66.0
ROW = 4.0


def mark_colours(package: Dict[str, Any]) -> Dict[str, int]:
    """Mark -> ACI colour, in stone_types order; unique while marks <= len(PALETTE)."""
    marks = [t['mark'] for t in package['stone_types']]
    return {m: PALETTE[i % len(PALETTE)] for i, m in enumerate(marks)}


def _box(points) -> Tuple[float, float, float, float]:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _outline_of(p, boxes):
    hits = [b for b in boxes if b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]]
    return min(hits, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])) if hits else None


def _empty_cell_under(lay, heading: str):
    """x, top, bottom inside the title-column cell whose heading is `heading`, when nothing but the
    heading is written in it (the engine draws no key plan); None otherwise."""
    head = [t for t in lay.query('TEXT[layer=="GR-TEXT"]') if t.dxf.text == heading]
    if not head:
        return None
    hx, hy = head[0].dxf.insert.x, head[0].dxf.insert.y
    floors = [l.dxf.start.y for l in lay.query('LINE[layer=="GR-BORDER"]')
              if abs(l.dxf.start.y - l.dxf.end.y) < 1e-6 and min(l.dxf.start.x, l.dxf.end.x) <= hx <= max(l.dxf.start.x, l.dxf.end.x)
              and l.dxf.start.y < hy]
    if not floors:
        return None
    top, bottom = hy - 6, max(floors) + 1
    inside = [t for t in lay.query('TEXT') if t is not head[0] and hx - 1 <= t.dxf.insert.x and bottom <= t.dxf.insert.y <= hy + 1]
    return None if inside else (hx, top, bottom)


def _legend_frame(lay) -> Tuple[float, float, float]:
    """x, top, bottom of the free part of the title column, read from the sheet's own notes and
    REVISION / STATUS heading. When the notes leave no room (the ISO 7200 title block fills the
    column), the empty KEY PLAN cell; the v290 sheet positions when the sheet has neither."""
    notes = lay.query('TEXT[layer=="GR-NOTE"]')
    x = min((n.dxf.insert.x for n in notes), default=TITLE_X)
    top = min((n.dxf.insert.y for n in notes), default=LEGEND_TOP + 8) - 8
    rev = [t for t in lay.query('TEXT[layer=="GR-TEXT"]') if t.dxf.text.startswith('REVISION')]
    bottom = rev[0].dxf.insert.y + 12 if rev else LEGEND_BOTTOM
    if top - bottom < 4 * ROW:
        cell = _empty_cell_under(lay, 'KEY PLAN')
        if cell and cell[1] - cell[2] >= 4 * ROW:
            return cell
        top, bottom = LEGEND_TOP, LEGEND_BOTTOM
    return x, top, bottom


def _swatch(lay, x, y, colour):
    h = lay.add_hatch(color=colour, dxfattribs={'layer': 'GR-MARK-LEGEND'})
    h.paths.add_polyline_path([(x, y), (x + 3, y), (x + 3, y + 2.2), (x, y + 2.2)], is_closed=True)


def annotate_elevation_marks(doc, package: Dict[str, Any], prefix: str = 'SD-') -> None:
    for layer, colour in (('GR-PANEL-MARK', 3), ('GR-MARK-FILL', 7), ('GR-MARK-LEGEND', 7)):
        if layer not in doc.layers:
            doc.layers.add(layer, color=colour)
    mark = {p['panel_id']: p['mark'] for p in package['panels']}
    types = {t['mark']: t for t in package['stone_types']}
    colours = mark_colours(package)
    for lay in doc.layouts:
        if not lay.name.startswith(prefix):
            continue
        ids = [t for t in lay.query('TEXT[layer=="GR-PANEL-ID"]') if t.dxf.text in mark]
        if not ids:
            continue
        boxes = [_box(p.get_points('xy')) for p in lay.query('LWPOLYLINE[layer=="GR-JOINT"]')]
        fills: List[str] = []
        counts: Dict[str, int] = collections.Counter()
        for t in ids:
            m = mark[t.dxf.text]
            counts[m] += 1
            p, h = t.dxf.insert, t.dxf.height
            # black and a little larger than the id: the mark is what the fixer reads on the sheet
            lay.add_text(m, height=snap_text_height(h * 1.3), dxfattribs={'layer': 'GR-PANEL-MARK', 'color': 7,
                                                        'insert': (p.x, p.y - h * 1.9)})
            box = _outline_of((p.x, p.y), boxes)
            if box is None:
                continue
            x0, y0, x1, y1 = box
            fill = lay.add_hatch(color=colours[m], dxfattribs={'layer': 'GR-MARK-FILL'})
            fill.paths.add_polyline_path([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], is_closed=True)
            fills.append(fill.dxf.handle)
        if fills:  # fills first, so joint lines and text stay on top
            order = dict(lay.get_redraw_order())
            order.update({h: '1' for h in fills})
            lay.set_redraw_order(order)
        _legend(lay, sorted(counts), counts, types, colours)


def _legend(lay, marks: List[str], counts, types, colours) -> None:
    x, top, bottom = _legend_frame(lay)
    lay.add_text(LEGEND_TITLE, height=2.5, dxfattribs={'layer': 'GR-MARK-LEGEND', 'insert': (x, top)})
    per_column = max(1, int((top - bottom) // ROW) - 1)
    slots = 2 * per_column
    shown: List[Optional[str]] = list(marks)
    if len(marks) > slots:
        shown = marks[:slots - 1] + [None]
    for i, m in enumerate(shown):
        cx = x + COLUMN_GAP * (i // per_column)
        y = top - ROW * (1 + i % per_column)
        if m is None:
            lay.add_text(f'+{len(marks) - (slots - 1)} more marks: see the SN schedule', height=1.8,
                         dxfattribs={'layer': 'GR-MARK-LEGEND', 'insert': (cx, y)})
            continue
        t = types.get(m)
        size = f"{t['width_mm']:g} x {t['height_mm']:g}" if t else 'size RFI'
        _swatch(lay, cx, y - 0.3, colours.get(m, 7))
        lay.add_text(f'{m}  {size}  x{counts[m]}', height=1.8,
                     dxfattribs={'layer': 'GR-MARK-LEGEND', 'insert': (cx + 4.5, y)})
