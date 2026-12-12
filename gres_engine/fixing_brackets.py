"""Brackets and anchors that hold the U-channels to the structure, on the DQ fixing layout sheets
(FL-nn) and in the quantities (QT-01).

Input (DQ projects only; ignored for every other drawing style):
    raw['fixing_brackets']     the set for every U-channel wall of the project
    wall['fixing_brackets']    the set for one wall; it replaces the project set for that wall
                               as a whole (no field is merged from the project set)
A set is {bracket_type, anchor_type, max_spacing_mm, end_distance_mm, anchors_per_bracket}, each a
datum {value, unit, verified: true, source}:
    bracket_type, anchor_type   plain ASCII text, as named in the approved submittal
    max_spacing_mm              > 0, unit 'mm': the largest centre-to-centre spacing along a channel
    end_distance_mm             >= 0, unit 'mm': first / last bracket from the channel ends
    anchors_per_bracket         a whole number >= 1

Nothing here is a design value: no type, spacing, end distance or anchor count is ever assumed. A
wall without a set, or whose set has a missing, unverified or invalid value, is RFI_REQUIRED with a
question naming the field: no bracket is drawn or counted for it, the FL sheet carries an RFI line
and the coordination register an RFI (coordination['fixing_rfis']).

Layout method (a calculation from the given values only): on each channel as drawn on the FL sheet
(y0 to y1, its overhangs included) the first and the last bracket sit end_distance_mm from the
channel ends; the length between them is split into the fewest equal gaps not longer than
max_spacing_mm. Brackets per channel = gaps + 1; anchors = brackets x anchors_per_bracket. A
channel not longer than 2 x end_distance_mm cannot take a first and a last bracket: it is flagged
and the wall's count is withheld (RFI), nothing is placed on it. Whether bracket positions must also
follow the substrate (slab edges, columns, block courses) is not modelled: that stays with the
approved submittal / engineer.
"""
from __future__ import annotations

import math
from typing import List, Optional, Tuple

TEXT_FIELDS = ('bracket_type', 'anchor_type')
LENGTH_FIELDS = ('max_spacing_mm', 'end_distance_mm')
COUNT_FIELDS = ('anchors_per_bracket',)
FIELDS = TEXT_FIELDS + LENGTH_FIELDS + COUNT_FIELDS
SUBJECT = 'BRACKETS / ANCHORS'
LINE_NOT_GIVEN = f'{SUBJECT}: RFI - TYPE AND SPACING NOT GIVEN'
LINE_NOT_VERIFIED = f'{SUBJECT}: RFI - DATA MISSING OR NOT VERIFIED, SEE RFI REGISTER'
EPS = 1e-6


def _ascii_label(s) -> bool:
    return (isinstance(s, str) and bool(s.strip()) and len(s) <= 60
            and all(32 <= ord(c) <= 126 and c not in '\\{}' for c in s))


def _num(v) -> bool:
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)


def layout_channel(length_mm: float, end_distance_mm: float, max_spacing_mm: float) -> List[float]:
    """Bracket positions along one channel, measured from its start (see the module's layout method)."""
    if not _num(max_spacing_mm) or max_spacing_mm <= 0:
        raise ValueError('max spacing must be a positive number of mm')
    if not _num(end_distance_mm) or end_distance_mm < 0:
        raise ValueError('end distance must be a non-negative number of mm')
    if not _num(length_mm):
        raise ValueError('channel length must be a number of mm')
    span = length_mm - 2 * end_distance_mm
    if span <= EPS:
        raise ValueError(f'channel of {length_mm:g} mm is not longer than 2 x end distance ({2 * end_distance_mm:g} mm)')
    gaps = max(1, math.ceil(span / max_spacing_mm - EPS))
    step = span / gaps
    return [end_distance_mm + i * step for i in range(gaps + 1)]


def _datum(obj: dict, key: str, label: str, q: List[str]):
    dt = obj.get(key)
    if not isinstance(dt, dict) or dt.get('value') is None:
        q.append(f'{label}: fixing_brackets.{key} is missing - give its value, unit and source')
        return None
    if dt.get('verified') is not True or not isinstance(dt.get('source'), str) or not dt['source'].strip():
        q.append(f'{label}: fixing_brackets.{key} is not verified - confirm its value with a source')
        return None
    return dt


def read_set(s, label: str) -> Tuple[Optional[dict], List[str]]:
    """(spec, []) for a complete verified set, else (None, questions naming each field)."""
    if s is None:
        return None, [f'{label}: bracket type, anchor type and bracket spacing along the U-channels are not given - '
                      'give bracket_type, anchor_type, max_spacing_mm, end_distance_mm and anchors_per_bracket '
                      'from the approved submittal or the engineer\'s layout']
    if not isinstance(s, dict):
        return None, [f'{label}: fixing_brackets must be an object with the fields {", ".join(FIELDS)}']
    q: List[str] = []
    spec = {}
    for key in FIELDS:
        dt = _datum(s, key, label, q)
        if dt is None:
            continue
        v = dt['value']
        if key in TEXT_FIELDS:
            if not _ascii_label(v):
                q.append(f'{label}: fixing_brackets.{key} must be plain ASCII text (up to 60 characters)')
                continue
            spec[key] = ' '.join(v.split()).upper()
        elif key in LENGTH_FIELDS:
            if dt.get('unit') != 'mm':
                q.append(f'{label}: fixing_brackets.{key} must be given in mm')
                continue
            if not _num(v) or v < 0 or (v == 0 and key == 'max_spacing_mm'):
                q.append(f'{label}: fixing_brackets.{key} must be a {"positive" if key == "max_spacing_mm" else "non-negative"} finite number of mm')
                continue
            spec[key] = float(v)
        else:
            if not _num(v) or v < 1 or v != int(v):
                q.append(f'{label}: fixing_brackets.{key} must be a whole number of at least 1')
                continue
            spec[key] = int(v)
    return (None, q) if q else (spec, [])


def wall_brackets(s, channels: List[dict], label: str) -> dict:
    """Brackets on the channels of one wall (channels as fixing_layout.layout returns them)."""
    spec, q = read_set(s, label)
    out = dict(status='RFI_REQUIRED', spec=spec, questions=q, positions=[], short_channels=[],
               brackets=None, anchors=None, sheet_line=LINE_NOT_GIVEN if s is None else LINE_NOT_VERIFIED)
    if spec is None:
        return out
    positions, short = [], []
    for c in channels:
        try:
            ys = layout_channel(c['y1'] - c['y0'], spec['end_distance_mm'], spec['max_spacing_mm'])
        except ValueError:
            short.append(dict(x=c['x'], y0=c['y0'], y1=c['y1']))
            continue
        positions += [dict(x=c['x'], y=c['y0'] + y) for y in ys]
    out['positions'] = positions
    if short:
        e2 = 2 * spec['end_distance_mm']
        out['short_channels'] = short
        xs = ', '.join(f"{c['x']:g}" for c in short[:8]) + (' ...' if len(short) > 8 else '')
        out['questions'] = [f'{label}: {len(short)} channel(s) not longer than 2 x end_distance_mm ({e2:g} mm), at '
                            f'{xs} mm from the part edge - '
                            'how are these channels fixed (bracket positions or a different end distance)?']
        out['sheet_line'] = (f'{SUBJECT}: RFI - {len(short)} CHANNEL(S) NOT LONGER THAN 2 x END DISTANCE '
                             f'({e2 / 10:g} CM) - COUNT WITHHELD')
        return out
    n = len(positions)
    out.update(status='LAID_OUT', brackets=n, anchors=n * spec['anchors_per_bracket'], questions=[], sheet_line=None)
    return out


def sheet_lines(w: dict) -> List[str]:
    """The lines under the FL drawing: counts and the given data, or the RFI line."""
    if w['status'] != 'LAID_OUT':
        return [w['sheet_line']]
    s = w['spec']
    return [f'BRACKETS: {w["brackets"]} x {s["bracket_type"]}  -  ANCHORS: {w["anchors"]} x {s["anchor_type"]} '
            f'({s["anchors_per_bracket"]} PER BRACKET)',
            f'BRACKET SPACING MAX {s["max_spacing_mm"] / 10:g} CM, {s["end_distance_mm"] / 10:g} CM FROM CHANNEL ENDS - '
            'GIVEN DATA, CAPACITY BY THE ENGINEER']


def build(raw: dict, channels_by_elevation: dict) -> Tuple[dict, List[dict]]:
    """({elevation: wall result}, register RFIs) for the U-channel walls of a DQ project."""
    walls = {w['elevation']: w for w in raw['walls']}
    out, rfis = {}, []
    for elev in sorted(channels_by_elevation):
        w = walls[elev]
        s = w['fixing_brackets'] if 'fixing_brackets' in w else raw.get('fixing_brackets')
        label = f'Wall {w.get("name") or elev} ({elev})'
        res = wall_brackets(s, channels_by_elevation[elev], label)
        out[elev] = res
        if res['status'] != 'LAID_OUT':
            rfis.append(dict(id=f'RFI-FB-{elev}', wall_id=w['id'], elevation=elev, subject=SUBJECT,
                             missing=[f for f in FIELDS if any(f'fixing_brackets.{f} ' in q for q in res['questions'])]
                             or (['fixing_brackets'] if s is None else ['channel_length']),
                             questions=list(res['questions'])))
    return out, rfis
