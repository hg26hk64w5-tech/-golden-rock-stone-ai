"""Cut ticket per stone mark (DRAFT - NOT FOR CUTTING).

One ticket per ST-xx mark: size, thickness, finish, quantity, the panels it covers, and the work
on each of its four edges, taken from the details that touch that panel. Nothing is assumed: an
edge with no detail says so, and a finish the input does not give is an RFI.

Edge of a detail, seen on the stone's face (elevation view):
  window/door left jamb  -> the stone's RIGHT edge (the stone sits left of the opening)
  window/door right jamb -> LEFT edge;  opening head -> BOTTOM edge;  sill/threshold/base -> TOP edge
  wall base -> BOTTOM edge;  wall corner -> the corner's own position (LEFT or RIGHT)
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from ezdxf.enums import TextEntityAlignment

from drafting_standards import title_block_fields

EDGES = ('TOP', 'BOTTOM', 'LEFT', 'RIGHT')
EDGE_OF_SIDE = {'JAMB_LEFT': 'RIGHT', 'JAMB_RIGHT': 'LEFT', 'HEAD': 'BOTTOM', 'SILL': 'TOP',
                'THRESHOLD': 'TOP', 'BASE': 'TOP', 'WALL_BASE': 'BOTTOM'}
NO_DETAIL = 'NO DETAIL - EDGE FINISH RFI'
FINISH_RFI = 'RFI - surface finish not in the input'


# Details that belong to every stone (typical sections, the edge groove and anchor) or sit behind
# the stone face (fire stop at a slab): listed on the ticket, not drawn on an edge.
NOT_EDGE_WORK = ('TYPICAL_VERTICAL', 'TYPICAL_HORIZONTAL', 'EDGE_FIXING', 'FIRE_STOP')


def edge_of(detail: Dict[str, Any], panel_id: Optional[str] = None) -> Optional[str]:
    side = detail['side']
    if side in ('WALL_CORNER', 'INTERNAL_CORNER'):
        return detail.get('corner_position') if detail.get('corner_position') in ('LEFT', 'RIGHT') else None
    if side == 'WALL_CROWN':
        return 'TOP'
    if side in ('MOVEMENT_JOINT', 'SYSTEM_JUNCTION'):  # the stones on each side of the joint
        return (detail.get('edge_of_panel') or {}).get(panel_id)
    return EDGE_OF_SIDE.get(side)


def describe(detail: Dict[str, Any]) -> str:
    """The kind of edge work, without which opening it is on: two window heads are the same work.
    Detail ids are kept apart (ticket variant 'details') for traceability."""
    side = detail['side']
    if side in ('WALL_CORNER', 'INTERNAL_CORNER'):
        joint = (detail.get('corner_joint') or 'JOINT RFI').replace('_', ' ')
        text = f"{detail.get('corner_kind', '')} CORNER, {joint}".strip()
    elif side == 'WALL_BASE':
        text = 'WALL BASE / FIRST COURSE'
    elif side == 'WALL_CROWN':
        text = f"{(detail.get('crown_kind') or '').replace('_', ' ')} CROWN / TOP COURSE".strip()
    elif side == 'MOVEMENT_JOINT':
        text = 'MOVEMENT JOINT'
    elif side == 'SYSTEM_JUNCTION':
        text = f"JUNCTION TO {detail.get('adjacent_kind') or 'ADJACENT SYSTEM'}"
    else:
        text = f"{detail.get('opening_kind', 'OPENING')} {side.replace('_', ' ')}"
    return text + (' (RFI)' if detail.get('missing') else '')


def panel_edges(package: Dict[str, Any]) -> Dict[str, Dict[str, List[tuple]]]:
    """panel id -> {edge: [(edge work, detail id), ...]}. Raises on a detail side this module
    cannot place, so a new detail type is never silently left off a ticket."""
    by_id = {d['id']: d for d in package['details']}
    out = {}
    for row in package['panels']:
        edges = {e: [] for e in EDGES}
        for did in row.get('detail_ids', []):
            d = by_id[did]
            if d['side'] in NOT_EDGE_WORK:
                continue
            e = edge_of(d, row['panel_id'])
            if e is None:
                raise ValueError(f"Cut ticket: cannot place detail side {d['side']} on a stone edge")
            edges[e].append((describe(d), did))
        out[row['panel_id']] = {e: sorted(v) for e, v in edges.items()}
    return out


def _not_edge_details(package: Dict[str, Any]) -> Dict[str, List[str]]:
    """panel id -> ids of its details that are not edge work (NOT_EDGE_WORK)."""
    side = {d['id']: d['side'] for d in package['details']}
    return {r['panel_id']: [i for i in r.get('detail_ids', []) if side[i] in NOT_EDGE_WORK] for r in package['panels']}


def tickets(package: Dict[str, Any], finish: Optional[str] = None) -> List[Dict[str, Any]]:
    edges = panel_edges(package)
    other = _not_edge_details(package)
    out = []
    for t in package['stone_types']:
        variants: Dict[tuple, Dict[str, Any]] = {}
        for pid in t['panel_ids']:
            sig = tuple((e, tuple(sorted({work for work, _ in edges[pid][e]}))) for e in EDGES)
            v = variants.setdefault(sig, dict(edges={e: (list(w) or [NO_DETAIL]) for e, w in sig},
                                              panel_ids=[], details=set()))
            v['panel_ids'].append(pid)
            v['details'].update(did for e in EDGES for _, did in edges[pid][e])
            v['details'].update(other[pid])
        variants_list = [dict(v, details=sorted(v['details']), quantity=len(v['panel_ids'])) for v in variants.values()]
        open_items = []
        if not finish:
            open_items.append('Surface finish is not in the input.')
        if any(NO_DETAIL in w for v in variants_list for w in v['edges'].values()):
            open_items.append('Edges with no detail: confirm their finish (sawn, honed or chamfered) before cutting.')
        if len(variants_list) > 1:
            open_items.append(f"{t['mark']} covers {len(variants_list)} edge layouts (for example handed pieces): "
                              'cut each variant to its own edges.')
        if any('(RFI)' in x for v in variants_list for w in v['edges'].values() for x in w):
            open_items.append('One or more edge details are still RFI: edge machining is withheld.')
        out.append(dict(mark=t['mark'], material=t['material'], finish=finish or None,
                        thickness_mm=t['thickness_mm'], width_mm=t['width_mm'], height_mm=t['height_mm'],
                        quantity=t['quantity'], area_m2=t['area_m2'], panel_ids=list(t['panel_ids']),
                        variants=variants_list, open_items=open_items, status='DRAFT - NOT FOR CUTTING'))
    return out


def edge_lengths(ticket: Dict[str, Any]) -> tuple:
    """(metres of edge work taken from details, metres of edges with no confirmed finish) over every
    piece of the mark: TOP and BOTTOM edges are the width, LEFT and RIGHT the height."""
    done = open_ = 0.0
    for v in ticket['variants']:
        for e in EDGES:
            length = (ticket['width_mm'] if e in ('TOP', 'BOTTOM') else ticket['height_mm']) * v['quantity'] / 1000
            if any('RFI' in w for w in v['edges'][e]):
                open_ += length
            else:
                done += length
    return done, open_


def _edge_segment(edge: str, x0: float, y0: float, sw: float, sh: float, inset: float):
    return {'TOP': ((x0 + inset, y0 + sh - inset), (x0 + sw - inset, y0 + sh - inset)),
            'BOTTOM': ((x0 + inset, y0 + inset), (x0 + sw - inset, y0 + inset)),
            'LEFT': ((x0 + inset, y0 + inset), (x0 + inset, y0 + sh - inset)),
            'RIGHT': ((x0 + sw - inset, y0 + inset), (x0 + sw - inset, y0 + sh - inset))}[edge]


def _dimension(lay, a, b, offset, text, vertical):
    """A plain dimension: two extension lines, the dimension line with oblique ticks and the real
    size in mm. Drawn as lines so it needs no dimension style in the host drawing."""
    attribs = {'layer': 'GR-CT-DIM'}
    (ax, ay), (bx, by) = a, b
    if vertical:
        d = ax - offset
        lay.add_line((ax - 1, ay), (d - 2, ay), dxfattribs=attribs)
        lay.add_line((bx - 1, by), (d - 2, by), dxfattribs=attribs)
        lay.add_line((d, ay), (d, by), dxfattribs=attribs)
        for y in (ay, by):
            lay.add_line((d - 1, y - 1), (d + 1, y + 1), dxfattribs=attribs)
        lay.add_text(text, height=2.5, rotation=90, dxfattribs=attribs).set_placement(
            (d - 1, (ay + by) / 2), align=TextEntityAlignment.BOTTOM_CENTER)
    else:
        d = ay - offset
        lay.add_line((ax, ay - 1), (ax, d - 2), dxfattribs=attribs)
        lay.add_line((bx, by - 1), (bx, d - 2), dxfattribs=attribs)
        lay.add_line((ax, d), (bx, d), dxfattribs=attribs)
        for x in (ax, bx):
            lay.add_line((x - 1, d - 1), (x + 1, d + 1), dxfattribs=attribs)
        lay.add_text(text, height=2.5, dxfattribs=attribs).set_placement(
            ((ax + bx) / 2, d + 1), align=TextEntityAlignment.BOTTOM_CENTER)


def _edge_marks(lay, edge: str, works: List[str], x0, y0, sw, sh) -> None:
    """Edge work drawn on the edge itself: a solid band for work taken from a detail, a row of
    small circles for an edge whose finish is still RFI."""
    if any('RFI' in w for w in works):
        (ax, ay), (bx, by) = _edge_segment(edge, x0, y0, sw, sh, 1.5)
        span = max(abs(bx - ax), abs(by - ay))
        cut = min(3.0, span / 4) / span  # keep clear of the corners, where the next edge's mark sits
        ax, ay, bx, by = ax + (bx - ax) * cut, ay + (by - ay) * cut, bx - (bx - ax) * cut, by - (by - ay) * cut
        n = max(2, int(span // 6) + 1)
        for i in range(n):
            f = i / (n - 1)
            lay.add_circle((ax + (bx - ax) * f, ay + (by - ay) * f), 0.6, dxfattribs={'layer': 'GR-CT-EDGE-RFI'})
    else:
        a, b = _edge_segment(edge, x0, y0, sw, sh, 1.0)
        lay.add_lwpolyline([a, b], dxfattribs={'layer': 'GR-CT-EDGE', 'const_width': 1.0})


def _title_band(lay, info: Dict[str, Any], title: str) -> None:
    """The package's sheet data (ISO 7200 fields, drafting_standards.title_block_fields) in a band
    along the bottom of the ticket: drawing number, register sheet number, revision, date, status,
    scale, drawn, checked. Values not given print as '-'."""
    f = dict(title_block_fields(info, lay.name, title, 'NTS'))
    lay.add_line((0, 11), (277, 11), dxfattribs={'layer': 'GR-CT-TEXT'})
    rows = ([f"DWG NO: {f['DRAWING_NUMBER']}", f"SHEET NO: {f['SHEET']}", f"REV: {f['REVISION']}", f"DATE: {f['DATE_OF_ISSUE']}"],
            [f"STATUS: {f['STATUS']}", f"SCALE: {f['SCALE']}", f"DRAWN: {f['CREATED_BY']}", f"CHECKED: {f['CHECKED_BY']}"])
    for y, row in zip((6.5, 1.5), rows):
        x = 0.0
        for text in row:
            lay.add_text(text, height=1.8, dxfattribs={'insert': (x, y), 'layer': 'GR-CT-TEXT'})
            x += max(len(text) * 1.8 * 1.05 + 6, 62)


def annotate_cut_tickets(doc, package, finish: Optional[str] = None, project: Optional[str] = None,
                         revision: Optional[str] = None, issued: Optional[date] = None) -> None:
    """One A4 landscape layout per mark (CT-ST-xx): the stone outline with its real dimensions,
    each edge's work drawn on that edge and written beside it, a legend, the data table with edge
    work in metres, a title strip (project, revision, sheet n / N, date) and the open items.
    Sketch is not to scale; the dimensions are the stone's real sizes in mm."""
    for layer, color in (('GR-CT-STONE', 7), ('GR-CT-TEXT', 7), ('GR-CT-RFI', 6), ('GR-CT-DIM', 7),
                         ('GR-CT-EDGE', 3), ('GR-CT-EDGE-RFI', 6)):
        if layer not in doc.layers:
            doc.layers.add(layer, color=color)
    issued = issued or datetime.now(timezone.utc).date()
    all_tickets = tickets(package, finish)
    info = package.get('sheet_info') or {}
    dq = info.get('style') == 'DQ'
    for sheet_no, t in enumerate(all_tickets, 1):
        lay = doc.layouts.new(f"CT-{t['mark']}")
        lay.page_setup(size=(297, 210), margins=(10, 10, 10, 10))
        txt = lambda s, x, y, h=2.5, layer='GR-CT-TEXT': lay.add_text(s, height=h, dxfattribs={'insert': (x, y), 'layer': layer})
        txt(f"CUT TICKET {t['mark']}", 0, 182, 5)
        txt('DRAFT - NOT FOR CUTTING - SITE SURVEY AND APPROVAL PENDING', 0, 175, 2.5, 'GR-CT-RFI')
        # title strip, top right
        lay.add_lwpolyline([(188, 165), (277, 165), (277, 190), (188, 190)], close=True, dxfattribs={'layer': 'GR-CT-TEXT'})
        strip = [('PROJECT', project or 'RFI - project name not given'),
                 ('REVISION', revision or 'RFI - revision not given'),
                 ('SHEET', f'{sheet_no} / {len(all_tickets)}'), ('DATE', issued.isoformat())]
        for n, (label, value) in enumerate(strip):
            y = 185 - n * 6
            txt(label, 190, y, 1.8)
            txt(value, 212, y, 2.5, 'GR-CT-RFI' if value.startswith('RFI') else 'GR-CT-TEXT')
        if not dq:  # a DQ sheet gets the house title strip instead (house_style_dq.finish_cut_ticket)
            _title_band(lay, info, f"CUT TICKET {t['mark']}")
        # sketch: proportional rectangle inside a 95 x 75 box, real sizes dimensioned
        w, h = t['width_mm'], t['height_mm']
        k = min(95 / w, 75 / h)
        x0, y0 = 40, 66
        sw, sh = w * k, h * k
        lay.add_lwpolyline([(x0, y0), (x0 + sw, y0), (x0 + sw, y0 + sh), (x0, y0 + sh)], close=True,
                           dxfattribs={'layer': 'GR-CT-STONE'})
        txt(f"{w:g} x {h:g} x {t['thickness_mm']:g} mm (NTS)", x0 + 5, y0 + sh / 2, 2.5)
        _dimension(lay, (x0, y0), (x0 + sw, y0), 9, f'{w:g}', vertical=False)
        _dimension(lay, (x0, y0), (x0, y0 + sh), 9, f'{h:g}', vertical=True)
        v0 = t['variants'][0]['edges']
        for e in EDGES:
            _edge_marks(lay, e, v0[e], x0, y0, sw, sh)
        txt('TOP: ' + '; '.join(v0['TOP']), x0, y0 + sh + 3, 1.8)
        txt('BOTTOM: ' + '; '.join(v0['BOTTOM']), x0, y0 - 16, 1.8)
        lay.add_mtext('LEFT: ' + '; '.join(v0['LEFT']), dxfattribs={'insert': (0, y0 + sh), 'width': 26, 'char_height': 1.8,
                                                                     'layer': 'GR-CT-TEXT'})
        lay.add_mtext('RIGHT: ' + '; '.join(v0['RIGHT']), dxfattribs={'insert': (x0 + sw + 3, y0 + sh), 'width': 46,
                                                                       'char_height': 1.8, 'layer': 'GR-CT-TEXT'})
        done_m, open_m = edge_lengths(t)
        rows = [('MATERIAL', t['material']), ('FINISH', t['finish'] or FINISH_RFI),
                ('THICKNESS mm', f"{t['thickness_mm']:g}"), ('W x H mm', f"{w:g} x {h:g}"),
                ('QUANTITY', str(t['quantity'])), ('FACE AREA m2', f"{t['area_m2']:.2f}"),
                ('EDGE VARIANTS', str(len(t['variants']))),
                ('EDGE WORK m', f'{done_m:.2f}'), ('EDGE RFI m', f'{open_m:.2f}')]
        for n, (k_, v) in enumerate(rows):
            txt(k_, 190, 156 - n * 6.5, 1.8)
            red = v == FINISH_RFI or (k_ == 'EDGE RFI m' and open_m > 0)
            vh = 2.5 if len(v) * 2.5 * 1.05 <= 277 - 225 else 1.8  # a long value (the finish RFI) steps down
            txt(v, min(225, 277 - len(v) * vh * 1.05), 156 - n * 6.5, vh, 'GR-CT-RFI' if red else 'GR-CT-TEXT')
        # legend
        ly = 92
        lay.add_lwpolyline([(190, ly + 1), (200, ly + 1)], dxfattribs={'layer': 'GR-CT-TEXT', 'color': 3, 'const_width': 1.0})
        txt('EDGE WORK FROM DETAILS', 203, ly, 1.8)
        for i in range(3):
            lay.add_circle((190 + i * 5, ly - 5), 0.6, dxfattribs={'layer': 'GR-CT-TEXT', 'color': 6})
        txt('NO CONFIRMED FINISH (RFI)', 203, ly - 6, 1.8, 'GR-CT-RFI')
        txt('EDGE m: ALL PIECES OF THIS MARK', 190, ly - 12, 1.8)
        if len(t['variants']) == 1:
            listing = 'PANELS: ' + ', '.join(t['panel_ids'])
        else:  # several edge layouts: the sketch shows variant 1, every variant is listed in full
            listing = '\\P'.join(f"VARIANT {i} x{v['quantity']}: " + ' | '.join(f"{e}: {'; '.join(v['edges'][e])}" for e in EDGES)
                                  + ' - ' + ', '.join(v['panel_ids']) for i, v in enumerate(t['variants'], 1))
            txt('SKETCH SHOWS VARIANT 1', x0, y0 + sh + 9, 1.8, 'GR-CT-RFI')
        listing = 'DETAILS: ' + ', '.join(sorted({d for v in t['variants'] for d in v['details']}) or ['none']) + '\\P' + listing
        lay.add_mtext(listing, dxfattribs={'insert': (0, 45), 'width': 277, 'char_height': 1.8, 'layer': 'GR-CT-TEXT'})
        lay.add_mtext('OPEN ITEMS:\\P' + '\\P'.join(t['open_items'] or ['none']),
                      dxfattribs={'insert': (0, 31), 'width': 277, 'char_height': 2.5, 'layer': 'GR-CT-RFI'})
        if dq:
            from house_style_dq import finish_cut_ticket
            finish_cut_ticket(doc, lay, info, t['mark'])
