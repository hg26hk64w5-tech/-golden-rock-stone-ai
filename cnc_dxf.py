"""Clean DXF per stone part for CNC / CAM import (PRELIMINARY - NOT FOR FABRICATION).

What EasySTONE and Alphacam take in is a plain 2D outline with holes; this file writes exactly
that and nothing else, so the CAM program does the machining. No toolpaths are produced here.

One part = one stone mark with one hole pattern (stones of one mark whose holes differ become
ST-xx-V2, -V3 ...). Each part is one DXF (R2000, millimetres) with fixed layer names:

    GR_CNC_OUTLINE                      closed polyline, the stone's face outline
    GR_CNC_DRILL_BACK_D<dia>_Z<depth>    circle per back-face hole, true diameter
    GR_CNC_EDGE_PIN_<TOP|BOTTOM>_D<dia>_Z<depth>_B<from back>
                                        line along each edge-pin drill axis: from the hole
                                        entry on the edge, depth_mm into the stone
    GR_REF_TEXT                         notes only (mark, size, quantity, view); not machined

The layer name carries the tool data (diameter, depth), so a CAM layer-to-operation map can be
set once. `view` must be stated: 'back' = stone face down on the bed (x mirrored),
'front' = face up. Edge work (chamfers, rebates, grooves) is not in the wall plan and is not
drawn: confirm it from the approved details.
"""
from __future__ import annotations

import csv
import io
import zipfile
from typing import Any, Dict, List, Optional

import ezdxf

OUTLINE = 'GR_CNC_OUTLINE'
TEXT = 'GR_REF_TEXT'
STATUS = 'PRELIMINARY - NOT FOR FABRICATION'


def _fmt(v: float) -> str:
    return f'{v:.2f}'.rstrip('0').rstrip('.')


def _signature(stone: Dict[str, Any]) -> tuple:
    return tuple((h['face'], h['x_mm'], h['y_mm'], h['diameter_mm'], h['depth_mm'], h.get('from_back_mm'))
                 for h in stone['holes'])


def cnc_parts(layout: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Group the stones of a hole layout into CNC parts (mark + identical holes)."""
    groups: Dict[tuple, Dict[str, Any]] = {}
    variants: Dict[str, int] = {}
    for s in layout['stones']:
        mark = s['mark'] or s['panel_id']
        key = (mark, s['width_mm'], s['height_mm'], s['thickness_mm'], _signature(s))
        if key not in groups:
            variants[mark] = variants.get(mark, 0) + 1
            name = mark if variants[mark] == 1 else f'{mark}-V{variants[mark]}'
            groups[key] = dict(name=name, mark=mark, width_mm=s['width_mm'], height_mm=s['height_mm'],
                               thickness_mm=s['thickness_mm'], material=s.get('material'), holes=s['holes'],
                               holes_withheld=not s['holes'], quantity=0, panel_ids=[])
        groups[key]['quantity'] += 1
        groups[key]['panel_ids'].append(s['panel_id'])
    return list(groups.values())


def _layer(doc, name: str, color: int) -> None:
    if name not in doc.layers:
        doc.layers.add(name, color=color)


def part_dxf(part: Dict[str, Any], view: Optional[str]) -> str:
    if view not in ('back', 'front'):
        raise ValueError("view must be 'back' (stone face down) or 'front' (face up)")
    w, h = part['width_mm'], part['height_mm']
    doc = ezdxf.new('R2000', setup=False)
    doc.units = ezdxf.units.MM
    doc.header['$MEASUREMENT'] = 1
    msp = doc.modelspace()
    _layer(doc, OUTLINE, 7)
    _layer(doc, TEXT, 8)
    msp.add_lwpolyline([(0, 0), (w, 0), (w, h), (0, h)], close=True, dxfattribs={'layer': OUTLINE})
    for hole in part['holes']:
        x = hole['x_back_view_mm'] if view == 'back' else hole['x_mm']
        y, d, z = hole['y_mm'], hole['diameter_mm'], hole['depth_mm']
        if hole['face'] == 'BACK':
            name = f'GR_CNC_DRILL_BACK_D{_fmt(d)}_Z{_fmt(z)}'
            _layer(doc, name, 1)
            msp.add_circle((x, y), d / 2, dxfattribs={'layer': name})
        else:
            edge = 'BOTTOM' if hole['face'] == 'BOTTOM_EDGE' else 'TOP'
            name = f'GR_CNC_EDGE_PIN_{edge}_D{_fmt(d)}_Z{_fmt(z)}_B{_fmt(hole["from_back_mm"])}'
            _layer(doc, name, 3)
            end_y = y + z if edge == 'BOTTOM' else y - z
            msp.add_line((x, y), (x, end_y), dxfattribs={'layer': name})
    th = max(min(w, h) / 25, 5)
    notes = [f"{part['name']}  QTY {part['quantity']}  {_fmt(w)} x {_fmt(h)} x {_fmt(part['thickness_mm'])} mm",
             f"VIEW FROM {view.upper()} ({'stone face down' if view == 'back' else 'stone face up'})",
             STATUS]
    if part['holes_withheld']:
        notes.append('HOLES WITHHELD - RFI open: see README / RFIs')
    for i, line in enumerate(notes):
        msp.add_text(line, height=th, dxfattribs={'layer': TEXT}).set_placement((0, -th * 2 * (i + 1)))
    out = io.StringIO()
    doc.write(out)
    return out.getvalue()


def _file_name(part: Dict[str, Any], view: str) -> str:
    name = (f"{part['name']}_x{part['quantity']}_{_fmt(part['width_mm'])}x{_fmt(part['height_mm'])}"
            f"x{_fmt(part['thickness_mm'])}_{view.upper()}")
    if part['holes_withheld']:
        name += '_NO-HOLES-RFI'
    return name.replace('/', '-') + '.dxf'


def parts_zip(layout: Dict[str, Any], view: Optional[str]) -> bytes:
    """ZIP: one DXF per part, index.csv (part, quantity, panel ids), README.txt (layers, RFIs)."""
    if view not in ('back', 'front'):
        raise ValueError("view must be 'back' (stone face down) or 'front' (face up)")
    parts = cnc_parts(layout)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        index = io.StringIO()
        writer = csv.writer(index, lineterminator='\n')
        writer.writerow(['file', 'part', 'mark', 'quantity', 'width_mm', 'height_mm', 'thickness_mm', 'holes',
                         'holes_withheld', 'panel_ids'])
        for part in parts:
            name = _file_name(part, view)
            z.writestr(name, part_dxf(part, view))
            writer.writerow([name, part['name'], part['mark'], part['quantity'], part['width_mm'], part['height_mm'],
                             part['thickness_mm'], len(part['holes']), part['holes_withheld'], ' '.join(part['panel_ids'])])
        z.writestr('index.csv', index.getvalue())
        readme = [f'Golden Rock CNC parts - {STATUS}', '',
                  f"View: {view.upper()} ({'stone face down, x mirrored' if view == 'back' else 'stone face up'}).",
                  'Units: millimetres. Origin: stone lower-left corner in the chosen view.', '',
                  'Layers:',
                  f'  {OUTLINE}: stone face outline (closed polyline).',
                  '  GR_CNC_DRILL_BACK_D<dia>_Z<depth>: back-face holes (circles, true size).',
                  '  GR_CNC_EDGE_PIN_<TOP|BOTTOM>_D<dia>_Z<depth>_B<from back>: edge-pin drill axes.',
                  f'  {TEXT}: notes only, do not machine.', '',
                  'Not drawn: edge work (chamfers, rebates, grooves). Confirm from the approved details.', '']
        rfis = layout.get('rfis') or []
        readme.append(f'Open RFIs: {len(rfis)}')
        readme += [f"  {r['id']} {r['field']}: {r['message']}" for r in rfis]
        z.writestr('README.txt', '\n'.join(readme) + '\n')
    return buf.getvalue()
