"""Per-project drawing data: the company on the title block, client, location, project number,
sheet group, material legend and approved fixing components (gres_engine/projects/<code>.json).
A material may state its density as a datum {value, unit 'kg/m3', verified, source} (the
supplier's test data); it is carried to each wall of that material as stone_density_kg_m3 and
used for weights only when verified and sourced (facade_rules._density). No default density.

apply_profile() fills these into a GRES project payload without overwriting anything the payload
already states; approved fixing components go to every wall that uses the profile's system.
The payload must then be approved as usual (its digest changes)."""
from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path
from typing import Any, Dict

PROFILE_DIR = Path(__file__).with_name('projects')
TOP_LEVEL = ('owner', 'owner_details', 'client', 'location', 'project_no', 'sheet_group', 'materials', 'drawing_style')


def load_profile(code: str) -> Dict[str, Any]:
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', code or ''):
        raise ValueError('profile code must be letters, digits, _ or -')
    path = PROFILE_DIR / f'{code}.json'
    if not path.is_file():
        raise FileNotFoundError(f'no project profile {code}')
    with open(path, encoding='utf-8') as f:
        p = json.load(f)
    errors = validate_profile(p)
    if errors:
        raise ValueError('invalid project profile: ' + '; '.join(errors))
    return p


def validate_profile(p: Dict[str, Any]) -> list:
    errors = []
    ascii_ok = lambda s: isinstance(s, str) and s.strip() and all(32 <= ord(c) <= 126 and c not in '\\{}' for c in s)
    for k in ('owner', 'client', 'location', 'project_no'):
        if k in p and p[k] is not None and not ascii_ok(p[k]):
            errors.append(f'{k} must be plain English/ASCII text (CAD labels)')
    for m in p.get('materials', []):
        if not ascii_ok(m.get('code')) or (m.get('description') is not None and not ascii_ok(m['description'])):
            errors.append(f'material {m.get("code")}: code / description must be plain ASCII text')
        d = m.get('density_kg_m3')
        if d is not None:
            v = d.get('value') if isinstance(d, dict) else None
            if (not isinstance(d, dict) or d.get('unit') != 'kg/m3' or isinstance(v, bool) or not isinstance(v, (int, float))
                    or not math.isfinite(v) or v <= 0 or (d.get('source') not in (None, '') and not ascii_ok(d['source']))):
                errors.append(f'material {m.get("code")}: density_kg_m3 needs a positive value, unit kg/m3 and a plain ASCII source')
    sb = p.get('substrate')
    if sb is not None and (sb.get('verified') is not True or not ascii_ok(sb.get('value')) or not ascii_ok(sb.get('source'))
                           or (sb.get('anchor_rule') is not None and not ascii_ok(sb['anchor_rule']))):
        errors.append('substrate needs verified: true, a source and plain ASCII value / anchor_rule')
    fc = p.get('fixing_components')
    if fc is not None:
        if fc.get('verified') is not True or not ascii_ok(fc.get('source')) or not fc.get('value') or not all(ascii_ok(x) for x in fc['value']):
            errors.append('fixing_components needs verified: true, a source and plain ASCII component names')
    return errors


def apply_profile(raw: Dict[str, Any], profile: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(raw)
    for k in TOP_LEVEL:
        if k in profile and profile[k] is not None and k not in out:
            out[k] = copy.deepcopy(profile[k])
    sb = profile.get('substrate')
    if sb:   # project-wide substrate (e.g. mixed concrete / block): walls that state their own keep it
        for w in out.get('walls', []):
            w.setdefault('substrate', sb['value'])
        if sb.get('anchor_rule') and 'anchor_rule' not in out:
            out['anchor_rule'] = sb['anchor_rule']
    dens = {m.get('code'): m['density_kg_m3'] for m in profile.get('materials') or [] if isinstance(m.get('density_kg_m3'), dict)}
    for w in out.get('walls', []):   # walls that state their own density keep it
        if w.get('material_code') in dens:
            w.setdefault('stone_density_kg_m3', copy.deepcopy(dens[w['material_code']]))
    fc = profile.get('fixing_components')
    if fc:
        datum = dict(value=list(fc['value']), verified=True, source=fc['source'])
        for w in out.get('walls', []):
            if w.get('fixing_system') == fc.get('system'):
                inst = w.setdefault('installation', {})
                inst.setdefault('fixing_components', datum)
    return out
