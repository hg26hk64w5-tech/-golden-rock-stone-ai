"""Fabrication / ordering schedules as one Excel workbook (PRELIMINARY - NOT FOR ORDERING).

Sheets: Summary, Stones by mark, Stone list, Edge work, Fixings, Slabs to order, Profile cuts, RFIs, then one
cut ticket sheet per stone mark ("CT ST-01", ...: size, thickness, finish, quantity, work on each edge).
Stones by mark writes panel IDs as ranges (A-P021~A-P024); Edge work totals each kind of edge work in
linear metres from the stones' face sizes; Fixings gives each item's size / spec when the input does.

Built only from data the wall planner (cladding.plan) or the GRES engine
(project_details.compile_package) already produced. Nothing is inferred here: a value the
input does not give is written as 'RFI' and listed on the RFIs sheet, never filled with a
typical value. Every sheet opens with the NOT FOR ORDERING banner until the package is approved.
Millimetres for sizes, m2 for areas.
"""
from __future__ import annotations

import io
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from cladding import PlanRequest
from profile_cutting import ProfileCuttingRequest, plan_cuts

_ENGINE_DIR = str(Path(__file__).resolve().parent / 'gres_engine')
if _ENGINE_DIR not in sys.path:
    sys.path.insert(0, _ENGINE_DIR)
from cut_tickets import EDGES, FINISH_RFI, tickets as gres_tickets  # noqa: E402

BANNER = 'PRELIMINARY - NOT FOR ORDERING - site survey and approval pending'
RFI = 'RFI'
XLSX_MEDIA_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
SHEETS = ('Summary', 'Stones by mark', 'Stone list', 'Edge work', 'Fixings', 'Slabs to order', 'Profile cuts', 'RFIs')


class FixingSpecs(BaseModel):
    """Size / spec of each fixing item, as written on the approved fixing design. Never assumed:
    an item left out is RFI on the Fixings sheet."""
    model_config = ConfigDict(extra='forbid')
    stone_fixing: Optional[str] = Field(default=None, min_length=1, max_length=80)
    u_channel: Optional[str] = Field(default=None, min_length=1, max_length=80)
    large_bracket: Optional[str] = Field(default=None, min_length=1, max_length=80)
    small_bracket: Optional[str] = Field(default=None, min_length=1, max_length=80)
    anchor: Optional[str] = Field(default=None, min_length=1, max_length=80)


SPEC_NAMES = {'stone_fixing': 'stone fixings', 'u_channel': 'U-channels', 'large_bracket': 'large brackets',
              'small_bracket': 'small reverse brackets', 'anchor': 'anchors'}


class ScheduleExportRequest(BaseModel):
    """Body of POST /api/cladding/export-xlsx: the same plan request the DXF export takes."""
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    plan: PlanRequest
    # Surface finish for the cut tickets (e.g. as written in the approved sample); never assumed.
    surface_finish: Optional[str] = Field(default=None, min_length=1, max_length=80)
    # Profile pieces at their real lengths with the stock bar lengths and kerf; never assumed.
    profile_cutting: Optional[ProfileCuttingRequest] = None
    # Size / spec of each fixing item from the approved fixing design; never assumed.
    fixing_specs: Optional[FixingSpecs] = None


# --- numbering --------------------------------------------------------------------------------
def assign_marks(stones: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One mark per distinct (material, thickness, size, edge work), most frequent first; sizes
    rounded to 0.1 mm. Same rule as gres_engine/project_details._stone_types, so a plan and a
    GRES package number stones the same way. Sets stone['mark'] and returns the mark rows."""
    groups: Dict[tuple, List[Dict[str, Any]]] = {}
    for s in stones:
        key = (str(s['material']), s['thickness_mm'], round(s['width_mm'], 1), round(s['height_mm'], 1),
               tuple(s['edge_work'] or ()))
        groups.setdefault(key, []).append(s)
    order = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0][0], -kv[0][2] * kv[0][3],
                                                    kv[0][2], kv[0][3], kv[0][4]))
    digits = max(2, len(str(len(order))))
    marks = []
    for i, (key, members) in enumerate(order, 1):
        mark = f'ST-{i:0{digits}d}'
        for s in members:
            s['mark'] = mark
        marks.append(dict(mark=mark, material=key[0], thickness_mm=key[1], width_mm=key[2], height_mm=key[3],
                          edge_work=members[0]['edge_work'], quantity=len(members),
                          area_m2=round(sum(s['area_m2'] for s in members), 4),
                          panel_ids=[s['panel_id'] for s in members]))
    return marks


_ID = re.compile(r'^(.*?)(\d+)$')


def _id_key(pid: str):
    m = _ID.match(pid)
    return (m.group(1), int(m.group(2)), len(m.group(2)), '') if m else (pid, -1, 0, pid)


def _natural(pid: str):
    return [(0, int(c), '') if c.isdigit() else (1, 0, c) for c in re.findall(r'\d+|\D+', pid)]


def _same_padding(a, b) -> bool:
    """A021 and A022 share padding, so do A9 and A10; A9 and A010 do not."""
    a_digits, b_digits = a[2], b[2]
    return a_digits == b_digits or (len(str(a[1])) == a_digits and len(str(b[1])) == b_digits)


def compact_ids(ids: List[str]) -> str:
    """Panel IDs as ranges: runs of 2 or more consecutive numbers with the same prefix and padding
    become 'A-P021~A-P024'; others stay listed. Natural order. expand_ids reverses it."""
    out: List[str] = []
    run: List[str] = []

    def flush():
        if len(run) >= 2:
            out.append(f'{run[0]}~{run[-1]}')
        else:
            out.extend(run)
        run.clear()

    prev = None
    for pid in sorted(dict.fromkeys(ids), key=_natural):
        key = _id_key(pid)
        if run and not (key[1] >= 0 and prev[1] >= 0 and key[0] == prev[0] and key[1] == prev[1] + 1
                        and _same_padding(prev, key)):
            flush()
        run.append(pid)
        prev = key
    flush()
    return ', '.join(out)


def expand_ids(text: str) -> List[str]:
    """All panel IDs written by compact_ids, in the same order."""
    out: List[str] = []
    for part in filter(None, (p.strip() for p in (text or '').split(','))):
        if '~' not in part:
            out.append(part)
            continue
        first, last = part.split('~', 1)
        a, b = _ID.match(first), _ID.match(last)
        width = len(a.group(2))
        out += [f'{a.group(1)}{n:0{width}d}' for n in range(int(a.group(2)), int(b.group(2)) + 1)]
    return out


# --- sources ----------------------------------------------------------------------------------
def _rfi(rfis: List[dict], field: str, message: str, source: str = 'schedule export') -> None:
    rfis.append({'id': f'XLS-{len(rfis) + 1:03d}', 'field': field, 'message': message, 'source': source})


PLANNER_EDGE = 'RFI - the planner gives no edge work'


def _plan_tickets(marks: List[dict], finish: Optional[str]) -> List[dict]:
    out = []
    for t in marks:
        items = ['Edge work per edge is not produced by the wall planner.']
        if not finish:
            items.insert(0, 'Surface finish is not in the input.')
        out.append(dict(mark=t['mark'], material=t['material'], finish=finish, thickness_mm=t['thickness_mm'],
                        width_mm=t['width_mm'], height_mm=t['height_mm'], quantity=t['quantity'],
                        area_m2=t['area_m2'], panel_ids=list(t['panel_ids']),
                        variants=[dict(edges={e: [PLANNER_EDGE] for e in EDGES}, panel_ids=list(t['panel_ids']),
                                       quantity=t['quantity'])],
                        open_items=items, status='DRAFT - NOT FOR CUTTING'))
    return out


def _profile_cuts(cuts: Optional[ProfileCuttingRequest], fixings: List[dict], rfis: List[dict]) -> Optional[dict]:
    """Nest the given profile pieces onto stock bars; bars to buy go on the Fixings sheet."""
    if cuts is None:
        return None
    result = plan_cuts(cuts)
    for p in result['profiles']:
        counts: Dict[float, int] = {}
        for b in p['bars']:
            counts[b['stock_mm']] = counts.get(b['stock_mm'], 0) + 1
        for length, n in sorted(counts.items()):
            fixings.append({'item': f"{p['profile']} bars {length:g} mm", 'quantity': n, 'unit': 'nr',
                            'spec': f"{p['profile']}, {length:g} mm stock (as given)",
                            'basis': 'Profile cuts sheet: cut list given with the request, nested on the stock lengths given.'})
    for r in result['rfis']:
        _rfi(rfis, r['field'], r['message'], 'profile cutting')
    return result


def schedule_from_plan(request: PlanRequest, result: Dict[str, Any], finish: Optional[str] = None,
                       profile_cuts: Optional[ProfileCuttingRequest] = None,
                       fixing_specs: Optional[FixingSpecs] = None) -> Dict[str, Any]:
    """Schedule from one wall-planner result (cladding.plan)."""
    rfis: List[dict] = []
    m = request.material
    material = m.name if m and m.name.strip() else None
    if material is None:
        _rfi(rfis, 'material', 'Material name is not in the plan input.')
    stones = [dict(panel_id=p['id'], wall_id=request.zone, material=material or RFI,
                   thickness_mm=p['thickness_mm'], width_mm=p['width_mm'], height_mm=p['height_mm'],
                   area_m2=round(p['width_mm'] * p['height_mm'] / 1e6, 4), edge_work=None, detail_ids=[])
              for p in result['cutting_list']['items']]
    marks = assign_marks(stones)
    if stones:
        _rfi(rfis, 'edge_work', 'The wall planner does not produce edge work per stone; confirm edge work '
                                'from the approved details before cutting.')
    fixings = _plan_fixings(request, result, len(stones), rfis, fixing_specs or FixingSpecs())
    slabs = _plan_slabs(result, rfis)
    cuts = _profile_cuts(profile_cuts, fixings, rfis)
    for r in result['rfis']:
        rfis.append({'id': r['id'], 'field': r['field'], 'message': r['message'], 'source': 'wall planner'})
    if stones and not finish:
        _rfi(rfis, 'surface_finish', 'Give the stone surface finish for the cut tickets.')
    return dict(source='Wall planner (cladding plan)', project=request.zone, revision=None,
                status=result['status'], stones=stones, marks=marks, fixings=fixings, slabs=slabs, rfis=rfis,
                tickets=_plan_tickets(marks, finish), profile_cuts=cuts)


def _plan_fixings(request: PlanRequest, result: Dict[str, Any], stone_count: int, rfis: List[dict],
                  specs: FixingSpecs) -> List[dict]:
    rows = _plan_fixing_rows(request, result, stone_count, rfis)
    missing = []
    for r in rows:
        key = r.pop('spec_key', None)
        given = getattr(specs, key) if key else None
        r['spec'] = given or RFI
        if key and not given and SPEC_NAMES[key] not in missing:
            missing.append(SPEC_NAMES[key])
    if missing:
        _rfi(rfis, 'fixing_specs', 'Give the size / spec of the ' + ', '.join(missing) +
             ' from the approved fixing design (section, diameter x length, grade); none is assumed.')
    return rows


def _plan_fixing_rows(request: PlanRequest, result: Dict[str, Any], stone_count: int, rfis: List[dict]) -> List[dict]:
    rows: List[dict] = []
    fixing = result['fixing_details']
    per_piece, kind = fixing.get('stone_fixings_per_piece'), fixing.get('stone_fixing_type')
    if stone_count and per_piece is not None and kind is not None:
        rows.append(dict(item=f'Stone fixing: {kind}', quantity=per_piece * stone_count, unit='pcs',
                         basis=f'{per_piece} per stone x {stone_count} stones (input)', spec_key='stone_fixing'))
    elif stone_count:
        rows.append(dict(item='Stone fixings', quantity=RFI, unit='pcs',
                         basis='Stone fixing type and count per stone are not in the input', spec_key='stone_fixing'))
        _rfi(rfis, 'stone_fixings', 'Select the stone fixing type and the number per stone.')
    q = result['quantity_takeoff'].get('bracket_count')
    if request.system == 'U' and q:
        rows += [
            dict(item='U-Channel pieces', quantity=q['u_channel_pieces'], unit='pcs', basis='u_channel_count (input)',
                 spec_key='u_channel'),
            dict(item='U-Channel length to order', quantity=RFI, unit='m',
                 basis='Channel lengths and stock length are not confirmed for this project', spec_key='u_channel'),
            dict(item='Large brackets 100x100', quantity=q['large_brackets'], unit='pcs',
                 basis='Planner rule: 4 per U-Channel', spec_key='large_bracket'),
            dict(item='Small reverse brackets 50x100', quantity=q['small_reverse_brackets'], unit='pcs',
                 basis='Planner rule: 4 per U-Channel', spec_key='small_bracket'),
            dict(item='Fischer anchors + epoxy injection', quantity=q['fischer_anchors'], unit='pcs',
                 basis='Planner rule: 4 per bracket', spec_key='anchor'),
        ]
        _rfi(rfis, 'u_channel_length', 'Give each channel run length and the stock length supplied; '
                                       'the channel length to order is not taken from a fixed piece length.')
    elif request.system == 'U':
        rows.append(dict(item='U-Channel pieces', quantity=RFI, unit='pcs', basis='u_channel_count is not in the input',
                         spec_key='u_channel'))
    elif request.system:
        rows.append(dict(item=f'{request.system} brackets', quantity=RFI, unit='pcs',
                         basis='Bracket quantity and arrangement are not confirmed'))
    else:
        rows.append(dict(item='Fixing system', quantity=RFI, unit='', basis='Installation system is not selected'))
    return rows


def _plan_slabs(result: Dict[str, Any], rfis: List[dict]) -> Optional[dict]:
    sp = result.get('slab_plan')
    if not sp:
        _rfi(rfis, 'slab_plan', 'No slab plan: panels, slab size, kerf and edge trim must all be confirmed first.')
        return None
    if sp['unplaced']:
        _rfi(rfis, 'slab_plan.unplaced', f"{len(sp['unplaced'])} stone(s) do not fit the trimmed slab.")
    return dict(slab_size_mm=sp['slab_size_mm'], kerf_mm=sp['kerf_mm'], edge_trim_mm=sp['edge_trim_mm'],
                slabs_required=sp['slabs_required'], panel_area_m2=sp['panel_area_m2'],
                stone_order_m2=sp['stone_order_m2'], waste_m2=sp['waste_m2'], yield_pct=sp['yield_pct'],
                slabs=[dict(slab=s['slab'], panel_ids=[p['id'] for p in s['panels']]) for s in sp['slabs']],
                unplaced=[u['id'] for u in sp['unplaced']], warnings=list(sp['warnings']))


def schedule_from_gres(package: Dict[str, Any], project: str, revision: str) -> Dict[str, Any]:
    """Schedule from a GRES detail package (project_details.compile_package). Marks are the
    engine's own (the same ST-xx shown on the elevations and SN sheets)."""
    rfis: List[dict] = []
    stones = [dict(panel_id=r['panel_id'], wall_id=r['wall_id'], mark=r.get('mark'), material=r['material'],
                   thickness_mm=r['thickness_mm'], width_mm=r['width_mm'], height_mm=r['height_mm'],
                   area_m2=round(r['area_m2'], 4), edge_work=list(r.get('edge_work') or []),
                   detail_ids=list(r.get('detail_ids') or []))
              for r in package['panels']]
    marks = [dict(mark=t['mark'], material=t['material'], thickness_mm=t['thickness_mm'], width_mm=t['width_mm'],
                  height_mm=t['height_mm'], edge_work=list(t['edge_work']), quantity=t['quantity'],
                  area_m2=round(t['area_m2'], 4), panel_ids=list(t['panel_ids']))
             for t in package['stone_types']]
    fixings = [dict(item='Fixings (channels, brackets, anchors)', quantity=RFI, unit='', spec=RFI,
                    basis='This GRES package has no fixing layout or quantities yet')]
    _rfi(rfis, 'fixings', 'Fixing layout and quantities are not part of this GRES package yet.')
    _rfi(rfis, 'slab_plan', 'Slab sizes are not in the GRES submission, so no slab order is produced.')
    if stones:
        _rfi(rfis, 'surface_finish', 'Surface finish is not in the GRES submission; cut tickets show it as RFI.')
    for d in package['details']:
        for f in d['missing']:
            rfis.append({'id': d['id'], 'field': f, 'message': f"{d['side']} detail on wall {d['wall_id']} "
                         f"({d['opening_id']}): {f} is missing or in conflict.", 'source': 'GRES details'})
    return dict(source='GRES engine', project=project, revision=revision, status='DRAFT_NOT_FOR_ORDERING',
                stones=stones, marks=marks, fixings=fixings, slabs=None, rfis=rfis, tickets=gres_tickets(package))


# --- workbook ---------------------------------------------------------------------------------
def _sheet(wb, title: str, headers: List[str], widths: Optional[List[int]] = None):
    from openpyxl.styles import Font
    ws = wb.create_sheet(title)
    ws['A1'] = BANNER
    ws['A1'].font = Font(bold=True, color='C00000')
    ws.append([])
    ws.append(headers)
    for cell in ws[3]:
        cell.font = Font(bold=True)
    ws.freeze_panes = 'A4'
    for i, w in enumerate(widths or [], 1):
        ws.column_dimensions[ws.cell(row=3, column=i).column_letter].width = w
    return ws


def _edges(edge_work) -> str:
    if edge_work is None:
        return RFI
    return ', '.join(edge_work) or 'FACE ONLY'


def workbook_bytes(schedule: Dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    wb.remove(wb.active)

    ws = _sheet(wb, 'Summary', ['Item', 'Value'], [34, 60])
    stones, marks = schedule['stones'], schedule['marks']
    for row in [('Source', schedule['source']), ('Project / zone', schedule['project']),
                ('Revision', schedule['revision'] or RFI), ('Source status', schedule['status']),
                ('Stones', len(stones)), ('Stone marks', len(marks)),
                ('Stone face area m2', round(sum(s['area_m2'] for s in stones), 4)),
                ('Slabs to order', schedule['slabs']['slabs_required'] if schedule['slabs'] else RFI),
                ('Open RFIs', len(schedule['rfis'])),
                ('Note', 'Values written as RFI are not in the input and are never assumed. '
                         'Face sizes only: returns, copings and waste are not included.')]:
        ws.append(list(row))

    ws = _sheet(wb, 'Stones by mark', ['Mark', 'Material', 'Thickness mm', 'Width mm', 'Height mm', 'Edge work',
                                       'Quantity', 'Area m2', 'Panel IDs'], [10, 16, 13, 11, 11, 30, 10, 10, 60])
    for t in marks:
        ws.append([t['mark'], t['material'], t['thickness_mm'], t['width_mm'], t['height_mm'], _edges(t['edge_work']),
                   t['quantity'], t['area_m2'], compact_ids(t['panel_ids'])])
    if marks:
        ws.append(['TOTAL', None, None, None, None, None, sum(t['quantity'] for t in marks),
                   round(sum(t['area_m2'] for t in marks), 4), None])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)

    ws = _sheet(wb, 'Stone list', ['Panel ID', 'Wall / zone', 'Mark', 'Material', 'Thickness mm', 'Width mm',
                                   'Height mm', 'Area m2', 'Edge work', 'Detail IDs'],
                [10, 12, 9, 16, 13, 11, 11, 10, 30, 40])
    for s in stones:
        ws.append([s['panel_id'], s['wall_id'], s['mark'], s['material'], s['thickness_mm'], s['width_mm'],
                   s['height_mm'], s['area_m2'], _edges(s['edge_work']), ', '.join(s['detail_ids'])])

    _edge_work_sheet(wb, schedule.get('tickets', []))

    ws = _sheet(wb, 'Fixings', ['Item', 'Quantity', 'Unit', 'Size / spec', 'Basis'], [36, 10, 6, 30, 70])
    for f in schedule['fixings']:
        ws.append([f['item'], f['quantity'], f['unit'], f.get('spec', RFI), f['basis']])

    ws = _sheet(wb, 'Slabs to order', ['Item', 'Value'], [26, 70])
    sl = schedule['slabs']
    if sl is None:
        ws.append(['Slabs required', RFI])
        ws.append(['Reason', 'No slab plan for this package; see the RFIs sheet.'])
    else:
        for row in [('Slab size mm (W x H)', f"{sl['slab_size_mm'][0]:g} x {sl['slab_size_mm'][1]:g}"),
                    ('Saw kerf mm', sl['kerf_mm']), ('Edge trim mm', sl['edge_trim_mm']),
                    ('Slabs required', sl['slabs_required']), ('Stone area m2', sl['panel_area_m2']),
                    ('Slab area to order m2', sl['stone_order_m2']), ('Waste m2', sl['waste_m2']),
                    ('Yield %', sl['yield_pct']),
                    ('Not placed', ', '.join(sl['unplaced']) or 'none'),
                    ('Limits', 'Slab defects, vein matching and bookmatch are not modelled.')]:
            ws.append(list(row))
        for w in sl['warnings']:
            ws.append(['Warning', w])
        ws.append([])
        ws.append(['Slab', 'Panel IDs cut from it'])
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
        for s in sl['slabs']:
            ws.append([s['slab'], ', '.join(s['panel_ids'])])

    _profile_sheet(wb, schedule.get('profile_cuts'))

    ws = _sheet(wb, 'RFIs', ['ID', 'Field', 'Question', 'Source'], [16, 34, 90, 18])
    for r in schedule['rfis']:
        ws.append([r['id'], r['field'], r['message'], r['source']])

    for t in schedule.get('tickets', []):
        _ticket_sheet(wb, t)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def edge_work_totals(tickets: List[Dict[str, Any]]) -> List[dict]:
    """Linear metres per kind of edge work: TOP and BOTTOM edges are the stone's width, LEFT and
    RIGHT its height, times the pieces of that edge variant. Work still marked RFI keeps RFI status."""
    totals: Dict[str, dict] = {}
    for t in tickets:
        for v in t['variants']:
            for edge in EDGES:
                length = t['width_mm'] if edge in ('TOP', 'BOTTOM') else t['height_mm']
                for work in v['edges'][edge]:
                    row = totals.setdefault(work, dict(work=work, edges=0, mm=0.0, marks=[]))
                    row['edges'] += v['quantity']
                    row['mm'] += length * v['quantity']
                    if t['mark'] not in row['marks']:
                        row['marks'].append(t['mark'])
    out = []
    for row in sorted(totals.values(), key=lambda r: ('RFI' in r['work'], -r['mm'], r['work'])):
        out.append(dict(work=row['work'], edges=row['edges'], linear_m=round(row['mm'] / 1000, 3),
                        status=RFI if 'RFI' in row['work'] else 'From details', marks=row['marks']))
    return out


def _edge_work_sheet(wb, tickets: List[Dict[str, Any]]) -> None:
    from openpyxl.styles import Font
    ws = _sheet(wb, 'Edge work', ['Edge work', 'Edges', 'Linear m', 'Status', 'Marks'], [40, 8, 10, 14, 50])
    rows = edge_work_totals(tickets)
    for r in rows:
        ws.append([r['work'], r['edges'], r['linear_m'], r['status'], ', '.join(r['marks'])])
    if rows:
        ws.append(['TOTAL', sum(r['edges'] for r in rows), round(sum(r['linear_m'] for r in rows), 3), None, None])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
        ws.append([])
        ws.append(['Lengths are face edge lengths (width for top and bottom, height for left and right). '
                   'Edges with RFI status have no confirmed finish yet; do not price or machine them until answered.'])


def _ticket_sheet(wb, t: Dict[str, Any]) -> None:
    from openpyxl.styles import Alignment, Font
    ws = _sheet(wb, f"CT {t['mark']}", ['Cut ticket', t['mark']], [22, 36, 36, 36, 36, 50])
    ws['A1'] = 'DRAFT - NOT FOR CUTTING - ' + BANNER
    for row in [('Material', t['material']), ('Surface finish', t['finish'] or FINISH_RFI),
                ('Thickness mm', t['thickness_mm']), ('Width mm', t['width_mm']), ('Height mm', t['height_mm']),
                ('Quantity', t['quantity']), ('Face area m2', round(t['area_m2'], 4)),
                ('Edge variants', len(t['variants']))]:
        ws.append(list(row))
    ws.append([])
    ws.append(['Variant / qty', 'TOP edge', 'BOTTOM edge', 'LEFT edge', 'RIGHT edge', 'Panels'])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    for i, v in enumerate(t['variants'], 1):
        ws.append([f"{i} / x{v['quantity']}"] + ['\n'.join(v['edges'][e]) for e in EDGES] + [', '.join(v['panel_ids'])])
        for cell in ws[ws.max_row]:
            cell.alignment = Alignment(wrap_text=True, vertical='top')
    ws.append([])
    ws.append(['Open items'])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    for item in t['open_items'] or ['none']:
        ws.append([None, item])
    ws.append([None, 'Edges are as seen on the stone face (elevation view). Sizes are face sizes.'])


def _profile_sheet(wb, cuts: Optional[Dict[str, Any]]) -> None:
    from openpyxl.styles import Font
    ws = _sheet(wb, 'Profile cuts', ['Profile', 'Bar', 'Stock mm', 'Cuts (piece IDs)', 'Cut lengths mm',
                                     'Net mm', 'Offcut mm'], [22, 8, 10, 40, 40, 10, 10])
    if cuts is None:
        ws.append(['No profile cut list was given with this export, so no bars are planned. Channel lengths '
                   'come from the fixing layout; send them with the stock lengths and saw kerf.'])
        return
    for p in cuts['profiles']:
        if not p['bars']:
            ws.append([p['profile'], RFI, RFI, f"{p['pieces']} pieces, {p['net_mm']:g} mm net: stock length or kerf missing"])
        for b in p['bars']:
            ws.append([p['profile'], b['bar'], b['stock_mm'], ', '.join(c['id'] for c in b['cuts']),
                       ' + '.join(f"{c['length_mm']:g}" for c in b['cuts']), b['net_mm'], b['offcut_mm']])
        for u in p['unplaced']:
            ws.append([p['profile'], RFI, None, u['id'], f"{u['length_mm']:g}", None, None])
    ws.append([])
    ws.append(['Profile', 'Bars', 'Minimum possible', 'Bought mm', 'Net mm', 'Waste mm', 'Waste %'])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    for p in cuts['profiles']:
        ws.append([p['profile']] + [RFI if p[k] is None else p[k] for k in
                                    ('bar_count', 'bar_count_min', 'purchased_mm', 'net_mm', 'waste_mm', 'waste_pct')])
    ws.append([])
    ws.append([f"Saw kerf mm: {RFI if cuts['kerf_mm'] is None else format(cuts['kerf_mm'], 'g')}. One kerf between "
               'cuts, factory ends taken as square. Longest piece first, then each bar moved to the shortest '
               'stock length that holds it. Splices are never planned.'])
