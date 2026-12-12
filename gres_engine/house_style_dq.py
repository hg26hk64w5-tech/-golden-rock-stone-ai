"""DQ house style (drawing_styles/DQ.json): the sheet set and title strip of an approved
reference shop drawing, drawn by the engine from verified project data.

Sheets (A3, paper coordinates, double frame + bottom title strip measured from the reference DXF):
  HL-01 / HL-02  highlighted elevations: stone filled per material, legend with swatches,
                 view title under each elevation, levels; detail callouts are placed here
  PL-nn          PARTS LAYOUT per wall: every panel joint dimensioned (cm), overall dimensions,
                 stone marks, PART n + area in SQM
  NT-01          general notes (drafting, fixing principles, pre-installation, holds)
  DT / FX / CL / SN / RFI keep their content and get the same frame and strip.
Our rules stay on top of his layout: standard scales stated, STATUS / SCALE / DRAWN / CHECKED
in the strip's logo cell (his logo cell holds an image we do not have), nothing invented.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

STYLE_DIR = Path(__file__).with_name('drawing_styles')


def DQ_RULES() -> dict:
    """The drafting rules of this style (drafting_standards, styles.DQ: dimensions in cm)."""
    from drafting_standards import load
    return load(style='DQ')


@lru_cache(maxsize=4)
def load_style(name: str = 'DQ') -> dict:
    with open(STYLE_DIR / f'{name}.json', encoding='utf-8') as f:
        return json.load(f)


# ---------------------------------------------------------------- text helpers

def _styles(doc):
    if 'DQ-TB' not in doc.styles:
        doc.styles.new('DQ-TB', dxfattribs={'font': 'arialbi.ttf'})
    if 'DQ-CO' not in doc.styles:
        doc.styles.new('DQ-CO', dxfattribs={'font': 'arial.ttf'})


def _text(lay, s, p, h, layer='GR-TEXT', align=None, style='DQ-TB', rot=0):
    from ezdxf.enums import TextEntityAlignment
    t = lay.add_text(str(s), height=h, dxfattribs={'layer': layer, 'style': style, 'rotation': rot})
    if align is None:
        t.set_placement(p)
    else:
        t.set_placement(p, align={'MC': TextEntityAlignment.MIDDLE_CENTER, 'BC': TextEntityAlignment.BOTTOM_CENTER,
                                  'TC': TextEntityAlignment.TOP_CENTER}[align])
    return t


def _fits(s, h, width):
    return len(s) * h * 1.05 <= width


def _wrap(text, width, h):
    n = max(1, int(width / (h * 1.05)))
    lines, cur = [], ''
    for w in text.split(' '):
        nxt = (cur + ' ' + w).strip()
        if len(nxt) <= n:
            cur = nxt
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _fit_lines(text: str, width: float, heights, max_lines: int = 3) -> tuple:
    """Largest standard height at which the text fits, wrapping onto up to max_lines lines
    (wrap before shrinking, as on the reference title strip)."""
    text = ' '.join(str(text).split())
    for h in heights:
        lines = _wrap(text, width, h)
        if len(lines) <= max_lines and all(_fits(l, h, width) for l in lines):
            return h, lines
    h = heights[-1]
    n = max(1, int(width / (h * 1.05)))
    words, lines, cur = text.split(' '), [], ''
    for w in words:
        nxt = (cur + ' ' + w).strip()
        if len(nxt) <= n:
            cur = nxt
        else:
            if cur:
                lines.append(cur)
            cur = w[:n]
    if cur:
        lines.append(cur)
    if len(lines) > 3:
        lines = lines[:3]
        lines[-1] = lines[-1][:max(1, n - 3)] + '...'
    return h, lines


def _centered(lay, text_or_lines, cx, cy, width, heights, layer='GR-TEXT'):
    lines = text_or_lines if isinstance(text_or_lines, list) else None
    if lines is None:
        h, lines = _fit_lines(text_or_lines, width, heights)
    else:
        h = next((x for x in heights if all(_fits(l, x, width) for l in lines)), heights[-1])
        lines = [l if _fits(l, h, width) else l[:max(1, int(width / (h * 1.05)) - 3)] + '...' for l in lines]
    step = h * 1.6
    top = cy + step * (len(lines) - 1) / 2
    for i, l in enumerate(lines):
        _text(lay, l, (cx, top - i * step), h, layer, 'MC')


def _rect(lay, x0, y0, x1, y1, layer):
    lay.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={'layer': layer})


def _line(lay, a, b, layer):
    lay.add_line(a, b, dxfattribs={'layer': layer})


# ---------------------------------------------------------------- frame + title strip

def new_sheet(doc, name):
    lay = doc.layouts.new(name)
    lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0))
    return lay


def frame_and_strip(doc, lay, info: dict, title_lines: List[str], scale: str = 'AS SHOWN'):
    from drafting_standards import title_block_fields
    _styles(doc)
    st = load_style()
    S = st['strip']
    f = dict(title_block_fields(info, lay.name, ' / '.join(title_lines), scale))
    for fr in st['frames']:
        _rect(lay, *fr, 'GR-BORDER')
    y0, y1 = S['y0'], S['y1']
    x_left, x_right = st['frames'][1][0], st['frames'][1][2]
    _line(lay, (x_left, y1), (x_right, y1), 'GR-BORDER')
    C = S['cells']
    for key in ('company', 'project', 'client', 'title', 'sheet', 'rev'):
        _line(lay, (C[key][0], y0), (C[key][0], y1), 'GR-BORDER')
    _line(lay, (C['project'][0], S['label_line_y']), (x_right, S['label_line_y']), 'GR-BORDER')
    for yy in S['project_split']:
        _line(lay, (C['project'][0], yy), (C['project'][1], yy), 'GR-BORDER')
    for yy in S['number_split']:
        _line(lay, (C['sheet'][0], yy), (x_right, yy), 'GR-BORDER')
    L, lh, vh = S['labels'], S['label_h'], S['value_h']
    mid = lambda k: (C[k][0] + C[k][1]) / 2
    wid = lambda k: C[k][1] - C[k][0] - 3
    # logo cell: our safety fields (his cell holds a logo image)
    lx = C['logo'][0] + 2
    rows = ['STATUS: ' + f['STATUS'], 'SCALE: ' + f['SCALE'], 'DRAWN: ' + f['CREATED_BY'],
            'CHECKED: ' + f['CHECKED_BY'] + '   APPROVED: ' + f['APPROVED_BY'], 'TYPE: ' + f['DOCUMENT_TYPE']]
    yy = y1 - 3.5
    for r in rows:
        h, lines = _fit_lines(r, wid('logo'), (1.8,))
        for l in lines:
            if yy < y0 + 1:
                break
            _text(lay, l, (lx, yy), 1.8)
            yy -= 3.2
    # company
    owner = f['LEGAL_OWNER']
    det = info.get('owner_details') or []
    # largest height whose lines stay inside the cell: below its top edge, above the address lines
    floor = y0 + 1.5 + 2.9 * (min(len(det), 5) - 1) + S['company_detail_h'] + 1 if det else y0 + 1
    for ch in (S['company_h'], 5.0, 3.5, 2.5):
        h, lines = _fit_lines(owner, wid('company'), (ch,))
        span = h * 1.6 * (len(lines) - 1)
        top_mid = y1 - 3 - h + span / 2
        if top_mid + h / 2 <= y1 - 0.5 and top_mid - span - h / 2 >= floor:
            break
    _centered(lay, lines, mid('company'), y1 - 3 - h, wid('company'), (h,))
    yy = y0 + 1.5 + 2.9 * (min(len(det), 5) - 1)
    for d in det[:5]:
        _text(lay, d if _fits(d, 1.8, wid('company')) else d[:int(wid('company') / 1.89) - 3] + '...', (C['company'][0] + 2, yy), S['company_detail_h'], style='DQ-CO')
        yy -= 2.9
    # project / location
    _text(lay, L['project'], (C['project'][0] + 1.5, S['label_line_y'] + 1.4), lh)
    _centered(lay, f['PROJECT'], mid('project'), (S['project_split'][1] + S['label_line_y']) / 2, wid('project'), vh)
    _text(lay, L['location'], (C['project'][0] + 1.5, S['project_split'][0] + 1.6), lh)
    _centered(lay, f['LOCATION'], mid('project'), (y0 + S['project_split'][0]) / 2, wid('project'), vh)
    # client, sheet title
    _text(lay, L['client'], (C['client'][0] + 1.5, S['label_line_y'] + 1.4), lh)
    _centered(lay, f['CLIENT'], mid('client'), (y0 + S['label_line_y']) / 2, wid('client'), vh)
    _text(lay, L['title'], (C['title'][0] + 1.5, S['label_line_y'] + 1.4), lh)
    _centered(lay, list(title_lines), mid('title'), (y0 + S['label_line_y']) / 2, wid('title'), vh)
    # sheet no., rev., date, project no.
    _text(lay, L['sheet'], (C['sheet'][0] + 1.5, S['label_line_y'] + 1.4), lh)
    _centered(lay, f['SHEET'], mid('sheet'), (S['number_split'][1] + S['label_line_y']) / 2, wid('sheet'), vh)
    _text(lay, L['rev'], (C['rev'][0] + 1.5, S['label_line_y'] + 1.4), lh)
    _centered(lay, f['REVISION'], mid('rev'), (S['number_split'][1] + S['label_line_y']) / 2, wid('rev'), vh)
    _text(lay, L['date'], (C['sheet'][0] + 1.5, S['number_split'][0] + 1.4), lh)
    _centered(lay, f['DATE_OF_ISSUE'], mid('sheet'), (y0 + S['number_split'][0]) / 2, wid('sheet'), (2.5, 1.8))
    _text(lay, L['project_no'], (C['rev'][0] + 1.5, S['number_split'][0] + 1.4), lh)
    _centered(lay, f['PROJECT_NO'], mid('rev'), (y0 + S['number_split'][0]) / 2, wid('rev'), (2.5, 1.8))


# ---------------------------------------------------------------- highlighted elevations

def _poly_bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def _legend(lay, pkg, x, top):
    st = load_style()
    items = pkg.get('materials_legend') or []
    if not items:
        return x
    w = max(30, max(len(f"{m.get('code', '-')}  {m.get('description') or '-'}") for m in items[:4]) * 2.5 * 1.05 + 22)
    rh = 7
    rows = 1 + len(items[:4])
    _rect(lay, x, top - rh * rows, x + w, top, 'GR-VIEW')
    _centered(lay, 'LEGEND', x + w / 2, top - rh / 2, w - 4, (2.5,))
    for i, m in enumerate(items[:4], 1):
        y = top - rh * (i + 1)
        _line(lay, (x, y + rh), (x + w, y + rh), 'GR-VIEW')
        sw = [(x + 2, y + 1.5), (x + 16, y + 1.5), (x + 16, y + rh - 1.5), (x + 2, y + rh - 1.5)]
        h = lay.add_hatch(color=st['highlight_colors'][(i - 1) % len(st['highlight_colors'])], dxfattribs={'layer': 'GR-MATERIAL'})
        h.paths.add_polyline_path(sw, is_closed=True)
        _text(lay, f"{m.get('code', '-')}  {m.get('description') or '-'}", (x + 19, y + rh / 2 - 1.25), 2.5)
    return x + w


def hl_pairs(elevation_ids, names=None):
    """HL sheets: the style's A/B + D/C pairs when the project has the four facades, otherwise the
    walls / parts two per sheet in id order (each titled by its own id)."""
    st = load_style()
    ids = sorted(elevation_ids)
    if set(ids) == {'A', 'B', 'C', 'D'}:
        return [tuple(p) for p in st['elevation_pairs']]
    names = names or {}
    return [(f'HL-{i // 2 + 1:02d}', ids[i:i + 2], [names.get(e) or f'ELEVATION {e}' for e in ids[i:i + 2]]) for i in range(0, len(ids), 2)]


def highlighted_sheet(doc, pkg, name, elevations, titles, info):
    from drafting_standards import choose_scale, format_level, scale_label
    st = load_style()
    lay = new_sheet(doc, name)
    ax0, ay0, ax1, ay1 = st['drawing_area']
    models = {m['facade']['id']: m for m in pkg['facade_models']}
    legend_right = _legend(lay, pkg, ax0 + 4, ay1 - 2)
    codes = [m.get('code') for m in pkg.get('materials_legend') or []]
    slot_h = (ay1 - ay0) / 2
    for k, (elev, title) in enumerate(zip(elevations, titles)):
        model = models.get(elev)
        if model is None:
            continue
        f = model['facade']
        poly = f['outline']
        x0, y0, x1, y1 = _poly_bbox(poly)
        top = ay1 - k * slot_h
        bx0 = (legend_right + 8) if k == 0 else ax0 + 30
        box = (bx0 + 16, top - slot_h + 34, ax1 - 46, top - 22)  # room for callout rows round the view
        fit = min((box[2] - box[0]) / (x1 - x0), (box[3] - box[1]) / (y1 - y0))
        n = choose_scale(fit)
        sc = 1 / n
        ox = (box[0] + box[2]) / 2 - (x0 + x1) / 2 * sc
        oy = box[1] - y0 * sc
        P = lambda x, y: (ox + x * sc, oy + y * sc)
        outline = [P(*p) for p in poly]
        code = pkg.get('material', {}).get('name')
        color = st['highlight_colors'][codes.index(code) % len(st['highlight_colors'])] if code in codes else st['highlight_colors'][0]
        explicit = model['panelization'].get('explicit')
        if explicit:   # irregular part: the stone is exactly its verified panels (no rectangle outline)
            for p in model['panelization']['panels']:
                a = p['bbox_mm']
                pts = [P(*q) for q in p['poly_mm']] if p.get('poly_mm') else [P(a[0], a[1]), P(a[2], a[1]), P(a[2], a[3]), P(a[0], a[3])]
                h_ = lay.add_hatch(color=color, dxfattribs={'layer': 'GR-MATERIAL'})
                h_.paths.add_polyline_path(pts, is_closed=True)
                lay.add_lwpolyline(pts, close=True, dxfattribs={'layer': 'GR-STONE'})
        else:
            hatch = lay.add_hatch(color=color, dxfattribs={'layer': 'GR-MATERIAL'})
            hatch.paths.add_polyline_path(outline, is_closed=True)
        for o in f.get('openings', []):
            r = [P(o['x'], o['y']), P(o['x'] + o['width'], o['y']), P(o['x'] + o['width'], o['y'] + o['height']), P(o['x'], o['y'] + o['height'])]
            if not explicit:
                hatch.paths.add_polyline_path(r, is_closed=True)   # nested path = opening left white
            lay.add_lwpolyline(r, close=True, dxfattribs={'layer': 'GR-OPENING'})
        if not explicit:
            lay.add_lwpolyline(outline, close=True, dxfattribs={'layer': 'GR-STONE'})
        for lv in pkg.get('levels', []):
            yy = lv.get('y_mm')
            if yy is not None and y0 <= yy <= y1:
                py = oy + yy * sc
                _line(lay, (P(x0, 0)[0] - 14, py), (P(x1, 0)[0] + 14, py), 'GR-LEVEL')
                lv_txt = format_level(lv.get('value_m'))
                _text(lay, lv_txt, (P(x0, 0)[0] - 15 - len(lv_txt) * 1.9, py + 0.6), 1.8, 'GR-LEVEL')
                _text(lay, lv_txt, (P(x1, 0)[0] + 15, py + 0.6), 1.8, 'GR-LEVEL')
        face = sum((p['bbox_mm'][2] - p['bbox_mm'][0]) * (p['bbox_mm'][3] - p['bbox_mm'][1]) for p in model['panelization']['panels']) / 1e6
        cx = (P(x0, 0)[0] + P(x1, 0)[0]) / 2
        _text(lay, title, (cx, oy - 26), 3.5, 'GR-TITLE', 'BC')
        _text(lay, f'{scale_label(n)} - {code or "-"} - {face:.1f} SQM', (cx, oy - 28.5), 1.8, 'GR-TITLE', 'TC')
        fx0, fy0 = P(x0, y0)
        fx1, fy1 = P(x1, y1)
        pkg.setdefault('view_transforms', {})[elev] = dict(sheet=name, scale_n=n, sc=sc, ox=ox, oy=oy,
                                                           callouts='outside', bbox=(fx0, fy0, fx1, fy1))
    return lay


# ---------------------------------------------------------------- parts layout

def _merge_small(datums: List[float], min_seg: float = 100.0) -> List[float]:
    """Join segments shorter than min_seg (joint slivers, a strip drawn as several pieces) to their
    smaller neighbour by dropping the datum between them, as the reference dimensions a 35 cm
    column once instead of 5 + 25 + 5. Every remaining datum is still a real edge (exact values)."""
    d = sorted(datums)
    while len(d) > 2:
        segs = [(d[i + 1] - d[i], i) for i in range(len(d) - 1)]
        length, i = min(segs)
        if length >= min_seg:
            break
        if i == 0:
            d.pop(1)
        elif i == len(d) - 2:
            d.pop(i)
        else:
            left, right = d[i] - d[i - 1], d[i + 2] - d[i + 1]
            d.pop(i if left <= right else i + 1)
    return d


def _explicit_rows(lay, rows, sc, ox, oy, bbox):
    """The engineer's own dimension rows (explicit values), in his order round the part: rows
    outside the part are stacked 5 mm apart from the nearest edge; rows inside (e.g. an opening
    width) stay where he put them. Datums are taken to the millimetre, as his dimensions read."""
    from architectural_massing_v290 import _chain
    x0, y0, x1, y1 = bbox
    groups = {'above': [], 'below': [], 'left': [], 'right': [], 'inside': []}
    for r in rows:
        if len(r['datums_mm']) < 2:
            continue
        L = r['line_mm']
        if r['axis'] == 'x':
            groups['above' if L > y1 else 'below' if L < y0 else 'inside'].append(r)
        else:
            groups['right' if L > x1 else 'left' if L < x0 else 'inside'].append(r)
    for side, rs in groups.items():
        rs.sort(key=lambda r: abs(r['line_mm'] - {'above': y1, 'below': y0, 'left': x0, 'right': x1}.get(side, 0)))
        for k, r in enumerate(rs):
            off = 7 + 5 * k
            spans = r.get('spans_mm') or list(zip(r['datums_mm'], r['datums_mm'][1:]))
            values = r.get('values_cm') or [None] * len(spans)
            for (a, b), v in zip(spans, values):   # each of his dimensions with his own value
                d, t = [a, b], [f'{round(v, 1):g}' if v is not None else None]   # to the mm, as his DIMDEC 1
                t = t if v is not None else None
                if side == 'above':
                    _chain(lay, d, sc, ox, oy + y1 * sc, off, texts=t)
                elif side == 'below':
                    _chain(lay, d, sc, ox, oy + y0 * sc, -off, texts=t)
                elif side == 'left':
                    _chain(lay, d, sc, oy, ox + x0 * sc, -off, vertical=True, texts=t)
                elif side == 'right':
                    _chain(lay, d, sc, oy, ox + x1 * sc, off, vertical=True, texts=t)
                elif r['axis'] == 'x':
                    _chain(lay, d, sc, ox, oy + r['line_mm'] * sc, 0.001, texts=t)
                else:
                    _chain(lay, d, sc, oy, ox + r['line_mm'] * sc, 0.001, vertical=True, texts=t)


def _declutter(lay, geometry_box, layer='GR-DIMS', tries=4):
    """Dimension values that would print on top of each other move one text row further from the
    drawing (horizontal values up / down, vertical values left / right), as drafters stagger them."""
    from drafting_standards import _text_box
    (gx0, gy0), (gx1, gy1) = geometry_box
    cx, cy = (gx0 + gx1) / 2, (gy0 + gy1) / 2
    placed = []
    clash = lambda b: any(b[0] < q[2] and q[0] < b[2] and b[1] < q[3] and q[1] < b[3] for q in placed)
    for t in sorted(lay.query(f'TEXT[layer=="{layer}"]'), key=lambda t: (t.dxf.rotation, t.dxf.align_point.x, t.dxf.align_point.y)):
        box = _text_box(t)
        k = 0
        while clash(box) and k < tries:
            vertical = round(t.dxf.rotation) % 360 == 90
            step = t.dxf.height + 1.0
            p = t.dxf.align_point
            if vertical:
                d = -step if p.x < cx else step
                t.dxf.align_point = (p.x + d, p.y)
                t.dxf.insert = (t.dxf.insert.x + d, t.dxf.insert.y)
            else:
                d = step if p.y > cy else -step
                t.dxf.align_point = (p.x, p.y + d)
                t.dxf.insert = (t.dxf.insert.x, t.dxf.insert.y + d)
            box = _text_box(t)
            k += 1
        placed.append(box)


def parts_sheet(doc, pkg, model, part_no, marks: Dict[str, str], part_name: str = None):
    from architectural_massing_v290 import _chain, _datums
    from drafting_standards import choose_scale, fmt_length, scale_label
    st = load_style()
    P_ = st['parts']
    lay = new_sheet(doc, f'PL-{part_no:02d}')
    ax0, ay0, ax1, ay1 = st['drawing_area']
    f = model['facade']
    poly = f['outline']
    x0, y0, x1, y1 = _poly_bbox(poly)
    rows = model.get('dim_rows') or []
    above = sum(1 for r in rows if r['axis'] == 'x' and r['line_mm'] > y1 - y0 + 1)
    below = sum(1 for r in rows if r['axis'] == 'x' and r['line_mm'] < 0)
    left = sum(1 for r in rows if r['axis'] == 'y' and r['line_mm'] < 0)
    right = sum(1 for r in rows if r['axis'] == 'y' and r['line_mm'] > x1 - x0 + 1)
    band = lambda n, default: (7 + 5 * n + 2) if n else default   # room for the dimension rows on each side
    box = (ax0 + band(left, 34), ay0 + band(below, 16), ax1 - band(right, 12), ay1 - 14 - band(above, 16))
    fit = min((box[2] - box[0]) / (x1 - x0), (box[3] - box[1]) / (y1 - y0))
    n = choose_scale(fit)
    sc = 1 / n
    ox = (box[0] + box[2]) / 2 - (x0 + x1) / 2 * sc
    oy = (box[1] + box[3]) / 2 - (y0 + y1) / 2 * sc
    P = lambda x, y: (ox + x * sc, oy + y * sc)
    if f.get('draw_outline', True):
        lay.add_lwpolyline([P(*p) for p in poly], close=True, dxfattribs={'layer': 'GR-STONE'})
    panels = model['panelization']['panels']
    for p in panels:
        a = p['bbox_mm']
        pts = [P(*q) for q in p['poly_mm']] if p.get('poly_mm') else [P(a[0], a[1]), P(a[2], a[1]), P(a[2], a[3]), P(a[0], a[3])]
        lay.add_lwpolyline(pts, close=True, dxfattribs={'layer': 'GR-JOINT'})
        mk = marks.get(p['id'])
        if mk and _fits(mk, 1.8, (a[2] - a[0]) * sc * .9) and (a[3] - a[1]) * sc >= 4:
            _text(lay, mk, P((a[0] + a[2]) / 2, (a[1] + a[3]) / 2), 1.8, 'GR-PANEL-MARK', 'MC')
    seen_bands = set()   # 'TOP' once per TOP strip (its widest cell), as on the reference
    for p in sorted((p for p in panels if p.get('top_strip')), key=lambda p: -(p['bbox_mm'][2] - p['bbox_mm'][0])):
        a = p['bbox_mm']
        band_key = (round(a[1] / 50), round(a[3] / 50), round(a[0] / 2000))
        if band_key in seen_bands or not _fits('TOP', 1.8, (a[2] - a[0]) * sc):
            continue
        seen_bands.add(band_key)
        if marks.get(p['id']):   # the cell carries its stone mark: name the strip just outside it
            cx, cy = P((a[0] + a[2]) / 2, a[3])
            _text(lay, 'TOP', (cx, cy + 0.6), 1.8, 'GR-TEXT', 'BC')
        else:
            _text(lay, 'TOP', P((a[0] + a[2]) / 2, (a[1] + a[3]) / 2), 1.8, 'GR-TEXT', 'MC')
    for o in f.get('openings', []):
        lay.add_lwpolyline([P(o['x'], o['y']), P(o['x'] + o['width'], o['y']), P(o['x'] + o['width'], o['y'] + o['height']), P(o['x'], o['y'] + o['height'])],
                           close=True, dxfattribs={'layer': 'GR-OPENING'})
    pp = [p['bbox_mm'] for p in panels]
    # the chains dimension the panel module: narrow return strips / joint slivers and the TOP strip are left out
    main = [p['bbox_mm'] for p in panels if not p.get('top_strip') and not p.get('strip')] or pp
    mx0, my0 = min(a[0] for a in main), min(a[1] for a in main)
    mx1, my1 = max(a[2] for a in main), max(a[3] for a in main)
    top_y = max(y1, max(a[3] for a in pp))
    if model.get('dim_rows'):
        _explicit_rows(lay, model['dim_rows'], sc, ox, oy, (x0, y0, x1, top_y))
    else:
        xs = [e for a in main if a[2] - a[0] >= 100 for e in (a[0], a[2])]
        ys = [e for a in main if a[3] - a[1] >= 100 for e in (a[1], a[3])]
        _chain(lay, _merge_small(_datums(xs, mx0, mx1)), sc, ox, P(0, top_y)[1], P_['chain_offset'])
        _chain(lay, [mx0, mx1], sc, ox, P(0, top_y)[1], P_['overall_offset'] + 4)
        _chain(lay, _merge_small(_datums(ys, my0, my1)), sc, oy, P(x0, 0)[0], -P_['chain_offset'], vertical=True)
        _chain(lay, [my0, my1], sc, oy, P(x0, 0)[0], -(P_['overall_offset'] + 4), vertical=True)
    def _area(p):
        if p.get('poly_mm'):
            q = p['poly_mm']
            return abs(sum(q[i][0] * q[i - 1][1] - q[i - 1][0] * q[i][1] for i in range(len(q)))) / 2
        a = p['bbox_mm']
        return (a[2] - a[0]) * (a[3] - a[1])
    area = sum(_area(p) for p in panels) / 1e6
    _declutter(lay, (P(x0, y0), P(x1, y1)))
    label = [part_name or P_['label'].format(n=part_no), P_['area'].format(area=area)]
    big = max(f.get('openings', []), key=lambda o: o['width'] * o['height'], default=None)
    if big and big['width'] * sc >= 40 and big['height'] * sc >= 16:
        cx, cy = P(big['x'] + big['width'] / 2, big['y'] + big['height'] / 2)
        _centered(lay, label, cx, cy, big['width'] * sc - 4, (P_['label_h'],), 'GR-TITLE')
    else:
        _centered(lay, label, (box[0] + box[2]) / 2, ay0 + 6, 120, (P_['label_h'],), 'GR-TITLE')
    _text(lay, f"{part_name or f.get('name') or f['id']} - ELEVATION {f['id']} - {scale_label(n)} - DIMENSIONS IN CM", (ax0 + 4, ay1 - 6), 2.5, 'GR-TITLE')
    return lay


# ---------------------------------------------------------------- fixing layout

def fixing_sheet(doc, model, part_no, name=None, compare_with=None, part_name=None):
    """FIXING LAYOUT of one part (like reference sheets 1-12..1-15): panels, U-channels 40 mm wide,
    one clip at every horizontal joint on each channel (mirrored symbols = orientation), channel positions dimensioned (cm),
    channel length and clip count. compare_with: the reference channel centres for this part."""
    from architectural_massing_v290 import _chain
    from drafting_standards import choose_scale, scale_label
    from fixing_layout import compare, layout, load_rules
    st = load_style()
    r = load_rules()
    lay = new_sheet(doc, name or f'FL-{part_no:02d}')
    ax0, ay0, ax1, ay1 = st['drawing_area']
    panels = model['panelization']['panels']
    fl = layout(panels, r)
    x0 = min(p['bbox_mm'][0] for p in panels)
    y0 = min(min(p['bbox_mm'][1] for p in panels), min((c['y0'] for c in fl['channels']), default=0))
    x1 = max(p['bbox_mm'][2] for p in panels)
    y1 = max(max(p['bbox_mm'][3] for p in panels), max((c['y1'] for c in fl['channels']), default=0))
    box = (ax0 + 30, ay0 + 26, ax1 - 14, ay1 - 30)
    n = choose_scale(min((box[2] - box[0]) / (x1 - x0), (box[3] - box[1]) / (y1 - y0)))
    sc = 1 / n
    ox = (box[0] + box[2]) / 2 - (x0 + x1) / 2 * sc
    oy = (box[1] + box[3]) / 2 - (y0 + y1) / 2 * sc
    P = lambda x, y: (ox + x * sc, oy + y * sc)
    for p in panels:
        a = p['bbox_mm']
        pts = [P(*q) for q in p['poly_mm']] if p.get('poly_mm') else [P(a[0], a[1]), P(a[2], a[1]), P(a[2], a[3]), P(a[0], a[3])]
        lay.add_lwpolyline(pts, close=True, dxfattribs={'layer': 'GR-JOINT'})
    hw = r['channel_width_mm'] / 2
    for c in fl['channels']:
        lay.add_lwpolyline([P(c['x'] - hw, c['y0']), P(c['x'] + hw, c['y0']), P(c['x'] + hw, c['y1']), P(c['x'] - hw, c['y1'])],
                           close=True, dxfattribs={'layer': 'GR-FIXING'})
    s_ = max(0.6, 40 * sc)
    for f in fl['fixings']:
        cx, cy = P(f['x'], f['y'])
        lay.add_lwpolyline([(cx - s_, cy - s_ / 2), (cx + s_, cy - s_ / 2), (cx + s_, cy + s_ / 2), (cx - s_, cy + s_ / 2)],
                           close=True, dxfattribs={'layer': 'GR-FIXING'})
    # dimension row as on the reference: outer edges, every channel, and the edges of single-channel
    # columns (a strip); the joint between two 2-channel panels is not dimensioned (20 + 20 = 40)
    per_col = {}
    for c in fl['channels']:
        per_col.setdefault(tuple(c['column']), []).append(c['x'])
    edges = {x0, x1} | {c['x'] for c in fl['channels']} | {e for col, xs in per_col.items() if len(xs) == 1 for e in col}
    edges = sorted(edges)
    if len(edges) > 1:
        _chain(lay, edges, sc, ox, P(0, y1)[1], 7)
    _chain(lay, [x0, x1], sc, ox, P(0, y1)[1], 13)
    _declutter(lay, (P(x0, y0), P(x1, y1)))
    lines = [f'{part_name or f"PART {part_no}"} - FIXING LAYOUT', f'U-CHANNEL {fl["channel_length_m"]:.2f} M  -  {fl["clips"]} CLIPS ({r["fixings_per_point"]} PER POINT)']
    if compare_with is not None:
        cmp = compare([c['x'] for c in fl['channels']], compare_with)
        lines.append(f'REFERENCE CHANNELS REPRODUCED: {cmp["matched"]}/{cmp["reference"]} ({cmp["recall_pct"]} %) - DIFFERENCES FOR ENGINEER REVIEW')
    _centered(lay, lines, (box[0] + box[2]) / 2, ay0 + 10, 300, (2.5,), 'GR-TITLE')
    _text(lay, f'{part_name or model["facade"].get("name") or part_no} - {scale_label(n)} - CHANNEL POSITIONS IN CM - RULE: drawing_styles/DQ_fixing.json',
          (ax0 + 4, ay1 - 6), 2.5, 'GR-TITLE')
    return lay, fl


# ---------------------------------------------------------------- schedules

def _table(lay, cols, rows, x0, y_top, row_h=7.0, h=2.5, layer='GR-TEXT'):
    """Columns [(title, x offset, width)]; text cut to its column so nothing overlaps."""
    total = cols[-1][1] + cols[-1][2]
    _line(lay, (x0, y_top + 2), (x0 + total, y_top + 2), 'GR-BORDER')
    for title, off, w in cols:
        _text(lay, title, (x0 + off + 1, y_top - 3), h, 'GR-TITLE')
    y = y_top - 5
    _line(lay, (x0, y), (x0 + total, y), 'GR-BORDER')
    for r in rows:
        y -= row_h
        for (title, off, w), v in zip(cols, r):
            v = str(v)
            n = int((w - 2) / (h * 1.05))
            _text(lay, v if len(v) <= n else v[:max(1, n - 3)] + '...', (x0 + off + 1, y + 2), h, layer)
        _line(lay, (x0, y), (x0 + total, y), 'GR-NOTE')
    return y


def schedule_sheets(doc, sched, per_page=26):
    """Stone schedule (SN): one mark per identical stone - kind, size (cm), returns, qty, area, parts."""
    from drafting_standards import fmt_length
    st = load_style()
    ax0, ay0, ax1, ay1 = st['drawing_area']
    cols = [('MARK', 0, 22), ('KIND', 22, 22), ('W x H CM', 44, 40), ('RETURNS', 84, 22), ('QTY', 106, 16),
            ('AREA M2', 122, 24), ('PARTS', 146, 120), ('CHECK', 266, 128)]
    rows = sched['rows']
    names = []
    for page, start in enumerate(range(0, max(len(rows), 1), per_page), 1):
        lay = new_sheet(doc, f'SN-{page:02d}')
        _text(lay, 'STONE SCHEDULE - DRAFT FROM REFERENCE - NOT FOR ORDERING', (ax0 + 4, ay1 - 8), 5.0, 'GR-TITLE')
        body = [[r['mark'], r['kind'], f"{fmt_length(r['w_mm'], DQ_RULES())} x {fmt_length(r['h_mm'], DQ_RULES())}", r['returns'], r['qty'], f"{r['area_m2']:.2f}",
                 ', '.join(f'{k.replace("PART ", "P")}:{n}' for k, n in r['parts'].items()), r['check'] or '-'] for r in rows[start:start + per_page]]
        y = _table(lay, cols, body, ax0 + 4, ay1 - 16)
        if start + per_page >= len(rows):
            _text(lay, f"TOTAL {sched['stones']} STONES, {sched['scheduled_area_m2']:.2f} M2 SCHEDULED OF {sched['drawn_area_m2']:.2f} M2 DRAWN "
                       f"({sched['sliver_area_m2']:.2f} M2 THIN PIECES NOT ASSIGNED TO A STONE)", (ax0 + 4, y - 8), 2.5, 'GR-TITLE')
            _text(lay, 'ONE MARK PER IDENTICAL STONE: SIZE, KIND (FACE / TOP / RETURN STRIP), SHAPE AND RETURN EDGES. THICKNESS PER PROJECT.', (ax0 + 4, y - 13), 1.8, 'GR-NOTE')
        names.append(lay.name)
    return names


def quantities_sheet(doc, qty_rows, name='QT-01', coping_rows=None):
    st = load_style()
    ax0, ay0, ax1, ay1 = st['drawing_area']
    lay = new_sheet(doc, name)
    _text(lay, 'QUANTITIES PER PART - DRAFT', (ax0 + 4, ay1 - 8), 5.0, 'GR-TITLE')
    cols = [('PART', 0, 26), ('SHEET', 26, 22), ('STATED M2', 48, 30), ('DRAWN M2', 78, 30), ('DIFF %', 108, 22),
            ('STONES', 130, 22), ('U-CHANNEL M', 152, 32), ('CLIPS', 184, 22), ('STATUS', 206, 70)]
    body = [[r['part'], r['sheet'] or '', r['stated_m2'] if r['stated_m2'] is not None else '-', f"{r['drawn_m2']:.2f}",
             '-' if r['difference_pct'] is None else f"{r['difference_pct']:+.2f}", r['stones'],
             '-' if r['channel_m'] is None else f"{r['channel_m']:.2f}", r['clips'] if r['clips'] is not None else '-', r['status']] for r in qty_rows]
    y = _table(lay, cols, body, ax0 + 4, ay1 - 16, row_h=8)
    notes = ['CHANNEL METRES AND CLIPS BY THE LEARNED FIXING RULE (drawing_styles/DQ_fixing.json); BRACKETS / ANCHORS TO THE WALL: DESIGN PENDING.',
             'DRAWN AREA FROM THE REFERENCE PANELS; A PART OUTSIDE 1 % OF ITS STATED AREA IS AN RFI.',
             'ORDER NOTHING BEFORE THE SITE SURVEY AND APPROVAL.']
    for i, n in enumerate(notes):
        _text(lay, n, (ax0 + 4, y - 8 - 5 * i), 1.8, 'GR-NOTE')
    if coping_rows and len(coping_rows) > 1:   # coping sets (coping_runs): running metres per set
        _coping_quantities(lay, coping_rows, y - 8 - 5 * len(notes) - 6, ax0, ay0)
    return lay


def _coping_quantities(lay, rows, y, ax0, ay0):
    from drafting_standards import fmt_length
    _text(lay, 'COPING - RUNNING METRES (RM) PER SET - DRAFT', (ax0 + 4, y - 4), 2.5, 'GR-TITLE')
    cols = [('SET', 0, 22), ('KIND', 22, 24), ('MATERIAL', 46, 30), ('W CM', 76, 18), ('THK MM', 94, 20), ('RUNS', 114, 16),
            ('PIECES', 130, 20), ('RUN RM', 150, 24), ('STATUS', 174, 50)]
    dash = lambda v, f=str: '-' if v is None else f(v)
    body = [[r['set'], dash(r['kind']), dash(r['material_code']), dash(r['width_mm'], lambda v: fmt_length(v, DQ_RULES())),
             dash(r['thickness_mm'], lambda v: f'{v:g}'), dash(r['runs']), dash(r['pieces']), dash(r['rm'], lambda v: f'{v:.2f}'),
             r['status']] for r in rows]
    room = max(1, int((y - 14 - (ay0 + 10)) / 7))
    if len(body) > room:   # never runs off the sheet: the rest is on the CP sheets
        body = body[:room - 1] + [body[-1]]
    end = _table(lay, cols, body, ax0 + 4, y - 12)
    _text(lay, 'RUN RM = VERIFIED RUN LENGTHS (STONE + JOINTS). PIECES AND MARKS PER SET ON THE CP SHEETS. A SET WITH MISSING DATA IS WITHHELD (RFI).',
          (ax0 + 4, end - 5), 1.8, 'GR-NOTE')


# ---------------------------------------------------------------- coping runs (CP)

CP_TOP_GAP = 12.0       # header line above the first run
CP_STRIP_DROP = 21.0    # block top -> strip top (run label, overall and piece dimension rows)
CP_BELOW = 10.0         # strip bottom -> next block (marks below a thin strip, gap)


def _cp_area():
    ax0, ay0, ax1, ay1 = load_style()['drawing_area']
    return ax0 + 6, ay0 + 4, ax1 - 6, ay1 - CP_TOP_GAP


def _cp_text_w(p):
    from drafting_standards import fmt_length
    return max(len(fmt_length(p['length_mm'], DQ_RULES())), len(p['mark'])) * 1.8 * 1.05 + 1.5


def _coping_scale(s, width):
    """One standard scale per set: the whole longest run on one row if the longest pieces can then
    hold their dimension (cm) and mark; otherwise the largest scale where they fit, runs wrapped.
    A shorter cut piece never sets the scale: its value / mark move off the piece instead."""
    from drafting_standards import choose_scale
    rules = DQ_RULES()
    n0 = choose_scale(width / max(r['length_mm'] for r in s['runs']))
    longest = max((p for r in s['runs'] for p in r['pieces']), key=lambda p: p['length_mm'])
    need = _cp_text_w(longest) / longest['length_mm']
    fits = [v for v in rules['scales']['series'] if 1 / v >= need]
    n_text = max(fits) if fits else rules['scales']['series'][0]
    return min(n0, n_text)


def _coping_rows(s, n, width):
    rows = []
    for r in s['runs']:
        parts, cur = [], []
        for p in r['pieces']:
            if cur and (p['end_mm'] - cur[0]['start_mm']) / n > width:
                parts.append(cur)
                cur = []
            cur.append(p)
        parts.append(cur)
        for k, ps in enumerate(parts, 1):
            rows.append(dict(run=r, pieces=ps, part=k, parts=len(parts)))
    return rows


def coping_pages(copings: dict) -> List[dict]:
    """The CP sheet plan (names, titles, what goes where), computed before drawing so the sheets
    are numbered in the group. Each ready set starts a sheet; withheld sets are listed last."""
    from coping_runs import set_schedule
    if not copings or not copings.get('sets'):
        return []
    x0, bottom, x1, top = _cp_area()
    pages = []

    def new(title, set_id=None, n=None):
        pages.append(dict(name=f'CP-{len(pages) + 1:02d}', title=title, set_id=set_id, scale_n=n, items=[]))
        return top

    for s in (s for s in copings['sets'] if s['status'] == 'READY'):
        n = _coping_scale(s, x1 - x0)
        strip = s['coping_width_mm'] / n
        y = new(s['name'], s['id'], n)
        for row in _coping_rows(s, n, x1 - x0):
            h = CP_STRIP_DROP + strip + CP_BELOW
            if y - h < bottom and pages[-1]['items']:
                y = new(s['name'], s['id'], n)
            pages[-1]['items'].append(dict(kind='row', y=y, row=row))
            y -= h
        rows = set_schedule(copings, s['id'])
        i = 0
        while i < len(rows):
            room = int((y - bottom - 17 - 18) / 7)
            if room < 1:
                y = new(s['name'], s['id'], n)
                continue
            chunk = rows[i:i + room]
            i += len(chunk)
            pages[-1]['items'].append(dict(kind='schedule', y=y, rows=chunk, last=i >= len(rows)))
            y -= 17 + 7 * len(chunk) + (18 if i >= len(rows) else 4)
    if copings['withheld']:
        lines = [(3.5, 'GR-TITLE', 'COPING SETS WITHHELD - RFI (NOTHING DRAWN FOR THESE SETS)')]
        for w in copings['withheld']:
            lines.append((2.5, 'GR-RFI', f"{w['id']}{(' ' + w['name']) if w.get('name') else ''} - RFI - WITHHELD"))
            for q in w['questions']:
                h, parts = _fit_lines(q, x1 - x0 - 6, (1.8,))
                lines += [(h, 'GR-NOTE', p) for p in parts]
        y = new('RFI - WITHHELD')
        for h, layer, t in lines:
            if y - h * 2 < bottom:
                y = new('RFI - WITHHELD')
            pages[-1]['items'].append(dict(kind='text', y=y - h, h=h, layer=layer, text=t))
            y -= h * 2
    return pages


def _coping_row(lay, s, row, y, n, x0):
    from architectural_massing_v290 import _chain
    from drafting_standards import fmt_length
    rules = DQ_RULES()
    sc = 1 / n
    r, ps = row['run'], row['pieces']
    origin = x0 - ps[0]['start_mm'] * sc
    P = lambda v: origin + v * sc
    top = y - CP_STRIP_DROP
    bot = top - s['coping_width_mm'] * sc
    label = f"RUN {r['id']} - {fmt_length(r['length_mm'], rules)} CM - {len(r['pieces'])} PIECES"
    if row['parts'] > 1:
        label += f" - ROW {row['part']} OF {row['parts']}"
    _text(lay, label, (x0, y - 2.5), 2.5, 'GR-TITLE')
    _rect(lay, P(ps[0]['start_mm']), bot, P(ps[-1]['end_mm']), top, 'GR-STONE')
    inside = top - bot >= 4
    for p in ps:
        a, b = P(p['start_mm']), P(p['end_mm'])
        _rect(lay, a, bot, b, top, 'GR-JOINT')
        _chain(lay, [p['start_mm'], p['end_mm']], sc, origin, top, 7)
        narrow = _cp_text_w(p) > b - a   # a short cut piece: its mark on a second row under the strip
        if inside and not narrow:
            _text(lay, p['mark'], ((a + b) / 2, (top + bot) / 2), 1.8, 'GR-PANEL-MARK', 'MC')
        else:
            _text(lay, p['mark'], ((a + b) / 2, bot - 1.2 - (3.0 if narrow else 0)), 1.8, 'GR-PANEL-MARK', 'TC')
    if row['parts'] == 1:   # the run overall (a wrapped run states it in its label)
        _chain(lay, [0, r['length_mm']], sc, origin, top, 13)


def _coping_schedule(lay, s, item, x0):
    from drafting_standards import fmt_length
    rules = DQ_RULES()
    y = item['y']
    _text(lay, f"COPING SCHEDULE - {s['name']}", (x0, y - 4), 2.5, 'GR-TITLE')
    cols = [('MARK', 0, 22), ('KIND', 22, 24), ('MATERIAL', 46, 30), ('W x L CM', 76, 40), ('THK MM', 116, 20),
            ('QTY', 136, 16), ('STONE M', 152, 24)]
    body = [[r['mark'], r['kind'], r['material_code'], f"{fmt_length(r['width_mm'], rules)} x {fmt_length(r['length_mm'], rules)}",
             f"{r['thickness_mm']:g}", r['qty'], f"{r['rm']:.2f}"] for r in item['rows']]
    end = _table(lay, cols, body, x0, y - 12)
    if item['last']:
        _text(lay, f"{s['name']}: RUN LENGTH {s['run_rm']:.2f} RM ({len(s['runs'])} RUNS) = STONE {s['stone_m']:.2f} M "
                   f"({s['pieces']} PIECES) + {s['joints']} JOINTS x {s['joint_mm']:g} MM ({s['joints_m']:.2f} M)", (x0, end - 6), 2.5, 'GR-TITLE')
        _text(lay, f"PIECES: {s['piece_layout'].replace('_', ' ')} UP TO {fmt_length(s['max_piece_length_mm'], rules)} CM, "
                   f"SHORTEST {fmt_length(s['shortest_piece_mm'], rules)} CM. JOINTS ONLY BETWEEN PIECES; "
                   'RUN ENDS (ABUTMENT, CORNER, MITRE) NOT MODELLED - CONFIRM ON SITE. ONE MARK PER IDENTICAL PIECE.', (x0, end - 11), 1.8, 'GR-NOTE')
        _text(lay, 'SECTION OF THE COPING: SEE THE COPING DETAIL. DRAFT - ORDER NOTHING BEFORE THE SITE SURVEY AND APPROVAL.', (x0, end - 15), 1.8, 'GR-NOTE')


def coping_sheets(doc, package):
    """CP-nn: every run of a ready coping set as a strip of its pieces at one standard scale, each
    piece dimensioned (cm) and marked, the run overall, the set's schedule and RM total."""
    from drafting_standards import scale_label
    pages = package.get('coping_pages') or []
    sets = {s['id']: s for s in (package.get('copings') or {}).get('sets', [])}
    x0, _, _, _ = _cp_area()
    ax0, _, _, ay1 = load_style()['drawing_area']
    for page in pages:
        lay = new_sheet(doc, page['name'])
        package.setdefault('part_titles', {})[page['name']] = page['title']
        s = sets.get(page['set_id'])
        if s is not None:
            _text(lay, f"{s['name']} - {s['kind']} COPING - {s['material_code']} - WIDTH {_cm(s['coping_width_mm'])} CM, "
                       f"{s['thickness_mm']:g} MM THICK - {scale_label(page['scale_n'])} - DIMENSIONS IN CM", (ax0 + 4, ay1 - 6), 2.5, 'GR-TITLE')
        for it in page['items']:
            if it['kind'] == 'row':
                _coping_row(lay, s, it['row'], it['y'], page['scale_n'], x0)
            elif it['kind'] == 'schedule':
                _coping_schedule(lay, s, it, x0)
            else:
                _text(lay, it['text'], (x0, it['y']), it['h'], it['layer'])
    return [p['name'] for p in pages]


def _cm(mm):
    from drafting_standards import fmt_length
    return fmt_length(mm, DQ_RULES())


# ---------------------------------------------------------------- notes

def notes_sheet(doc, package):
    from drafting_standards import general_notes
    from drawing_methods import general_notes as method_notes
    st = load_style()
    lay = new_sheet(doc, 'NT-01')
    ax0, ay0, ax1, ay1 = st['drawing_area']
    _text(lay, 'GENERAL NOTES', (ax0 + 4, ay1 - 8), 5.0, 'GR-TITLE')
    holds = sorted({h for d in package['details'] for h in d.get('holds', [])})
    subs = sorted({w.get('substrate') for w in package.get('walls_raw', []) if w.get('substrate')})
    site = ([f'SUBSTRATE: {" / ".join(subs)}.'] if subs else []) + ([package['anchor_rule']] if package.get('anchor_rule') else [])
    lines = general_notes(DQ_RULES()) + method_notes() + site + ([f'HOLD: {h.replace("_", " ")}' for h in holds])
    y = ay1 - 18
    for i, l in enumerate(lines, 1):
        h, parts = _fit_lines(f'{i:02d}. {l}', ax1 - ax0 - 10, (2.5, 1.8))
        for p in parts:
            if y < ay0 + 4:
                return lay
            _text(lay, p, (ax0 + 4, y), h, 'GR-NOTE')
            y -= h * 1.9
    return lay


# ---------------------------------------------------------------- orchestration

def build_sheets(doc, pkg, package):
    """Before the details are annotated: HL elevations (where callouts go), PL parts, NT notes."""
    names = {w.get('elevation'): w.get('name') for w in package.get('walls_raw', [])}
    ids = [m['facade']['id'] for m in pkg['facade_models']]
    package['hl_generic'] = set(ids) != {'A', 'B', 'C', 'D'}
    for name, elevs, titles in hl_pairs(ids, names):
        highlighted_sheet(doc, pkg, name, elevs, titles, package['sheet_info'])
    sched = package.get('parts_schedule')
    marks = dict(sched['marks']) if sched else {r['panel_id']: r.get('mark') for r in package['panels']}
    walls = {w.get('elevation'): w for w in package.get('walls_raw', [])}
    for i, model in enumerate(sorted(pkg['facade_models'], key=lambda m: m['facade']['id']), 1):
        parts_sheet(doc, pkg, model, i, marks, names.get(model['facade']['id']))
        if names.get(model['facade']['id']):   # the part's own name on PL / FL title strips (PART 5 stays PART 5)
            package.setdefault('part_titles', {}).update({f'PL-{i:02d}': names[model['facade']['id']], f'FL-{i:02d}': names[model['facade']['id']]})
    for i, model in enumerate(sorted(pkg['facade_models'], key=lambda m: m['facade']['id']), 1):
        if (walls.get(model['facade']['id']) or {}).get('fixing_system', 'U_CHANNEL') == 'U_CHANNEL':
            fixing_sheet(doc, model, i, part_name=names.get(model['facade']['id']))       # learned U-channel rule (drawing_styles/DQ_fixing.json)
    notes_sheet(doc, package)
    if sched:   # stone schedule (stone = face + its returns) and quantities per wall / part
        schedule_sheets(doc, sched)
        quantities_sheet(doc, package.get('quantities') or [], coping_rows=package.get('coping_quantities'))
    coping_sheets(doc, package)   # horizontal coping runs (coping_runs), when the project gives any
    package['view_transforms'] = pkg.get('view_transforms', {})


def finish_sheets(doc, package):
    """After all sheets exist: drop the A1 SD sheets, move the A3 sheets drawn on a 10 mm margin
    origin to paper coordinates, and give every sheet the DQ frame and title strip."""
    st = load_style()
    titles = st['sheet_titles']
    for lay in list(doc.layouts):
        if lay.name.startswith('SD-'):
            doc.layouts.delete(lay.name)
    for lay in doc.layouts:
        name = lay.name
        if name in ('Model', 'Layout1'):
            continue
        prefix = name.split('-')[0]
        if prefix not in ('HL', 'PL', 'FL', 'NT', 'CP') and not (prefix in ('SN', 'QT') and package.get('parts_schedule')):
            ents = [e for e in lay if e.dxftype() != 'VIEWPORT']
            lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0))
            for e in ents:
                e.translate(10, 10, 0)
        title = titles['HL'] if prefix == 'HL' and package.get('hl_generic') else titles.get(name, titles.get(prefix, ['Wall Finish']))
        if prefix in ('PL', 'FL'):
            title = titles[prefix] + [(package.get('part_titles') or {}).get(name) or f'PART {int(name.split("-")[1])}']
        if prefix == 'CP':
            title = titles[prefix] + [(package.get('part_titles') or {}).get(name) or '-']
        frame_and_strip(doc, lay, package['sheet_info'], title, 'AS SHOWN' if prefix in ('HL', 'PL', 'DT', 'CP') else '-')


def finish_cut_ticket(doc, lay, info: dict, mark: str):
    """A cut ticket drawn on A4 (0..277 x 0..190) put on the DQ A3 sheet: the drawing moves above
    the title strip (y 6..40) and the sheet gets the DQ frame and strip."""
    ents = [e for e in lay if e.dxftype() != 'VIEWPORT']
    lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0))
    for e in ents:
        e.translate(10, 50, 0)
    title = load_style()['sheet_titles'].get('CT', ['Wall Finish', 'Cut Ticket'])
    frame_and_strip(doc, lay, info, title + [mark], 'NTS')

