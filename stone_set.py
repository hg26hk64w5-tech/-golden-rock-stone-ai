"""One neutral list of stones for the fabrication tools (holes, CNC DXF, labels, revision diff).

Each stone is a dict in millimetres with the stone's position on its wall elevation:
    panel_id, wall_id, mark, material, x_mm, y_mm, width_mm, height_mm, thickness_mm, edge_work
x/y are the stone's lower-left corner seen from the front (elevation view), wall origin = 0,0.

Marks follow the GRES numbering rule (gres_engine/project_details._stone_types): one mark per
distinct material, thickness, size (0.1 mm) and edge work, most frequent first. The same rule
is used here by calling that function, so a plan and a GRES package number stones alike.
Nothing is inferred: a value the source does not give stays None.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

_ENGINE_DIR = Path(__file__).resolve().parent / 'gres_engine'
if str(_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(_ENGINE_DIR))

from project_details import _stone_types  # noqa: E402  (see sys.path bootstrap above)


def stones_from_plan(request, result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Stones of one wall-planner result (cladding.plan). The planner does not produce edge
    work per stone, so edge_work is None (unknown) and every stone of one size shares a mark."""
    m = request.material
    material = m.name.strip() if m and m.name and m.name.strip() else None
    stones = [dict(panel_id=p['id'], wall_id=request.zone, mark=None, material=material,
                   x_mm=float(p['x_mm']), y_mm=float(p['y_mm']), width_mm=float(p['width_mm']),
                   height_mm=float(p['height_mm']), thickness_mm=float(p['thickness_mm']), edge_work=None)
              for p in result['cutting_list']['items']]
    assign_marks(stones)
    return stones


def assign_marks(stones: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Set stone['mark'] with the GRES rule and return the mark rows (mark, quantity, panel_ids)."""
    rows = [dict(panel_id=s['panel_id'], material=s['material'] or '', thickness_mm=s['thickness_mm'],
                 width_mm=s['width_mm'], height_mm=s['height_mm'], edge_work=list(s['edge_work'] or []),
                 area_m2=s['width_mm'] * s['height_mm'] / 1e6) for s in stones]
    types = _stone_types(rows)
    by_id = {r['panel_id']: r['mark'] for r in rows}
    for s in stones:
        s['mark'] = by_id[s['panel_id']]
    return [dict(mark=t['mark'], quantity=t['quantity'], panel_ids=t['panel_ids'], width_mm=t['width_mm'],
                 height_mm=t['height_mm'], thickness_mm=t['thickness_mm']) for t in types]
