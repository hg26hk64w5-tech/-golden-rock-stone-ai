"""Site survey register and drawing (SV sheets).

Course practice: before anything is ordered, every dimension the site must measure is marked '?'
on a drawing referenced to the wall, measured more densely at corners; the returned values
replace the '?'. Items:
- every missing millimetre value of a detail (RFI fields ending in _mm). Installation values
  shared by all details of a wall are listed once per wall;
- six substrate offset points per wall: the corners and mid-span, at the bottom and the top.
Specification RFIs (sealant, waterproofing, ...) are design questions, not site measurements,
and are left to the RFI schedule.
"""
from collections import OrderedDict

NOTE = 'DO NOT ORDER BEFORE THIS SURVEY IS RETURNED AND THE VALUES ARE VERIFIED'


def _offsets(raw):
    """Model-space x offset of each wall, exactly as project_details.compile_package lays them out."""
    out = {}
    cursor = 0
    for w in sorted(raw['walls'], key=lambda w: w['elevation']):
        out[w['id']] = cursor
        cursor += w['width'] + 2000
    return out


def build_survey(raw, detail_package):
    offsets = _offsets(raw)
    walls = {w['id']: w for w in raw['walls']}
    items = []
    seen = OrderedDict()
    for d in detail_package['details']:
        w = walls[d['wall_id']]
        pt = d.get('point_mm')   # wall-level details (wall.details) carry no location: shown at the wall centre
        local = (pt[0] - offsets[w['id']], pt[1]) if pt else (w['width'] / 2, w['height'] / 2)
        for f in d['missing']:
            if '.' not in f or not f.endswith('_mm'):
                continue
            shared = f.startswith('installation.')
            key = (w['id'], f) if shared else (d['id'], f)
            if key in seen:
                continue
            seen[key] = dict(wall_id=w['id'], elevation=w['elevation'], kind='DETAIL_VALUE', field=f,
                             detail_id=None if shared else d['id'],
                             item=f"{f} ({'all details of the wall' if shared else d['side'] + ' ' + d['opening_id']})",
                             at_mm=(w['width'] / 2, w['height'] / 2) if shared else local)
    for w in sorted(raw['walls'], key=lambda w: w['elevation']):
        W, H = w['width'], w['height']
        for name, at in (('BOTTOM LEFT', (0, 0)), ('BOTTOM MID', (W / 2, 0)), ('BOTTOM RIGHT', (W, 0)),
                         ('TOP LEFT', (0, H)), ('TOP MID', (W / 2, H)), ('TOP RIGHT', (W, H))):
            items.append(dict(wall_id=w['id'], elevation=w['elevation'], kind='SUBSTRATE_OFFSET',
                              field='substrate_offset_mm', detail_id=None, at_mm=at,
                              item=f'SUBSTRATE FACE OFFSET FROM REFERENCE LINE, {name} (+ OUT / - IN)'))
        items.extend(v for v in seen.values() if v['wall_id'] == w['id'])
    for n, it in enumerate(items, 1):
        it['no'] = n
    return dict(items=items, note=NOTE, status='SURVEY_REQUIRED')


def annotate_survey(doc, survey, raw, package=None):
    if 'GR-SURVEY' not in doc.layers:
        doc.layers.add('GR-SURVEY', color=6)
    at = {'layer': 'GR-SURVEY'}
    for w in sorted(raw['walls'], key=lambda w: w['elevation']):
        lay = doc.layouts.new(f"SV-{w['elevation']}")
        lay.page_setup(size=(420, 297), margins=(10, 10, 10, 10))
        from project_details import _a3_title_block
        _a3_title_block(lay, package or {}, f"SITE SURVEY - ELEVATION {w['elevation']}", 'NTS')
        lay.add_text(f"SITE SURVEY - ELEVATION {w['elevation']} ({w['id']})", height=5, dxfattribs={'insert': (0, 268)})
        lay.add_text(NOTE, height=2.5, dxfattribs={**at, 'insert': (0, 261)})
        lay.add_text('Measure every ? and return the value with unit, source and who measured it. '
                     'Offsets referenced to the wall lower-left corner.', height=2.5, dxfattribs={'insert': (0, 255)})
        W, H = w['width'], w['height']
        s = min(240 / W, 185 / H)
        ox, oy = 8, 55
        P = lambda p: (ox + p[0] * s, oy + p[1] * s)
        lay.add_lwpolyline([P((0, 0)), P((W, 0)), P((W, H)), P((0, H))], close=True)
        for o in w.get('openings', []):
            lay.add_lwpolyline([P((o['x'], o['y'])), P((o['x'] + o['width'], o['y'])),
                                P((o['x'] + o['width'], o['y'] + o['height'])), P((o['x'], o['y'] + o['height']))],
                               close=True, dxfattribs={'color': 8})
        mine = [i for i in survey['items'] if i['wall_id'] == w['id']]
        placed = []   # marker boxes (x0, x1, y0, y1): markers at one point fan out until clear
        for it in mine:
            x0, y0 = P(it['at_mm'])
            label = f"?{it['no']}"
            w_box = 3 + len(label) * 1.8 * 0.9 + 1
            for n in range(64):
                x, y = x0 + (n % 4) * 12, y0 - (n // 4) * 6.5
                box = (x - 2.8, x + w_box, y - 2.8, y + 2.9)
                if not any(b[0] < box[1] and box[0] < b[1] and b[2] < box[3] and box[2] < b[3] for b in placed):
                    break
            placed.append(box)
            lay.add_circle((x, y), 2.6, dxfattribs=at)
            lay.add_text(f"?{it['no']}", height=1.8, dxfattribs={**at, 'insert': (x + 3, y + 1)})
        lay.add_text('NO.  ITEM TO MEASURE', height=2.5, dxfattribs={'insert': (262, 245)})
        y = 238
        for it in mine:
            if y < 12:
                lay.add_text('... more in site_survey.items', height=1.8, dxfattribs={**at, 'insert': (262, y)})
                break
            lay.add_mtext(f"?{it['no']}  {it['item']}", dxfattribs={'insert': (262, y), 'char_height': 1.8, 'width': 136})
            y -= 4.2 if len(it['item']) < 62 else 7.6
