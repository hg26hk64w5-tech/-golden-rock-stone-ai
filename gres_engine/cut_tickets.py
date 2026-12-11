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

from typing import Any, Dict, List, Optional

EDGES = ('TOP', 'BOTTOM', 'LEFT', 'RIGHT')
EDGE_OF_SIDE = {'JAMB_LEFT': 'RIGHT', 'JAMB_RIGHT': 'LEFT', 'HEAD': 'BOTTOM', 'SILL': 'TOP',
                'THRESHOLD': 'TOP', 'BASE': 'TOP', 'WALL_BASE': 'BOTTOM'}
NO_DETAIL = 'NO DETAIL - EDGE FINISH RFI'
FINISH_RFI = 'RFI - surface finish not in the input'


def edge_of(detail: Dict[str, Any]) -> Optional[str]:
    if detail['side'] == 'WALL_CORNER':
        return detail.get('corner_position') if detail.get('corner_position') in ('LEFT', 'RIGHT') else None
    return EDGE_OF_SIDE.get(detail['side'])


def describe(detail: Dict[str, Any]) -> str:
    """The kind of edge work, without which opening it is on: two window heads are the same work.
    Detail ids are kept apart (ticket variant 'details') for traceability."""
    side = detail['side']
    if side == 'WALL_CORNER':
        joint = (detail.get('corner_joint') or 'JOINT RFI').replace('_', ' ')
        text = f"{detail.get('corner_kind', '')} CORNER, {joint}".strip()
    elif side == 'WALL_BASE':
        text = 'WALL BASE / FIRST COURSE'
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
            e = edge_of(d)
            if e is None:
                raise ValueError(f"Cut ticket: cannot place detail side {d['side']} on a stone edge")
            edges[e].append((describe(d), did))
        out[row['panel_id']] = {e: sorted(v) for e, v in edges.items()}
    return out


def tickets(package: Dict[str, Any], finish: Optional[str] = None) -> List[Dict[str, Any]]:
    edges = panel_edges(package)
    out = []
    for t in package['stone_types']:
        variants: Dict[tuple, Dict[str, Any]] = {}
        for pid in t['panel_ids']:
            sig = tuple((e, tuple(sorted({work for work, _ in edges[pid][e]}))) for e in EDGES)
            v = variants.setdefault(sig, dict(edges={e: (list(w) or [NO_DETAIL]) for e, w in sig},
                                              panel_ids=[], details=set()))
            v['panel_ids'].append(pid)
            v['details'].update(did for e in EDGES for _, did in edges[pid][e])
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


def annotate_cut_tickets(doc, package, finish: Optional[str] = None) -> None:
    """One A4 landscape layout per mark (CT-ST-xx): the stone outline with each edge's work
    written on that edge, the data table and the open items. Display sketch is not to scale."""
    for layer, color in (('GR-CT-STONE', 7), ('GR-CT-TEXT', 7), ('GR-CT-RFI', 6)):
        if layer not in doc.layers:
            doc.layers.add(layer, color=color)
    for t in tickets(package, finish):
        lay = doc.layouts.new(f"CT-{t['mark']}")
        lay.page_setup(size=(297, 210), margins=(10, 10, 10, 10))
        txt = lambda s, x, y, h=2.5, layer='GR-CT-TEXT': lay.add_text(s, height=h, dxfattribs={'insert': (x, y), 'layer': layer})
        txt(f"CUT TICKET {t['mark']}", 0, 182, 6)
        txt('DRAFT - NOT FOR CUTTING - SITE SURVEY AND APPROVAL PENDING', 0, 175, 3, 'GR-CT-RFI')
        # sketch: proportional rectangle inside a 100 x 80 box, edges labelled outside it
        w, h = t['width_mm'], t['height_mm']
        k = min(100 / w, 80 / h)
        x0, y0 = 30, 60
        sw, sh = w * k, h * k
        lay.add_lwpolyline([(x0, y0), (x0 + sw, y0), (x0 + sw, y0 + sh), (x0, y0 + sh)], close=True,
                           dxfattribs={'layer': 'GR-CT-STONE'})
        txt(f"{w:g} x {h:g} x {t['thickness_mm']:g} mm (NTS)", x0, y0 + sh / 2, 2.5)
        v0 = t['variants'][0]['edges']
        txt('TOP: ' + '; '.join(v0['TOP']), x0, y0 + sh + 3, 2)
        txt('BOTTOM: ' + '; '.join(v0['BOTTOM']), x0, y0 - 5, 2)
        lay.add_mtext('LEFT: ' + '; '.join(v0['LEFT']), dxfattribs={'insert': (0, y0 + sh), 'width': 28, 'char_height': 2,
                                                                     'layer': 'GR-CT-TEXT'})
        lay.add_mtext('RIGHT: ' + '; '.join(v0['RIGHT']), dxfattribs={'insert': (x0 + sw + 3, y0 + sh), 'width': 50,
                                                                       'char_height': 2, 'layer': 'GR-CT-TEXT'})
        rows = [('MATERIAL', t['material']), ('FINISH', t['finish'] or FINISH_RFI),
                ('THICKNESS mm', f"{t['thickness_mm']:g}"), ('W x H mm', f"{w:g} x {h:g}"),
                ('QUANTITY', str(t['quantity'])), ('FACE AREA m2', f"{t['area_m2']:.2f}"),
                ('EDGE VARIANTS', str(len(t['variants'])))]
        for n, (k_, v) in enumerate(rows):
            txt(k_, 190, 160 - n * 7)
            txt(v, 225, 160 - n * 7, 2.5, 'GR-CT-RFI' if v == FINISH_RFI else 'GR-CT-TEXT')
        if len(t['variants']) == 1:
            listing = 'PANELS: ' + ', '.join(t['panel_ids'])
        else:  # several edge layouts: the sketch shows variant 1, every variant is listed in full
            listing = '\\P'.join(f"VARIANT {i} x{v['quantity']}: " + ' | '.join(f"{e}: {'; '.join(v['edges'][e])}" for e in EDGES)
                                  + ' - ' + ', '.join(v['panel_ids']) for i, v in enumerate(t['variants'], 1))
            txt('SKETCH SHOWS VARIANT 1', x0, y0 + sh + 9, 2, 'GR-CT-RFI')
        listing = 'DETAILS: ' + ', '.join(sorted({d for v in t['variants'] for d in v['details']}) or ['none']) + '\\P' + listing
        lay.add_mtext(listing, dxfattribs={'insert': (0, 45), 'width': 277, 'char_height': 2, 'layer': 'GR-CT-TEXT'})
        lay.add_mtext('OPEN ITEMS:\\P' + '\\P'.join(t['open_items'] or ['none']),
                      dxfattribs={'insert': (0, 25), 'width': 277, 'char_height': 2.2, 'layer': 'GR-CT-RFI'})
