"""Slab cutting plan: place stone panels on slabs with guillotine (bridge-saw) cuts.

See SLAB_PLAN_SPEC.md. Millimetres throughout. Panels are never rotated (grain/vein direction
is preserved). Each slab is ripped into horizontal strips, each strip cross-cut into panels:
strips are filled first-fit, tallest panels first. Trim is removed from every slab edge and
the saw kerf separates neighbouring panels and strips. PRELIMINARY: real slabs have defects,
veins and bookmatch rules this does not model.
"""
from __future__ import annotations

from typing import Any, Dict, List

LOW_YIELD_PCT = 60.0


def nest(panels: List[Dict[str, Any]], slab_w: float, slab_h: float, kerf_mm: float, trim_mm: float) -> Dict[str, Any]:
    usable_w, usable_h = slab_w - 2 * trim_mm, slab_h - 2 * trim_mm
    placeable, unplaced = [], []
    for p in panels:
        w, h = float(p['width_mm']), float(p['height_mm'])
        (placeable if 0 < w <= usable_w + 1e-9 and 0 < h <= usable_h + 1e-9 else unplaced).append(
            {'id': p['id'], 'width_mm': w, 'height_mm': h})
    placeable.sort(key=lambda p: (-p['height_mm'], -p['width_mm']))

    slabs: List[Dict[str, Any]] = []  # each: {'strips': [{'y','h','x'}], 'next_y', 'panels'}
    for p in placeable:
        w, h = p['width_mm'], p['height_mm']
        placed = False
        for slab in slabs:
            for strip in slab['strips']:  # an open strip of at least this height with room left
                if h <= strip['h'] + 1e-9 and strip['x'] + w <= usable_w + 1e-9:
                    _put(slab, p, strip['x'], strip['y'], trim_mm)
                    strip['x'] += w + kerf_mm
                    placed = True
                    break
            if placed:
                break
            if slab['next_y'] + h <= usable_h + 1e-9:  # open a new strip on this slab
                strip = {'y': slab['next_y'], 'h': h, 'x': w + kerf_mm}
                slab['strips'].append(strip)
                slab['next_y'] += h + kerf_mm
                _put(slab, p, 0.0, strip['y'], trim_mm)
                placed = True
                break
        if not placed:
            slab = {'strips': [{'y': 0.0, 'h': h, 'x': w + kerf_mm}], 'next_y': h + kerf_mm, 'panels': []}
            _put(slab, p, 0.0, 0.0, trim_mm)
            slabs.append(slab)

    slab_area = slab_w * slab_h / 1e6
    panel_area = sum(p['width_mm'] * p['height_mm'] for s in slabs for p in s['panels']) / 1e6
    order_area = slab_area * len(slabs)
    yield_pct = round(100 * panel_area / order_area, 2) if slabs else None
    warnings = []
    if yield_pct is not None and yield_pct < LOW_YIELD_PCT:
        warnings.append(f'Low slab yield ({yield_pct:.0f}%): the panelizer minimises panel count, not slab '
                        f'yield. Review the panel module or slab size before ordering stone.')
    return {
        'status': 'PRELIMINARY - NOT FOR FABRICATION',
        'method': 'Guillotine strips (rip then cross-cut), first-fit tallest first; no rotation (grain kept).',
        'slab_size_mm': [slab_w, slab_h], 'kerf_mm': kerf_mm, 'edge_trim_mm': trim_mm,
        'slabs_required': len(slabs),
        'slabs': [{'slab': i + 1, 'strips': len(s['strips']), 'panels': s['panels']} for i, s in enumerate(slabs)],
        'unplaced': unplaced,
        'panel_area_m2': round(panel_area, 4), 'stone_order_m2': round(order_area, 4),
        'waste_m2': round(order_area - panel_area, 4), 'yield_pct': yield_pct,
        'warnings': warnings,
        'limitations': ['Slab defects, vein matching and bookmatch sequence are not modelled.',
                        'Offcuts are not reused across walls or zones.'],
    }


def _put(slab, p, x, y, trim):
    slab['panels'].append({'id': p['id'], 'x_mm': round(trim + x, 4), 'y_mm': round(trim + y, 4),
                           'width_mm': p['width_mm'], 'height_mm': p['height_mm']})
