"""RFI register for a reference shop drawing, built from the checks the digital draftsman ran
(area check, oversized stones, fixing rule differences, drawing hygiene) - every question carries
its evidence and the sheet it refers to. Drawn on DQ sheets and exported to PDF for sending.
"""
from __future__ import annotations

from typing import Dict, List


def _fmt_cm(mm):
    return f'{round(mm / 10, 1):g}'


def build_items(parts: List[dict], fixing_parts: List[dict], sched: dict, extra: List[dict] = None) -> List[dict]:
    from fixing_layout import compare, layout
    items = []
    add = lambda **k: items.append(dict(no=f'RFI-{len(items) + 1:03d}', **k))
    for p in parts:
        if p.get('status') == 'RFI_REQUIRED' and p.get('stated_area_m2'):
            add(sheet=p['sheet'], subject=f"{p['part']} - area",
                question=(f"The panels drawn for {p['part']} add up to {p['drawn_area_m2']:.2f} m2; the sheet states {p['stated_area_m2']} m2 "
                          f"({p['difference_pct']:+.2f} %). Please confirm the outline and area of {p['part']} "
                          "(open outlines were found at the 95 cm piece, the 50 cm extension below and the notch)."),
                evidence=f"{p['source']}; tolerance 1 %", impact='Stone quantity and cutting list for this part are on hold.')
    big = [r for r in sched['rows'] if r.get('check')]
    if big:
        lst = '; '.join(f"{r['mark']} {_fmt_cm(r['w_mm'])} x {_fmt_cm(r['h_mm'])} cm ({', '.join(f'{k}:{n}' for k, n in r['parts'].items())})" for r in big)
        add(sheet='1-6 / 1-7', subject='Stones over 70 cm high',
            question=f"These stones are taller than the 700 mm panel height used elsewhere: {lst}. Is a horizontal joint missing, "
                     "or are these sizes intended? If intended, please confirm the maximum panel height for the project.",
            evidence='Panel grid as drawn (no joint line found)', impact='Stone sizes for ordering.')
    by_name = {q['part']: q for q in fixing_parts if q.get('panels')}
    diffs = []
    for name, q in sorted(by_name.items()):
        his = sorted({round((c[0] + c[2]) / 2, 1) for c in q.get('channels_mm', []) if c[3] - c[1] > c[2] - c[0]})
        if not his:
            continue
        cmp = compare([c['x'] for c in layout(q['panels'])['channels']], his)
        if cmp['missed'] or cmp['extra']:
            diffs.append(f"{name} ({q['sheet']}): rule gives channels at {', '.join(_fmt_cm(x) for x in cmp['extra'][:6])} cm"
                         f"{' ...' if len(cmp['extra']) > 6 else ''}; drawing has {', '.join(_fmt_cm(x) for x in cmp['missed'][:6])} cm"
                         f"{' ...' if len(cmp['missed']) > 6 else ''} ({cmp['matched']}/{cmp['reference']} channels agree)")
    if diffs:
        add(sheet='1-12 .. 1-14', subject='U-channel positions',
            question="Channels are at 200 mm from each panel edge (one centre channel for panels under 540 mm) on most of the "
                     "drawing. Please confirm the intended channel positions where they differ: " + ' | '.join(diffs) +
                     ". In particular: how are the 78 cm end panels of PART 1 fixed (no channel shown)?",
            evidence='Channel centres measured on the fixing sheets; distances from the part edge', impact='Channel metres and clip count.')
    add(sheet='1-12 .. 1-15', subject='Brackets / anchors to the wall',
        question="The fixing sheets show channels and clips but not the brackets and anchors that hold the channels to the wall. "
                 "Please provide bracket type and spacing along the channel, and anchor type per substrate (concrete: wedge anchor; "
                 "AAC block: universal frame anchor, per sheets 1-10 / 1-11), or the structural engineer's approved layout.",
        evidence='Sheets 1-10 / 1-11 name the components but give no spacing', impact='Bracket and anchor quantities; structural approval.')
    for e in extra or []:
        add(**e)
    return items


def draw(items: List[dict], info: dict, out_dxf: str, out_pdf: str = None) -> Dict[str, object]:
    import drafting_standards as ds
    with ds.drawing_style('DQ'):   # drawn on DQ sheets
        return _draw(items, info, out_dxf, out_pdf)


def _draw(items: List[dict], info: dict, out_dxf: str, out_pdf: str = None) -> Dict[str, object]:
    import ezdxf
    import drafting_standards as ds
    import house_style_dq as dq
    doc = ezdxf.new('R2018')
    doc.units = 4
    for name in ('GR-BORDER', 'GR-TITLE', 'GR-TEXT', 'GR-NOTE', 'GR-RFI'):
        doc.layers.add(name)
    st = dq.load_style()
    ax0, ay0, ax1, ay1 = st['drawing_area']
    sheets, page, y, lay = [], 0, None, None

    def new_page():
        nonlocal page, lay, y
        page += 1
        lay = dq.new_sheet(doc, f'RFI-{page:02d}')
        dq._text(lay, 'REQUEST FOR INFORMATION - REFERENCE SHOP DRAWING REVIEW', (ax0 + 4, ay1 - 8), 5.0, 'GR-TITLE')
        dq._text(lay, f"TO: {info.get('to', '-')}    FROM: {info.get('from', '-')}    REF: {info.get('reference', '-')}    DATE: {info.get('date', '-')}",
                 (ax0 + 4, ay1 - 15), 2.5, 'GR-TEXT')
        sheets.append(lay.name)
        y = ay1 - 24

    new_page()
    width = ax1 - ax0 - 12
    for it in items:
        blocks = [(f"{it['no']}  |  SHEET {it['sheet']}  |  {it['subject'].upper()}", 3.5, 'GR-TITLE'),
                  ('QUESTION: ' + it['question'], 2.5, 'GR-TEXT'),
                  ('EVIDENCE: ' + it['evidence'], 1.8, 'GR-NOTE'),
                  ('IMPACT: ' + it['impact'], 1.8, 'GR-NOTE'),
                  ('RESPONSE: ..........................................................................................   BY: ...............   DATE: ...........', 2.5, 'GR-TEXT')]
        lines = []
        for text, h, layer in blocks:
            hh, parts = dq._fit_lines(text, width, (h,), max_lines=12)
            lines += [(p, hh, layer) for p in parts]
        need = sum(h * 1.7 for _, h, _ in lines) + 6
        if y - need < ay0 + 4:
            new_page()
        for text, h, layer in lines:
            dq._text(lay, text, (ax0 + 6, y), h, layer)
            y -= h * 1.7
        dq._line(lay, (ax0 + 4, y + 1), (ax1 - 4, y + 1), 'GR-NOTE')
        y -= 5
    numbers = {name: f'RFI-{i}' for i, name in enumerate(sheets, 1)}
    info = dict(info, style='DQ', sheet_numbers=numbers)
    for name in sheets:
        dq.frame_and_strip(doc, doc.layouts.get(name), info, ['Shop Drawing Review', 'Request for Information'], '-')
    ds.apply(doc)
    audit = ds.audit(doc, dict(details=[], sheet_info=info))
    doc.saveas(out_dxf)
    if out_pdf:
        import matplotlib
        matplotlib.use('Agg')
        from matplotlib.backends.backend_pdf import PdfPages
        import matplotlib.pyplot as plt
        from ezdxf.addons.drawing import Frontend, RenderContext
        from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration, LineweightPolicy
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
        cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK, lineweight_policy=LineweightPolicy.ABSOLUTE)
        with PdfPages(out_pdf) as pdf:
            for name in sheets:
                fig = plt.figure(figsize=(16.54, 11.69))
                ax = fig.add_axes([0, 0, 1, 1])
                Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(doc.layouts.get(name), finalize=True)
                ax.set_xlim(0, 420)
                ax.set_ylim(0, 297)
                pdf.savefig(fig)
                plt.close(fig)
    return dict(dxf=out_dxf, pdf=out_pdf, sheets=sheets, items=len(items), drafting_audit=audit)
