"""Synthetic parts in the shape reference_import.extract_parts returns, for tests and samples
(not a real project): PART 1 and PART 2 are plain stone grids whose drawn area agrees with the
stated area; PART 3's stated area does not agree, so it is an RFI and is never drawn."""
from __future__ import annotations

from typing import Dict, List


def _chain(axis: str, line_mm: float, datums: List[float]) -> dict:
    spans = [[a, b] for a, b in zip(datums, datums[1:])]
    return dict(axis=axis, line_mm=line_mm, datums_mm=list(datums), spans_mm=spans,
                values_cm=[round((b - a) / 10, 2) for a, b in spans])


def _part(name: str, sheet: str, xs: List[float], ys: List[float], stated_m2: float) -> dict:
    n = name.split()[-1]
    panels = [dict(id=f'PART{n}-{k:03d}', bbox_mm=[xs[i], ys[j], xs[i + 1], ys[j + 1]], top_strip=False, strip=False)
              for k, (i, j) in enumerate(((i, j) for j in range(len(ys) - 1) for i in range(len(xs) - 1)), 1)]
    drawn = round(sum((p['bbox_mm'][2] - p['bbox_mm'][0]) * (p['bbox_mm'][3] - p['bbox_mm'][1]) for p in panels) / 1e6, 3)
    diff = round((drawn - stated_m2) / stated_m2 * 100, 2)
    ok = abs(diff) <= 2
    return dict(sheet=sheet, part=name, stated_area_m2=stated_m2, drawn_area_m2=drawn, difference_pct=diff,
                status='UNVERIFIED_REFERENCE' if ok else 'RFI_REQUIRED',
                missing=[] if ok else [f'AREA_MISMATCH: drawn {drawn:.2f} m2 vs stated {stated_m2} m2'],
                size_mm=[xs[-1], ys[-1]], openings=[], panels=panels,
                dim_rows=[_chain('x', ys[-1] + 400, xs), _chain('y', -400, ys)],
                dims_on_panel_edges_pct=100.0, source=f'SAMPLE DRAWING sheet {sheet}')


def sample_parts() -> Dict[str, object]:
    return dict(status='DRAFT_FROM_REFERENCE_NOT_APPROVED', parts=[
        _part('PART 1', '1-1', [0, 1000, 2000, 3000], [0, 500, 1000, 1500, 2000], 6.0),
        _part('PART 2', '1-2', [0, 1200, 2400], [0, 500, 1000, 1500], 3.6),
        _part('PART 3', '1-3', [0, 1000, 2000], [0, 500, 1000], 2.5),
    ])
