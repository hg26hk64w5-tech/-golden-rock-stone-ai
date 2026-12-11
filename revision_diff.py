"""Compare two versions of a wall plan and list the stones that changed.

Stones are matched as physical pieces, in this order:
  1. same position and size (x, y, width, height, thickness to 0.1 mm): the same stone; it may
     still have a new mark, panel id, material or holes;
  2. same lower-left position, other size or thickness: resized;
  3. same panel id, other position: moved (and resized if the size changed too);
  4. anything left over: removed (only in the old version) or added (only in the new one).
For each pair the changed attributes are listed, and the stones are grouped by what the factory
has to do: re-cut (size, thickness or material), re-drill (holes only) or re-label (mark or panel
id only). The plan inputs that differ are listed too, so the reason for the change is visible.
Output is PRELIMINARY - NOT FOR FABRICATION.
"""
from __future__ import annotations

import csv
import io
from typing import Any, Dict, List, Optional, Tuple

PRELIMINARY = 'PRELIMINARY - NOT FOR FABRICATION'
CUT = ('size', 'thickness', 'material')
STATUS_ORDER = ['added', 'removed', 'resized', 'moved', 'holes_changed', 'relabelled', 'unchanged']
COLOURS = {'unchanged': ('#eeeeee', '#888888'), 'relabelled': ('#e6dcf5', '#6a3fb5'),
           'holes_changed': ('#d6f0ee', '#0f7c74'), 'moved': ('#d9e8fb', '#1d5fbf'),
           'resized': ('#fde3c8', '#c25e00'), 'added': ('#d8f2d4', '#2c8a1f'), 'removed': ('none', '#c00000')}
LABELS = {'unchanged': 'unchanged', 'relabelled': 'new mark / id only', 'holes_changed': 'holes changed',
          'moved': 'moved', 'resized': 'resized', 'added': 'added', 'removed': 'removed'}


def _r(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(float(v), 1)


def _geom(s: Dict[str, Any]) -> Tuple:
    return tuple(_r(s[k]) for k in ('x_mm', 'y_mm', 'width_mm', 'height_mm', 'thickness_mm'))


def _holes_sig(s: Dict[str, Any]) -> Optional[Tuple]:
    if 'holes' not in s:
        return None
    return tuple(sorted((h['face'], _r(h['x_mm']), _r(h['y_mm']), _r(h['diameter_mm']), _r(h['depth_mm']),
                         _r(h.get('from_back_mm'))) for h in s['holes']))


def _changes(a: Dict[str, Any], b: Dict[str, Any], compare_holes: bool) -> List[str]:
    out = []
    if (_r(a['width_mm']), _r(a['height_mm'])) != (_r(b['width_mm']), _r(b['height_mm'])):
        out.append('size')
    if _r(a['thickness_mm']) != _r(b['thickness_mm']):
        out.append('thickness')
    if (_r(a['x_mm']), _r(a['y_mm'])) != (_r(b['x_mm']), _r(b['y_mm'])):
        out.append('position')
    if a.get('material') != b.get('material'):
        out.append('material')
    if compare_holes and _holes_sig(a) != _holes_sig(b):
        out.append('holes')
    if a['mark'] != b['mark']:
        out.append('mark')
    if a['panel_id'] != b['panel_id']:
        out.append('panel_id')
    return out


def _status(changes: List[str]) -> str:
    if 'size' in changes or 'thickness' in changes:
        return 'resized'
    if 'position' in changes:
        return 'moved'
    if 'holes' in changes:
        return 'holes_changed'
    if changes:
        return 'relabelled'
    return 'unchanged'


def _flat(d: Any, prefix: str = '') -> Dict[str, Any]:
    if isinstance(d, dict):
        out: Dict[str, Any] = {}
        for k, v in d.items():
            out.update(_flat(v, f'{prefix}.{k}' if prefix else str(k)))
        return out
    return {prefix: d}


def input_changes(before: Any, after: Any, prefix: str) -> List[Dict[str, Any]]:
    """Fields of two pydantic inputs (or None) that differ, as {field, before, after}."""
    a = _flat(before.model_dump(mode='json')) if before is not None else {}
    b = _flat(after.model_dump(mode='json')) if after is not None else {}
    return [dict(field=f'{prefix}.{k}', before=a.get(k), after=b.get(k))
            for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]


def _side(s: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if s is None:
        return None
    return {k: s.get(k) for k in ('panel_id', 'wall_id', 'mark', 'material', 'x_mm', 'y_mm', 'width_mm',
                                   'height_mm', 'thickness_mm')} | ({'hole_count': len(s['holes'])} if 'holes' in s else {})


def diff_stones(before: List[Dict[str, Any]], after: List[Dict[str, Any]], compare_holes: bool = False) -> Dict[str, Any]:
    """Pair the stones of two versions and classify each pair (see module docstring)."""
    left = list(before)
    right = list(after)
    pairs: List[Tuple[Optional[dict], Optional[dict]]] = []

    def take(key):
        nonlocal left, right
        index: Dict[Any, List[dict]] = {}
        for s in right:
            index.setdefault(key(s), []).append(s)
        rest = []
        used = set()
        for s in sorted(left, key=lambda s: s['panel_id']):
            cands = index.get(key(s))
            if cands:
                t = cands.pop(0)
                used.add(id(t))
                pairs.append((s, t))
            else:
                rest.append(s)
        left = rest
        right = [t for t in right if id(t) not in used]

    take(_geom)
    take(lambda s: (_r(s['x_mm']), _r(s['y_mm'])))
    take(lambda s: s['panel_id'])
    pairs += [(s, None) for s in left] + [(None, t) for t in right]

    rows = []
    for a, b in pairs:
        if a is None:
            status, changes = 'added', []
        elif b is None:
            status, changes = 'removed', []
        else:
            changes = _changes(a, b, compare_holes)
            status = _status(changes)
        rows.append(dict(status=status, changes=changes, before=_side(a), after=_side(b)))
    rows.sort(key=lambda r: (STATUS_ORDER.index(r['status']),
                             (r['after'] or r['before'])['panel_id']))
    counts = {k: sum(1 for r in rows if r['status'] == k) for k in STATUS_ORDER}

    def ids(pred):
        return [(r['after'] or r['before'])['panel_id'] for r in rows if pred(r)]
    actions = dict(
        cut_new=ids(lambda r: r['status'] == 'added' or any(c in CUT for c in r['changes'])),
        cancel=ids(lambda r: r['status'] == 'removed'),
        redrill=ids(lambda r: 'holes' in r['changes'] and not any(c in CUT for c in r['changes'])),
        move_only=ids(lambda r: r['status'] == 'moved' and not any(c in CUT + ('holes',) for c in r['changes'])),
        relabel=ids(lambda r: r['status'] != 'unchanged' and r['status'] != 'removed'
                    and any(c in ('mark', 'panel_id', 'position') for c in r['changes'])))
    return dict(counts=counts, actions=actions, stones=rows)


def revision_diff(before_stones, after_stones, before_inputs=(), after_inputs=(),
                  compare_holes: bool = False, notes: Optional[List[str]] = None) -> Dict[str, Any]:
    d = diff_stones(before_stones, after_stones, compare_holes)
    inputs: List[Dict[str, Any]] = []
    for (name, a), (_, b) in zip(before_inputs, after_inputs):
        inputs += input_changes(a, b, name)
    changed = sum(v for k, v in d['counts'].items() if k != 'unchanged')
    return dict(status='PRELIMINARY', note=PRELIMINARY, holes_compared=compare_holes,
                stones_before=len(before_stones), stones_after=len(after_stones), stones_changed=changed,
                input_changes=inputs, notes=list(notes or []), **d)


CSV_FIELDS = ['status', 'changes', 'before_panel_id', 'after_panel_id', 'before_mark', 'after_mark',
              'before_size_mm', 'after_size_mm', 'before_xy_mm', 'after_xy_mm']


def _size(s):
    return '' if s is None else 'x'.join(f'{s[k]:g}' for k in ('width_mm', 'height_mm', 'thickness_mm'))


def _xy(s):
    return '' if s is None else f"{s['x_mm']:g},{s['y_mm']:g}"


def diff_csv(diff: Dict[str, Any]) -> str:
    """One row per stone that changed (unchanged stones are left out)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_FIELDS)
    for r in diff['stones']:
        if r['status'] == 'unchanged':
            continue
        a, b = r['before'], r['after']
        w.writerow([r['status'], ' '.join(r['changes']), a and a['panel_id'], b and b['panel_id'],
                    a and a['mark'], b and b['mark'], _size(a), _size(b), _xy(a), _xy(b)])
    return buf.getvalue()


def _esc(text: Any) -> str:
    return str(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def diff_svg(diff: Dict[str, Any], title: str = 'Revision comparison') -> str:
    """New version's front elevation, each stone coloured by what changed; removed stones are
    dashed red outlines where they were in the old version."""
    rows = diff['stones']
    sides = [s for r in rows for s in (r['before'], r['after']) if s]
    if not sides:
        raise ValueError('No stones to draw')
    wall_w = max(s['x_mm'] + s['width_mm'] for s in sides)
    wall_h = max(s['y_mm'] + s['height_mm'] for s in sides)
    draw_w = 1000.0
    k = draw_w / wall_w
    margin, top = 40.0, 96.0
    legend_h = 40.0 * ((len([1 for v in diff['counts'].values() if v]) + 2) // 3)
    width, height = draw_w + 2 * margin, wall_h * k + top + legend_h + 56

    def X(x):
        return margin + x * k

    def Y(y):
        return top + (wall_h - y) * k
    c = diff['counts']
    head = (f"{diff['stones_changed']} of {max(diff['stones_before'], diff['stones_after'])} stones changed · "
            f"re-cut {len(diff['actions']['cut_new'])} · cancel {len(diff['actions']['cancel'])} · "
            f"re-drill {len(diff['actions']['redrill'])}")
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
           f'viewBox="0 0 {width:.0f} {height:.0f}" font-family="Helvetica, Arial, sans-serif">',
           f'<rect width="{width:.0f}" height="{height:.0f}" fill="#ffffff"/>',
           f'<text x="{margin}" y="34" font-size="24" font-weight="bold">{_esc(title)}</text>',
           f'<text x="{margin}" y="64" font-size="17">{_esc(head)}</text>']
    small_side = min(min(s['width_mm'], s['height_mm']) for s in sides) * k
    fs = max(9.0, min(17.0, small_side * 0.17))
    texts = []
    for r in rows:
        if r['status'] == 'removed':
            continue
        s = r['after']
        fill, stroke = COLOURS[r['status']]
        x0, y0, sw, sh = X(s['x_mm']), Y(s['y_mm'] + s['height_mm']), s['width_mm'] * k, s['height_mm'] * k
        out.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{sw:.1f}" height="{sh:.1f}" fill="{fill}" '
                   f'stroke="#333" stroke-width="1.2"/>')
        cx, cy = x0 + sw / 2, y0 + sh / 2
        texts.append(f'<text x="{cx:.1f}" y="{cy:.1f}" font-size="{fs:.0f}" font-weight="bold" text-anchor="middle" '
                     f'fill="{stroke}">{_esc(s["panel_id"])} · {_esc(s["mark"])}</text>')
        if r['status'] != 'unchanged':
            texts.append(f'<text x="{cx:.1f}" y="{cy + fs * 1.3:.1f}" font-size="{fs * 0.85:.0f}" text-anchor="middle" '
                         f'fill="{stroke}">{_esc(", ".join(r["changes"]))}</text>')
    for r in rows:
        if r['status'] != 'removed':
            continue
        s = r['before']
        x0, y0, sw, sh = X(s['x_mm']), Y(s['y_mm'] + s['height_mm']), s['width_mm'] * k, s['height_mm'] * k
        out.append(f'<rect x="{x0 + 3:.1f}" y="{y0 + 3:.1f}" width="{sw - 6:.1f}" height="{sh - 6:.1f}" fill="none" '
                   f'stroke="#c00000" stroke-width="2.5" stroke-dasharray="8 5"/>')
        texts.append(f'<text x="{x0 + sw / 2:.1f}" y="{y0 + 4 + fs * 1.2:.1f}" font-size="{fs * 0.85:.0f}" '
                     f'text-anchor="middle" fill="#c00000">removed {_esc(s["panel_id"])} · {_esc(s["mark"])}</text>')
    out += texts
    ly = top + wall_h * k + 30
    col = 0
    for key in STATUS_ORDER:
        if not c[key]:
            continue
        fill, stroke = COLOURS[key]
        lx = margin + col * 340
        dash = ' stroke-dasharray="6 4"' if key == 'removed' else ''
        out.append(f'<rect x="{lx:.0f}" y="{ly - 16:.0f}" width="26" height="20" fill="{fill}" stroke="{stroke}" '
                   f'stroke-width="2"{dash}/>')
        out.append(f'<text x="{lx + 36:.0f}" y="{ly:.0f}" font-size="16">{_esc(LABELS[key])}: {c[key]}</text>')
        col += 1
        if col == 3:
            col, ly = 0, ly + 34
    out.append(f'<text x="{margin}" y="{height - 16:.0f}" font-size="14" fill="#555">{PRELIMINARY} · '
               f'new version, view from the front · dashed red = stone in the old version only</text>')
    out.append('</svg>')
    return '\n'.join(out)
