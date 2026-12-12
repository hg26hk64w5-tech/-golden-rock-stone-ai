"""Coping runs (roof parapet and pool coping): the run layout of horizontal coping stones.

Input (raw['copings'], DQ projects only): a list of coping sets
    {id, kind, name, material_code, runs: [{id, length_mm}], coping_width_mm, thickness_mm,
     max_piece_length_mm, joint_mm, piece_layout}
where id / run id are short ASCII ids and every other value is a datum
{value, unit, verified: true, source}. Lengths are in mm (unit 'mm').
    kind          PARAPET | POOL
    piece_layout  EQUAL          equal pieces per run (the fewest that keep each piece <= max)
                  FULL_THEN_CUT  full pieces of max length from the run start, one cut piece at the end

A set with a missing, unverified or invalid value is RFI_REQUIRED with a question naming the
field: nothing of it is laid out or drawn, it is listed as RFI - WITHHELD. Joints are only between
pieces of a run; run ends (abutments, corners, mitres) are not modelled and nothing is assumed
for them. The section detail of a coping is wall_details.draw_coping (kind 'COPING').

Marks: one mark (CG-nn) per identical piece: kind, material, width, length, thickness.
RM: run metres = the verified run lengths (stone + joints); stone metres per mark = qty x length.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Dict, List, Optional, Tuple

KINDS = ('PARAPET', 'POOL')
LAYOUTS = ('EQUAL', 'FULL_THEN_CUT')
LENGTH_FIELDS = ('coping_width_mm', 'thickness_mm', 'max_piece_length_mm', 'joint_mm')
TEXT_FIELDS = ('kind', 'name', 'material_code', 'piece_layout')
ID_RE = re.compile(r'[A-Za-z0-9-]{1,12}')
MARK_PREFIX = 'CG'
EPS = 1e-6


def _ascii_label(s) -> bool:
    return (isinstance(s, str) and bool(s.strip()) and len(s) <= 60
            and all(32 <= ord(c) <= 126 and c not in '\\{}' for c in s))


def _num(v) -> bool:
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)


def _datum(obj: dict, key: str, label: str, questions: List[str]):
    """The value of a verified, sourced datum, or None with a question naming the field."""
    dt = obj.get(key) if isinstance(obj, dict) else None
    if not isinstance(dt, dict) or 'value' not in dt or dt.get('value') is None:
        questions.append(f'{label}: {key} is missing - give its value, unit and source')
        return None
    if dt.get('verified') is not True or not isinstance(dt.get('source'), str) or not dt['source'].strip():
        questions.append(f'{label}: {key} is not verified - confirm its value with a source')
        return None
    return dt


def _length(obj: dict, key: str, label: str, questions: List[str], allow_zero: bool = False) -> Optional[float]:
    dt = _datum(obj, key, label, questions)
    if dt is None:
        return None
    v = dt['value']
    if dt.get('unit') != 'mm':
        questions.append(f'{label}: {key} must be given in mm')
        return None
    if not _num(v) or v < 0 or (v == 0 and not allow_zero):
        questions.append(f'{label}: {key} must be a {"non-negative" if allow_zero else "positive"} finite number of mm')
        return None
    return float(v)


def layout_run(length_mm: float, max_piece_mm: float, joint_mm: float, mode: str) -> List[dict]:
    """Pieces along one run, from its start: [{start_mm, end_mm, length_mm}], joints between pieces."""
    for v in (length_mm, max_piece_mm):
        if not _num(v) or v <= 0:
            raise ValueError('run length and max piece length must be positive numbers of mm')
    if not _num(joint_mm) or joint_mm < 0 or joint_mm >= max_piece_mm:
        raise ValueError('joint must be a non-negative number of mm smaller than the max piece length')
    if mode == 'EQUAL':
        n = max(1, math.ceil((length_mm + joint_mm) / (max_piece_mm + joint_mm) - EPS))
        piece = (length_mm - (n - 1) * joint_mm) / n
        if piece <= 0:
            raise ValueError(f'run of {length_mm:g} mm too short for its joints')
        lengths = [piece] * n
    elif mode == 'FULL_THEN_CUT':
        k = math.floor((length_mm + joint_mm) / (max_piece_mm + joint_mm) + EPS)
        used = k * max_piece_mm + max(k - 1, 0) * joint_mm
        lengths = [max_piece_mm] * k
        if length_mm - used > EPS:
            cut = length_mm - used - (joint_mm if k else 0)
            if cut <= EPS:
                raise ValueError(f'run of {length_mm:g} mm leaves {length_mm - used:g} mm after {k} full pieces, '
                                 f'not more than one joint: no cut piece possible')
            lengths.append(cut)
    else:
        raise ValueError(f'piece layout must be one of {LAYOUTS}')
    out, x = [], 0.0
    for L in lengths:
        out.append(dict(start_mm=x, end_mm=x + L, length_mm=L))
        x += L + joint_mm
    return out


def _validate(s, index: int, seen: set) -> Tuple[dict, List[str]]:
    q: List[str] = []
    sid = s.get('id') if isinstance(s, dict) else None
    if not isinstance(sid, str) or not ID_RE.fullmatch(sid) or sid in seen:
        label = f'Coping set #{index}'
        q.append(f'{label}: id must be a unique short ASCII id (letters, digits, -)')
        sid = f'#{index}'
    else:
        label = f'Coping set {sid}'
    seen.add(sid)
    if not isinstance(s, dict):
        return dict(id=sid), q + [f'{label}: must be an object with the coping set fields']
    spec = dict(id=sid)
    for key in TEXT_FIELDS:
        dt = _datum(s, key, label, q)
        if dt is None:
            continue
        v = dt['value']
        if key == 'kind' and v not in KINDS:
            q.append(f'{label}: kind must be one of {", ".join(KINDS)}')
        elif key == 'piece_layout' and v not in LAYOUTS:
            q.append(f'{label}: piece_layout must be one of {", ".join(LAYOUTS)}')
        elif not _ascii_label(v) or (key == 'material_code' and not ID_RE.fullmatch(v)):
            q.append(f'{label}: {key} must be plain ASCII text')
        else:
            spec[key] = v
    for key in LENGTH_FIELDS:
        v = _length(s, key, label, q, allow_zero=key == 'joint_mm')
        if v is not None:
            spec[key] = v
    if 'joint_mm' in spec and 'max_piece_length_mm' in spec and spec['joint_mm'] >= spec['max_piece_length_mm']:
        q.append(f'{label}: joint_mm must be smaller than max_piece_length_mm')
    runs = s.get('runs')
    if not isinstance(runs, list) or not runs:
        q.append(f'{label}: runs is missing - give each run with its id and verified length_mm')
        runs = []
    rid_seen, spec['runs'] = set(), []
    for k, r in enumerate(runs, 1):
        rid = r.get('id') if isinstance(r, dict) else None
        if not isinstance(rid, str) or not ID_RE.fullmatch(rid) or rid in rid_seen:
            q.append(f'{label}: run #{k} id must be a unique short ASCII id (letters, digits, -)')
            continue
        rid_seen.add(rid)
        L = _length(r, 'length_mm', f'{label} run {rid}', q)
        if L is not None:
            spec['runs'].append(dict(id=rid, length_mm=L))
    if not q:
        for r in spec['runs']:
            try:
                r['pieces'] = layout_run(r['length_mm'], spec['max_piece_length_mm'], spec['joint_mm'], spec['piece_layout'])
            except ValueError as e:
                q.append(f'{label} run {r["id"]}: {e}')
    return spec, q


def build(copings) -> Dict[str, object]:
    """Validate every set, lay out the runs of the complete ones, mark identical pieces."""
    if not isinstance(copings, list):
        raise ValueError('copings must be a list of coping sets')
    sets, seen = [], set()
    for i, s in enumerate(copings, 1):
        spec, q = _validate(s, i, seen)
        if q:
            sets.append(dict(id=spec['id'], name=spec.get('name'), kind=spec.get('kind'), status='RFI_REQUIRED',
                             questions=q, runs=[], run_rm=None))
            continue
        nj = sum(len(r['pieces']) - 1 for r in spec['runs'])
        stone = sum(p['length_mm'] for r in spec['runs'] for p in r['pieces'])
        run_rm = sum(r['length_mm'] for r in spec['runs']) / 1000
        sets.append(dict(spec, status='READY', questions=[], run_rm=run_rm, stone_m=stone / 1000,
                         joints=nj, joints_m=nj * spec['joint_mm'] / 1000,
                         pieces=sum(len(r['pieces']) for r in spec['runs']),
                         shortest_piece_mm=min(p['length_mm'] for r in spec['runs'] for p in r['pieces'])))
    # marks: identical pieces (kind, material, width, length, thickness) share one mark
    from video_knowledge.course import assign_marks
    pieces = [dict(p, id=f"{s['id']}/{r['id']}/{n}", set=s['id'], kind=s['kind'], material=s['material_code'],
                   w=round(s['coping_width_mm'], 1), L=round(p['length_mm'], 1), t=round(s['thickness_mm'], 1))
              for s in sets if s['status'] == 'READY' for r in s['runs'] for n, p in enumerate(r['pieces'])]
    order = sorted(pieces, key=lambda p: (p['kind'], p['material'], p['w'], p['t'], -p['L']))
    marked = {p['id']: p['mark'] for p in assign_marks(order, ['kind', 'material', 'w', 'L', 't'], MARK_PREFIX)}
    rows: Dict[str, dict] = {}
    for s in sets:
        for r in s['runs']:
            for n, p in enumerate(r['pieces']):
                m = p['mark'] = marked[f"{s['id']}/{r['id']}/{n}"]
                row = rows.setdefault(m, dict(mark=m, kind=s['kind'], material_code=s['material_code'],
                                              width_mm=s['coping_width_mm'], length_mm=round(p['length_mm'], 1),
                                              thickness_mm=s['thickness_mm'], qty=0, rm=0.0, sets=Counter()))
                row['qty'] += 1
                row['rm'] += p['length_mm'] / 1000
                row['sets'][s['id']] += 1
    schedule = sorted((dict(r, sets=dict(r['sets'])) for r in rows.values()), key=lambda r: int(r['mark'].split('-')[1]))
    withheld = [dict(id=s['id'], name=s['name'], questions=s['questions']) for s in sets if s['status'] != 'READY']
    return dict(sets=sets, schedule=schedule, withheld=withheld)


def set_schedule(pkg: dict, set_id: str) -> List[dict]:
    """The schedule rows of one set: its qty and stone metres of each mark it uses."""
    out = []
    for r in pkg['schedule']:
        n = r['sets'].get(set_id)
        if n:
            out.append(dict(r, qty=n, rm=n * r['length_mm'] / 1000))
    return out


def quantities(pkg: dict) -> List[dict]:
    """QT rows: run metres per set (None for a withheld set), plus a TOTAL of the ready sets."""
    out = []
    for s in pkg['sets']:
        ready = s['status'] == 'READY'
        out.append(dict(set=s['id'], kind=s.get('kind'), material_code=s.get('material_code') if ready else None,
                        width_mm=s.get('coping_width_mm') if ready else None, thickness_mm=s.get('thickness_mm') if ready else None,
                        runs=len(s['runs']) if ready else None, pieces=s.get('pieces') if ready else None,
                        rm=s['run_rm'] if ready else None, status='DRAWN' if ready else 'RFI - WITHHELD'))
    ready = [r for r in out if r['rm'] is not None]
    out.append(dict(set='TOTAL', kind=None, material_code=None, width_mm=None, thickness_mm=None,
                    runs=sum(r['runs'] for r in ready), pieces=sum(r['pieces'] for r in ready),
                    rm=sum(r['rm'] for r in ready), status='-'))
    return out
