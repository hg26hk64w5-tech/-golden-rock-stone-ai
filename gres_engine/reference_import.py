"""Read the wall parts of a reference shop drawing (DQ style: sheets drawn as A3 frames in
model space, metres, panel grids as lines, "PART n" + "<area> SQM" labels) and turn every part
into panels in mm, checked against the area the drawing states.

The result is DRAFT data: status UNVERIFIED_REFERENCE until a person approves it. A part whose
drawn panels do not add up to its stated area (outside the tolerance) is an RFI, never "fixed".

    python reference_import.py "<drawing>.dxf" out.json [--sheets 1-6,1-7,1-8,1-9]
"""
from __future__ import annotations

import json
import re
import sys
from typing import Dict, List

AREA_TOLERANCE = 0.01   # 1 % between the drawn panels and the stated SQM


def _txt(e) -> str:
    return (e.dxf.text if e.dxftype() == 'TEXT' else e.plain_text()).strip()


def _sheet_frames(msp) -> Dict[str, tuple]:
    """Outer A-size frames on the 'Layout' layer, keyed by the sheet number written inside them."""
    frames = []
    for e in msp.query('LWPOLYLINE[layer=="Layout"]'):
        if not e.closed:
            continue
        pts = e.get_points()
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        if w > 0 and h > 0 and abs(w / h - 2 ** 0.5) < 0.05:
            frames.append((min(xs), min(ys), max(xs), max(ys)))
    inside = lambda f, g: g != f and g[0] <= f[0] and g[1] <= f[1] and g[2] >= f[2] and g[3] >= f[3]
    outer = [f for f in frames if not any(inside(f, g) for g in frames)]
    out = {}
    for t in msp.query('TEXT MTEXT[layer=="Layout"]'):
        s, p = _txt(t), t.dxf.insert
        if re.fullmatch(r'\d+-\d+', s):
            for f in outer:
                if f[0] <= p.x <= f[2] and f[1] <= p.y <= f[3]:
                    out[s] = f
    return out


def extract_parts(path: str, sheets=('1-6', '1-7', '1-8', '1-9'), layer: str = '0', unit_mm: float = 1000.0,
                  channel_width_mm=(35.0, 45.0), fixing_block: str = '121') -> List[dict]:
    """Also reads a fixing layout drawn over the panels: U-channels (closed outlines about 40 mm wide)
    and fixing symbols (INSERTs of fixing_block); they are kept apart from the panel grid."""
    import ezdxf
    from shapely.geometry import LineString, Point
    from shapely.ops import polygonize, unary_union
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    frames = _sheet_frames(msp)
    parts = []
    for sheet in sheets:
        if sheet not in frames:
            parts.append(dict(sheet=sheet, status='RFI_REQUIRED', missing=['SHEET_NOT_FOUND']))
            continue
        f = frames[sheet]
        strip_top = f[1] + (f[3] - f[1]) * 0.13            # leave the title strip out
        inside = lambda p: f[0] <= p[0] <= f[2] and strip_top <= p[1] <= f[3]
        segs, sheet_channels = [], []
        sheet_fixings = [(i.dxf.insert.x, i.dxf.insert.y, i.dxf.xscale < 0, round(i.dxf.rotation) % 360)
                         for i in msp.query('INSERT') if i.dxf.name == fixing_block and inside((i.dxf.insert.x, i.dxf.insert.y))]
        for e in msp.query('LINE LWPOLYLINE'):
            if e.dxf.layer != layer:
                continue
            if e.dxftype() == 'LINE':
                pts = [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
            else:
                pts = [(p[0], p[1]) for p in e.get_points()]
                if e.closed:
                    pts.append(pts[0])
            if all(inside(p) for p in pts):
                if e.dxftype() == 'LWPOLYLINE' and e.closed:
                    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                    w, h = (max(xs) - min(xs)) * unit_mm, (max(ys) - min(ys)) * unit_mm
                    if channel_width_mm[0] <= min(w, h) <= channel_width_mm[1] and max(w, h) > 300:
                        sheet_channels.append((min(xs), min(ys), max(xs), max(ys)))
                        continue
                segs += [LineString([a, b]) for a, b in zip(pts, pts[1:]) if a != b]
        faces = [p for p in polygonize(unary_union(segs)) if p.area > 1e-4]
        labels = [(_txt(t), (t.dxf.insert.x, t.dxf.insert.y)) for t in msp.query('TEXT MTEXT')
                  if t.dxf.layer in (layer, 'Layout') and inside((t.dxf.insert.x, t.dxf.insert.y))]
        names = [(l, p) for l, p in labels if re.fullmatch(r'PART \d+', l)]
        areas = [(float(l.split()[0]), p) for l, p in labels if re.fullmatch(r'[\d.]+\s+SQM', l)]
        tops = [p for l, p in labels if l == 'TOP']
        # the engineer's own dimensions (explicit values take precedence over measured lines)
        sheet_dims = []
        for d in msp.query('DIMENSION'):
            if not (d.dxf.hasattr('defpoint2') and d.dxf.hasattr('defpoint3')) or not inside((d.dxf.defpoint.x, d.dxf.defpoint.y)):
                continue
            ang = round(d.dxf.get('angle', 0)) % 180
            if ang not in (0, 90):
                continue
            a, b = (d.dxf.defpoint2.x, d.dxf.defpoint3.x) if ang == 0 else (d.dxf.defpoint2.y, d.dxf.defpoint3.y)
            line = d.dxf.defpoint.y if ang == 0 else d.dxf.defpoint.x
            try:
                value = d.get_measurement()
            except Exception:
                continue
            sheet_dims.append(dict(axis='x' if ang == 0 else 'y', a=min(a, b), b=max(a, b), line=line, value=value,
                                   mid=((a + b) / 2, line) if ang == 0 else (line, (a + b) / 2)))
        # connected groups of faces (a part, its return strips, its TOP strip)
        groups, left = [], list(faces)
        while left:
            g = [left.pop()]
            grew = True
            while grew:
                grew = False
                for q in list(left):
                    if any(q.distance(x) < 1e-3 for x in g):
                        g.append(q)
                        left.remove(q)
                        grew = True
            groups.append(g)
        by_part = {l: [] for l, _ in names}
        for g in groups:   # every group belongs to the nearest PART label (labels sit under their part)
            cx = unary_union(g).centroid.x
            if names:
                by_part[min(names, key=lambda n: abs(n[1][0] - cx))[0]].extend(g)
        for name, p in names:
            stated = min(areas, key=lambda a: (a[1][0] - p[0]) ** 2 + (a[1][1] - p[1]) ** 2)[0] if areas else None
            g = by_part[name]
            if not g:
                parts.append(dict(sheet=sheet, part=name, status='RFI_REQUIRED', missing=['NO_PANELS_FOUND']))
                continue
            x0 = min(q.bounds[0] for q in g)
            y0 = min(q.bounds[1] for q in g)
            area = sum(q.area for q in g)
            # TOP strip = the whole row band of a face labelled TOP; strips = groups apart from the main body
            top_rows = [q.bounds for q in g if any(q.contains(Point(t)) for t in tops)]
            in_top = lambda q: any(q.bounds[1] >= b[1] - 1e-3 and q.bounds[3] <= b[3] + 1e-3 for b in top_rows)
            part_groups = [x for x in groups if x[0] in g]
            main = max(part_groups, key=lambda x: sum(q.area for q in x))
            panels = []
            for i, q in enumerate(sorted(g, key=lambda q: (round(q.bounds[1], 3), q.bounds[0])), 1):
                b = q.bounds
                rect = abs(q.area - (b[2] - b[0]) * (b[3] - b[1])) <= 1e-6 + 0.01 * q.area
                mm = lambda v, o: round((v - o) * unit_mm, 1)
                panel = dict(id=f"{name.replace(' ', '')}-{i:03d}", bbox_mm=[mm(b[0], x0), mm(b[1], y0), mm(b[2], x0), mm(b[3], y0)],
                             top_strip=in_top(q), strip=not any(q is x for x in main))
                if not rect:
                    panel['poly_mm'] = [[mm(x, x0), mm(y, y0)] for x, y in list(q.exterior.coords)[:-1]]
                panels.append(panel)
            u = unary_union(g)
            holes = [] if u.geom_type != 'Polygon' else [r.bounds for r in u.interiors]
            openings = [dict(id=f'O{k}', x=round((b[0] - x0) * unit_mm, 1), y=round((b[1] - y0) * unit_mm, 1),
                             width=round((b[2] - b[0]) * unit_mm, 1), height=round((b[3] - b[1]) * unit_mm, 1))
                        for k, b in enumerate(holes, 1)]
            # this part's dimensions: those nearest to this part's label column, grouped into rows
            mine = [d for d in sheet_dims if min(names, key=lambda n: abs(n[1][0] - d['mid'][0]))[0] == name]
            rows = {}
            for d in mine:
                rows.setdefault((d['axis'], round(d['line'], 3)), []).append(d)
            dim_rows = []
            for (axis, line), ds in sorted(rows.items(), key=lambda kv: (kv[0][0], kv[0][1])):
                o = x0 if axis == 'x' else y0
                datums = sorted({round((v - o) * unit_mm, 1) for d in ds for v in (d['a'], d['b'])})
                sd = sorted(ds, key=lambda d: d['a'])
                dim_rows.append(dict(axis=axis, line_mm=round((line - (y0 if axis == 'x' else x0)) * unit_mm, 1), datums_mm=datums,
                                     spans_mm=[[round((d['a'] - o) * unit_mm, 1), round((d['b'] - o) * unit_mm, 1)] for d in sd],
                                     values_cm=[round(d['value'] * unit_mm / 10, 2) for d in sd]))
            edges = {'x': set(), 'y': set()}
            for q in g:
                b = q.bounds
                edges['x'] |= {round((b[0] - x0) * unit_mm), round((b[2] - x0) * unit_mm)}
                edges['y'] |= {round((b[1] - y0) * unit_mm), round((b[3] - y0) * unit_mm)}
            checks = [any(abs(v - e) <= 2 for e in edges[r['axis']]) for r in dim_rows for v in r['datums_mm']]
            dims_on_edges = round(100 * sum(checks) / len(checks), 1) if checks else None
            near = lambda x: min(names, key=lambda n: abs(n[1][0] - x))[0] == name
            channels = [[round((c[0] - x0) * unit_mm, 1), round((c[1] - y0) * unit_mm, 1), round((c[2] - x0) * unit_mm, 1), round((c[3] - y0) * unit_mm, 1)]
                        for c in sheet_channels if near((c[0] + c[2]) / 2)]
            fixings = [dict(x=round((fx - x0) * unit_mm, 1), y=round((fy - y0) * unit_mm, 1), mirrored=mir, rotation=rot)
                       for fx, fy, mir, rot in sheet_fixings if near(fx)]
            diff = None if stated is None else (area - stated) / stated
            ok = diff is not None and abs(diff) <= AREA_TOLERANCE
            missing = [] if ok else ([f'AREA_MISMATCH: drawn {area:.2f} m2 vs stated {stated} m2'] if stated else ['STATED_AREA_NOT_FOUND'])
            parts.append(dict(sheet=sheet, part=name, stated_area_m2=stated, drawn_area_m2=round(area, 3),
                              difference_pct=None if diff is None else round(diff * 100, 2),
                              status='UNVERIFIED_REFERENCE' if ok else 'RFI_REQUIRED', missing=missing,
                              size_mm=[round((max(q.bounds[2] for q in g) - x0) * unit_mm, 1), round((max(q.bounds[3] for q in g) - y0) * unit_mm, 1)],
                              panels=panels, openings=openings, dim_rows=dim_rows, dims_on_panel_edges_pct=dims_on_edges,
                              channels_mm=channels, fixings_mm=fixings,
                              source=f'{path.split("/")[-1]} sheet {sheet}'))
    return parts


def part_model(part: dict) -> dict:
    """A facade model the DQ parts sheet can draw (outline = overall size; holes come from the panels)."""
    w, h = part['size_mm']
    return dict(facade=dict(id=part['part'].split()[-1], name=part['part'], outline=[(0, 0), (w, 0), (w, h), (0, h)],
                            openings=part.get('openings', []), draw_outline=False),
                panelization=dict(panels=part['panels']), dim_rows=part.get('dim_rows'))


def redraw_dq(parts: List[dict], out_path: str, info: dict, fixing_parts: List[dict] = None) -> dict:
    """Redraw the parts in the DQ house style (one PARTS LAYOUT sheet per part) and audit them.
    RFI parts are drawn too, with the RFI written on the sheet, so the gap is visible."""
    import drafting_standards as ds
    with ds.drawing_style('DQ'):   # DQ sheets: dimensions in cm
        return _redraw_dq(parts, out_path, info, fixing_parts)


def _redraw_dq(parts: List[dict], out_path: str, info: dict, fixing_parts: List[dict] = None) -> dict:
    import ezdxf
    import drafting_standards as ds
    import house_style_dq as dq
    doc = ezdxf.new('R2018')
    doc.units = 4
    for name in ('GR-BORDER', 'GR-STONE', 'GR-JOINT', 'GR-OPENING', 'GR-DIMS', 'GR-DIM-EXT', 'GR-TITLE', 'GR-TEXT',
                 'GR-PANEL-MARK', 'GR-RFI', 'GR-NOTE', 'GR-FIXING'):
        doc.layers.add(name)
    from parts_schedule import quantities, schedule
    numbers, drawn = {}, []
    usable = [p for p in parts if p.get('panels')]
    sched = schedule(usable, info.get('thickness_mm'))
    for i, part in enumerate(usable, 1):
        lay = dq.parts_sheet(doc, {}, part_model(part), int(part['part'].split()[-1]), sched['marks'])
        numbers[lay.name] = f"{part['sheet']}" + ('' if sum(q['sheet'] == part['sheet'] for q in usable) == 1 else f"-{part['part'].split()[-1]}")
        note = (f"FROM REFERENCE {part['source']} - DRAWN {part['drawn_area_m2']:.2f} SQM / STATED {part['stated_area_m2']} SQM"
                f" ({part['difference_pct']:+.2f} %) - {part['status']}")
        dq._text(lay, note, (12, 277), 1.8, 'GR-RFI' if part['status'] == 'RFI_REQUIRED' else 'GR-NOTE')
        for k, m in enumerate(part.get('missing', [])):
            dq._text(lay, 'RFI: ' + m, (12, 272 - 3.5 * k), 2.5, 'GR-RFI')
        drawn.append(lay.name)
    fixing = {}
    by_name = {q['part']: q for q in (fixing_parts or []) if q.get('panels')}
    for part in usable:   # fixing layout by the learned rule, compared with the reference's own channels when known
        k = int(part['part'].split()[-1])
        src = by_name.get(part['part'], part)          # the reference fixing sheet: its panels and channels share coordinates
        ref = sorted({round((c[0] + c[2]) / 2, 1) for c in src.get('channels_mm', []) if c[3] - c[1] > c[2] - c[0]}) or None
        lay, fl = dq.fixing_sheet(doc, part_model(src), k, f'FL-{k:02d}', ref)
        shared = sum(q.get('sheet') == src.get('sheet') for q in by_name.values()) > 1
        numbers[lay.name] = (src.get('sheet') or 'FL') + (f'-{k}' if shared or src is part else '')
        fixing[part['part']] = dict(channel_length_m=fl['channel_length_m'], clips=fl['clips'], channels=len(fl['channels']))
        drawn.append(lay.name)
    qty = quantities(usable, fixing, sched)
    last = max((int(n.split('-')[1]) for n in numbers.values() if n.count('-') >= 1 and n.split('-')[1].isdigit()), default=15)
    extra = dq.schedule_sheets(doc, sched) + [dq.quantities_sheet(doc, qty).name]
    for k, name in enumerate(extra, 1):
        numbers[name] = f'1-{last + k}'
    info = dict(info, style='DQ', sheet_numbers=numbers)
    for name in extra:
        kind = 'Quantities' if name.startswith('QT') else 'Stone Schedule'
        dq.frame_and_strip(doc, doc.layouts.get(name), info, ['Wall Finish', kind], '-')
    for name in drawn:
        lay = doc.layouts.get(name)
        k = int(name.split('-')[1])
        part = next(q for q in usable if int(q['part'].split()[-1]) == k)
        kind = 'FIXING LAYOUT' if name.startswith('FL') else 'PARTS LAYOUT'
        dq.frame_and_strip(doc, lay, info, ['Wall Finish', kind, part['part']], 'AS SHOWN')
    ds.apply(doc)
    audit = ds.audit(doc, dict(details=[], sheet_info=info))
    doc.saveas(out_path)
    return dict(path=out_path, sheets=drawn + extra, sheet_numbers=numbers, drafting_audit=audit, fixing=fixing,
                schedule=sched, quantities=qty)


if __name__ == '__main__':
    args = sys.argv[1:]
    sheets = ('1-6', '1-7', '1-8', '1-9')
    if '--sheets' in args:
        i = args.index('--sheets')
        sheets = tuple(args[i + 1].split(','))
        args = args[:i] + args[i + 2:]
    res = extract_parts(args[0], sheets)
    with open(args[1], 'w', encoding='utf-8') as fh:
        json.dump(dict(status='DRAFT_FROM_REFERENCE_NOT_APPROVED', parts=res), fh, indent=1)
    for p in res:
        print(p.get('part'), p['status'], p.get('stated_area_m2'), p.get('drawn_area_m2'), p.get('difference_pct'),
              'dims', sum(len(r['values_cm']) for r in p.get('dim_rows', [])), 'on edges %', p.get('dims_on_panel_edges_pct'), p.get('missing'))
