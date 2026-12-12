"""Engine input from parts read off an approved shop drawing (reference_import.extract_parts):
one wall per PART, elevation P<n>, its size and openings as drawn, its panels passed through as
explicit verified panels with the drawing sheet as their source. Parts whose drawn area does not
agree with their stated area (status RFI_REQUIRED) are left out and listed, never guessed.

Only what the source shows is carried: no levels and, unless given, no section data (cavity,
channel sizes ...); the engine raises those as RFIs / blockers. Material, thickness and fixing
system come from the project profile.

Section data per part (optional): build_payload(..., sections={"PART 1": {...}}) keyed by the part
name exactly as in parts_doc (not by elevation, not by a 'section' key inside the part). Each value
may hold only the wall keys the engine already reads for details (SECTION_KEYS): installation
(cavity / channel datums), details (wall_details entries: COPING, TYPICAL_HORIZONTAL_SECTION, ...),
base, crown, typical_sections, edge_fixing, corners, junctions, fire_stops, movement_joints. They
are copied onto that part's wall unchanged (installation keys merged beside the profile's fixing
components) and validated by the engine: an unverified or missing datum stays as given and the
detail becomes an RFI; nothing is filled in. A name not in parts_doc, an unknown key or a value
that is not an object is a ValueError. Section data for a part left out (area RFI) is not used and
its excluded entry says so (section_data_not_used).
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
# wall keys the engine reads for section / wall details (project_details, wall_details)
SECTION_KEYS = ('installation', 'details', 'base', 'crown', 'typical_sections', 'edge_fixing',
                'corners', 'junctions', 'fire_stops', 'movement_joints')


def _datum(value, source: str, unit: str = 'mm') -> dict:
    return dict(value=value, unit=unit, verified=True, source=source)


def part_elevation(part: str) -> str:
    m = re.search(r'(\d+)', part)
    if not m:
        raise ValueError(f'part name without a number: {part!r}')
    return f'P{int(m.group(1))}'


def _check_sections(parts_doc: dict, sections: Optional[dict]) -> dict:
    if sections is None:
        return {}
    if not isinstance(sections, dict):
        raise ValueError('sections must map a part name to its section data')
    names = {p['part'] for p in parts_doc['parts']}
    for name, sec in sections.items():
        if name not in names:
            raise ValueError(f'sections: no part named {name!r} in the parts document')
        if not isinstance(sec, dict):
            raise ValueError(f'sections[{name!r}] must be an object')
        unknown = sorted(set(sec) - set(SECTION_KEYS))
        if unknown:
            raise ValueError(f'sections[{name!r}]: unknown keys {unknown}; allowed {list(SECTION_KEYS)}')
        if 'installation' in sec and not isinstance(sec['installation'], dict):
            raise ValueError(f'sections[{name!r}].installation must be an object')
    return sections


def build_payload(parts_doc: dict, profile: dict, *, material_code: str, thickness_mm: float,
                  fixing_system: str = 'U_CHANNEL', approval_id: str = 'DRAFT',
                  sections: Optional[dict] = None) -> Tuple[dict, List[dict]]:
    """Returns (raw payload, excluded parts with the reason). sections: see the module docstring."""
    sections = _check_sections(parts_doc, sections)
    walls, excluded = [], []
    for part in parts_doc['parts']:
        if part.get('status') == 'RFI_REQUIRED':
            excluded.append(dict(part=part['part'], reason=f"drawn area differs from stated area by {part.get('difference_pct')} %"))
            if part['part'] in sections:
                excluded[-1]['section_data_not_used'] = True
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
        walls[-1].update(copy.deepcopy(sections.get(part['part'], {})))   # as given, never completed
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
