"""Stage 3 of the drafting chain: the visual checker.

Reads the sheets exactly as they will plot (paper-space millimetres, block references and
dimensions expanded, text measured with real font metrics) and reports what a checking engineer
would circle in red. It never changes the drawing: every finding is returned to the stage that
owns it (here always the draftsman, i.e. the GRES drawing code), with the sheet, the detail and
the paper position, so it can be fixed at the source.

Checks
  TEXT_TOO_SMALL   text plots below MIN_TEXT_MM
  TEXT_OVERLAP     two texts overlap on paper (labels, dimension figures, notes)
  OUTSIDE_FRAME    a detail's text leaves its frame, or a drawing's text runs into the summary column
  LEADER_CROSSING  two label leaders cross each other
"""
from ezdxf import bbox

MIN_TEXT_MM = 1.8          # smallest plotted text accepted on an A3 sheet
OVERLAP_FRACTION = 0.15    # share of the smaller text box that may be covered before it is a clash
SHEET_PREFIXES = ('DT-', 'GN-', 'SN-', 'SV-', 'CP-')
OWNER = 'DRAFTSMAN'


def _flat(entity):
    if entity.dxftype() in ('INSERT', 'DIMENSION'):
        for v in entity.virtual_entities():
            yield from _flat(v)
    else:
        yield entity


def _text_of(e):
    return e.dxf.text if e.dxftype() == 'TEXT' else e.plain_text()


def _height(e):
    return e.dxf.height if e.dxftype() == 'TEXT' else e.dxf.char_height


def _box(e):
    b = bbox.extents([e])
    return (b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y) if b.has_data else None


def _overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / small if small > 0 else 0.0


def _segments(poly):
    pts = [(p[0], p[1]) for p in poly.get_points('xy')]
    return list(zip(pts, pts[1:]))


def _cross(s, t):
    """Proper crossing of two segments (touching at an end point does not count)."""
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    (p1, p2), (q1, q2) = s, t
    d1, d2, d3, d4 = orient(q1, q2, p1), orient(q1, q2, p2), orient(p1, p2, q1), orient(p1, p2, q2)
    return d1 * d2 < -1e-9 and d3 * d4 < -1e-9


def check_layout(layout, cells=None):
    """cells: {detail_id: (frame box, drawing box)} for DT sheets. Returns findings."""
    texts, leaders, out = [], [], []
    for e in layout:
        owner = e.dxf.name if e.dxftype() == 'INSERT' else None
        for v in _flat(e):
            t = v.dxftype()
            if t in ('TEXT', 'MTEXT'):
                txt = _text_of(v).strip()
                box = _box(v) if txt else None
                if box:
                    texts.append(dict(text=txt, height=_height(v), box=box, detail=owner, layer=v.dxf.layer))
            elif t == 'LWPOLYLINE' and v.dxf.layer == 'GR-SECTION-LEADER':
                leaders.append((owner, _segments(v)))

    def finding(code, message, box, detail=None, texts_=()):
        out.append(dict(code=code, sheet=layout.name, detail_id=detail, owner=OWNER, message=message,
                        box=tuple(round(c, 1) for c in box), texts=list(texts_)))

    for t in texts:
        if t['height'] < MIN_TEXT_MM - 1e-6:
            finding('TEXT_TOO_SMALL', f"'{t['text'][:40]}' plots {t['height']:.2f} mm (min {MIN_TEXT_MM})",
                    t['box'], t['detail'], [t['text']])
    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            if _overlap(a['box'], b['box']) > OVERLAP_FRACTION:
                box = (min(a['box'][0], b['box'][0]), min(a['box'][1], b['box'][1]),
                       max(a['box'][2], b['box'][2]), max(a['box'][3], b['box'][3]))
                finding('TEXT_OVERLAP', f"'{a['text'][:30]}' overlaps '{b['text'][:30]}'", box,
                        a['detail'] or b['detail'], [a['text'], b['text']])
    for detail, (frame, drawing) in (cells or {}).items():
        for t in texts:
            if t['detail'] != detail:
                continue
            x0, y0, x1, y1 = t['box']
            if x0 < drawing[0] - .5 or x1 > drawing[2] + .5 or y0 < frame[1] - .5 or y1 > frame[3] + .5:
                finding('OUTSIDE_FRAME', f"'{t['text'][:40]}' leaves the drawing area", t['box'], detail, [t['text']])
    for i, (da, sa) in enumerate(leaders):
        for db, sb in leaders[i + 1:]:
            hit = next(((s, u) for s in sa for u in sb if _cross(s, u)), None)
            if hit:
                (p, q), _ = hit
                finding('LEADER_CROSSING', 'two label leaders cross',
                        (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])), da or db)
    return out


def check_sheets(doc, detail_package=None):
    """Check every GRES paper sheet. Returns the stage report: PASS, or RETURNED with findings."""
    cells = {}
    for d in (detail_package or {}).get('details', []):
        if 'sheet' in d:
            x, y, w, h = d.get('cell') or (0, 130 - (d['view'] - 1) * 129, 400, 125)   # annotate_package records it
            cells.setdefault(d['sheet'], {})[d['id']] = ((x, y, x + w, y + h), (x, y, x + 296, y + h))
    findings, sheets = [], []
    for layout in doc.layouts:
        if layout.name.startswith(SHEET_PREFIXES):
            sheets.append(layout.name)
            findings += check_layout(layout, cells.get(layout.name))
    by_code = {}
    for f in findings:
        by_code[f['code']] = by_code.get(f['code'], 0) + 1
    return dict(stage='VISUAL_CHECK', status='RETURNED' if findings else 'PASS', sheets_checked=sheets,
                finding_count=len(findings), by_code=by_code, findings=findings,
                note='Machine check of plotted text and leaders only; human / AutoCAD plot acceptance still required.')


def render_findings(doc, report, outdir, dpi=110):
    """PNG of each sheet with a finding, problems boxed in red, for the person who fixes them."""
    from pathlib import Path
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    from ezdxf.addons.drawing import RenderContext, Frontend
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True); files = []
    for sheet in sorted({f['sheet'] for f in report['findings']}):
        fig = plt.figure(figsize=(16.5, 11.7)); ax = fig.add_axes([0, 0, 1, 1])
        Frontend(RenderContext(doc), MatplotlibBackend(ax)).draw_layout(doc.layouts.get(sheet))
        for n, f in enumerate(f for f in report['findings'] if f['sheet'] == sheet):
            x0, y0, x1, y1 = f['box']
            ax.add_patch(Rectangle((x0 - 1, y0 - 1), x1 - x0 + 2, y1 - y0 + 2, fill=False, color='red', lw=1.5))
            ax.text(x1 + 1, y1 + 1, f"{n + 1} {f['code']}", color='red', fontsize=7)
        path = outdir / f'{sheet}_visual_check.png'
        fig.savefig(path, dpi=dpi); plt.close(fig); files.append(str(path))
    return files


if __name__ == '__main__':
    import json, sys, ezdxf
    doc = ezdxf.readfile(sys.argv[1])
    rep = check_sheets(doc)
    if len(sys.argv) > 2:
        rep['images'] = render_findings(doc, rep, sys.argv[2])
    print(json.dumps({k: v for k, v in rep.items() if k != 'findings'} | {'findings': rep['findings'][:50]}, indent=1))
