"""Engine input from parts read off an approved shop drawing (reference_import.extract_parts):
one wall per PART, elevation P<n>, its size and openings as drawn, its panels passed through as
explicit verified panels with the drawing sheet as their source. Parts whose drawn area does not
agree with their stated area (status RFI_REQUIRED) are left out and listed, never guessed.

Only what the source shows is carried: no levels, no section data (cavity, channel sizes ...);
the engine raises those as RFIs / blockers. Material, thickness and fixing system come from the
project profile.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent


def _datum(value, source: str, unit: str = 'mm') -> dict:
    return dict(value=value, unit=unit, verified=True, source=source)


def part_elevation(part: str) -> str:
    m = re.search(r'(\d+)', part)
    if not m:
        raise ValueError(f'part name without a number: {part!r}')
    return f'P{int(m.group(1))}'


def build_payload(parts_doc: dict, profile: dict, *, material_code: str, thickness_mm: float,
                  fixing_system: str = 'U_CHANNEL', approval_id: str = 'DRAFT') -> Tuple[dict, List[dict]]:
    """Returns (raw payload, excluded parts with the reason)."""
    walls, excluded = [], []
    for part in parts_doc['parts']:
        if part.get('status') == 'RFI_REQUIRED':
            excluded.append(dict(part=part['part'], reason=f"drawn area differs from stated area by {part.get('difference_pct')} %"))
            continue
        w, h = part['size_mm']
        elev = part_elevation(part['part'])
        src = f"{part.get('source') or 'approved shop drawing'} ({part['part']})"
        panels = [dict(id=p['id'], bbox_mm=p['bbox_mm'], **{k: p[k] for k in ('top_strip', 'strip', 'poly_mm') if p.get(k)})
                  for p in part['panels']]
        openings = [dict(id=f'{elev}-O{i}', kind='WINDOW', x=o['x'], y=o['y'], width=o['width'], height=o['height'])
                    for i, o in enumerate(part.get('openings') or [], 1)]
        walls.append(dict(id=f'W{elev}', name=part['part'], elevation=elev, width=w, height=h,
                          material_code=material_code, stone_thickness_mm=thickness_mm, fixing_system=fixing_system,
                          stated_area_m2=part.get('stated_area_m2'), source_sheet=part.get('sheet'),
                          openings=openings, panels=dict(value=panels, verified=True, source=src),
                          dim_rows=part.get('dim_rows') or []))
    # explicit walls keep their own panels; one common module (the widest stone drawn) for the adapter
    module = max((round(x['bbox_mm'][2] - x['bbox_mm'][0]) for w in walls for x in w['panels']['value']), default=None)
    for w in walls:
        w['preferred_panel_width_mm'] = module
    raw = dict(id=profile.get('project_no') or profile['project_code'], name=profile.get('project_name') or profile['project_code'],
               revision='DRAFT', approval_id=approval_id, levels=[], walls=walls)
    from project_profiles import apply_profile
    return apply_profile(raw, profile), excluded


def main(project: str) -> Dict[str, object]:
    from project_profiles import load_profile
    profile = load_profile(project)
    parts = json.loads((ROOT / 'projects' / f'{project}_parts_from_reference.json').read_text())
    mat = (profile.get('materials') or [{}])[0]
    t = mat.get('thickness_mm') or re.search(r'(\d+(?:\.\d+)?)\s*MM\b', mat.get('description') or '')
    if t is None:
        raise ValueError(f'{project}: stone thickness not stated in the profile material')
    raw, excluded = build_payload(parts, profile, material_code=mat['code'], thickness_mm=float(t if isinstance(t, (int, float)) else t.group(1)))
    out = ROOT / 'projects' / f'{project}_payload_DRAFT.json'
    out.write_text(json.dumps(dict(raw, excluded_parts=excluded), indent=1))
    return dict(path=str(out), walls=len(raw['walls']), excluded=excluded)


if __name__ == '__main__':
    import sys
    print(main(sys.argv[1]))
