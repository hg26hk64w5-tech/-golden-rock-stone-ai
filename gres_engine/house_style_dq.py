"""DQ house style (drawing_styles/DQ.json): the sheet set and title strip of the approved shop
drawing DQ-26-801 (Eng. Khalil, Villa D139), drawn by the engine from verified project data.

Sheets (A3, paper coordinates, double frame + bottom title strip measured from his DXF):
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
    h, lines = _fit_lines(owner, wid('company'), (S['company_h'], 5.0, 3.5, 2.5))
    _centered(lay, lines, mid('company'), y1 - 3 - h, wid('company'), (h,))
    det = info.get('owner_details') or []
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
        hatch = lay.add_hatch(color=color, dxfattribs={'layer': 'GR-MATERIAL'})
        hatch.paths.add_polyline_path(outline, is_closed=True)
        for o in f.get('openings', []):
            r = [P(o['x'], o['y']), P(o['x'] + o['width'], o['y']), P(o['x'] + o['width'], o['y'] + o['height']), P(o['x'], o['y'] + o['height'])]
            hatch.paths.add_polyline_path(r, is_closed=True)   # nested path = opening left white
            lay.add_lwpolyline(r, close=True, dxfattribs={'layer': 'GR-OPENING'})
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

def parts_sheet(doc, pkg, model, part_no, marks: Dict[str, str]):
    from architectural_massing_v290 import _chain, _datums
    from drafting_standards import choose_scale, fmt_length, scale_label
    st = load_style()
    P_ = st['parts']
    lay = new_sheet(doc, f'PL-{part_no:02d}')
    ax0, ay0, ax1, ay1 = st['drawing_area']
    f = model['facade']
    poly = f['outline']
    x0, y0, x1, y1 = _poly_bbox(poly)
    box = (ax0 + 34, ay0 + 16, ax1 - 12, ay1 - 30)
    fit = min((box[2] - box[0]) / (x1 - x0), (box[3] - box[1]) / (y1 - y0))
    n = choose_scale(fit)
    sc = 1 / n
    ox = (box[0] + box[2]) / 2 - (x0 + x1) / 2 * sc
    oy = (box[1] + box[3]) / 2 - (y0 + y1) / 2 * sc
    P = lambda x, y: (ox + x * sc, oy + y * sc)
    lay.add_lwpolyline([P(*p) for p in poly], close=True, dxfattribs={'layer': 'GR-STONE'})
    panels = model['panelization']['panels']
    for p in panels:
        a = p['bbox_mm']
        lay.add_lwpolyline([P(a[0], a[1]), P(a[2], a[1]), P(a[2], a[3]), P(a[0], a[3])], close=True, dxfattribs={'layer': 'GR-JOINT'})
        mk = marks.get(p['id'])
        if mk and _fits(mk, 1.8, (a[2] - a[0]) * sc * .9) and (a[3] - a[1]) * sc >= 4:
            _text(lay, mk, P((a[0] + a[2]) / 2, (a[1] + a[3]) / 2), 1.8, 'GR-PANEL-MARK', 'MC')
    for o in f.get('openings', []):
        lay.add_lwpolyline([P(o['x'], o['y']), P(o['x'] + o['width'], o['y']), P(o['x'] + o['width'], o['y'] + o['height']), P(o['x'], o['y'] + o['height'])],
                           close=True, dxfattribs={'layer': 'GR-OPENING'})
    pp = [p['bbox_mm'] for p in panels]
    _chain(lay, _datums([e for a in pp for e in (a[0], a[2])], x0, x1), sc, ox, P(0, y1)[1], P_['chain_offset'])
    _chain(lay, [x0, x1], sc, ox, P(0, y1)[1], P_['overall_offset'] + 4)
    _chain(lay, _datums([e for a in pp for e in (a[1], a[3])], y0, y1), sc, oy, P(x0, 0)[0], -P_['chain_offset'], vertical=True)
    _chain(lay, [y0, y1], sc, oy, P(x0, 0)[0], -(P_['overall_offset'] + 4), vertical=True)
    area = sum((a[2] - a[0]) * (a[3] - a[1]) for a in pp) / 1e6
    label = [P_['label'].format(n=part_no), P_['area'].format(area=area)]
    big = max(f.get('openings', []), key=lambda o: o['width'] * o['height'], default=None)
    if big and big['width'] * sc >= 40 and big['height'] * sc >= 16:
        cx, cy = P(big['x'] + big['width'] / 2, big['y'] + big['height'] / 2)
        _centered(lay, label, cx, cy, big['width'] * sc - 4, (P_['label_h'],), 'GR-TITLE')
    else:
        _centered(lay, label, (box[0] + box[2]) / 2, ay0 + 6, 120, (P_['label_h'],), 'GR-TITLE')
    _text(lay, f"{f.get('name') or f['id']} - ELEVATION {f['id']} - {scale_label(n)} - DIMENSIONS IN CM", (ax0 + 4, ay1 - 6), 2.5, 'GR-TITLE')
    return lay


# ---------------------------------------------------------------- notes

def notes_sheet(doc, package):
    from drafting_standards import general_notes
    from drawing_methods import general_notes as method_notes
    st = load_style()
    lay = new_sheet(doc, 'NT-01')
    ax0, ay0, ax1, ay1 = st['drawing_area']
    _text(lay, 'GENERAL NOTES', (ax0 + 4, ay1 - 8), 5.0, 'GR-TITLE')
    holds = sorted({h for d in package['details'] for h in d.get('holds', [])})
    lines = general_notes() + method_notes() + ([f'HOLD: {h.replace("_", " ")}' for h in holds])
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
    st = load_style()
    for name, elevs, titles in st['elevation_pairs']:
        highlighted_sheet(doc, pkg, name, elevs, titles, package['sheet_info'])
    marks = {r['panel_id']: r.get('mark') for r in package['panels']}
    for i, model in enumerate(sorted(pkg['facade_models'], key=lambda m: m['facade']['id']), 1):
        parts_sheet(doc, pkg, model, i, marks)
    notes_sheet(doc, package)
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
        if prefix not in ('HL', 'PL', 'NT'):
            ents = [e for e in lay if e.dxftype() != 'VIEWPORT']
            lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0))
            for e in ents:
                e.translate(10, 10, 0)
        title = titles.get(name, titles.get(prefix, ['Wall Finish']))
        if prefix == 'PL':
            title = titles['PL'] + [f'PART {int(name.split("-")[1])}']
        frame_and_strip(doc, lay, package['sheet_info'], title, 'AS SHOWN' if prefix in ('HL', 'PL', 'DT') else '-')
