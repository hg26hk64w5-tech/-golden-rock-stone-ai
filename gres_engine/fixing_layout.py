"""U-channel fixing layout from a part's panels, by the rule learned from the reference shop
drawing (drawing_styles/DQ_fixing.json): two vertical channels per panel column 200 mm in from its
vertical edges, one centre channel for narrow columns, channels past the stone top and bottom,
a clip pair at every horizontal joint on every channel. Sizes / capacities remain the engineer's.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

RULES_PATH = Path(__file__).with_name('drawing_styles') / 'DQ_fixing.json'


@lru_cache(maxsize=2)
def load_rules(path: str = str(RULES_PATH)) -> dict:
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def assign_slivers(d: List[float], min_seg: float) -> List[float]:
    """Datums -> column edges. Segments shorter than min_seg are return / joint slivers. A run of
    slivers between two full-size pieces is split: each piece keeps the slivers on its side (each
    stone has its own 5 mm return); a single sliver between two pieces joins the smaller one (a
    corner strip 5 + 41 + 5 = 51 cm, not the 103.5 cm panel); a run at the end of the part joins
    the last piece. Every remaining edge is a real edge."""
    d = sorted(d)
    segs = [(d[i], d[i + 1]) for i in range(len(d) - 1)]
    if not segs:
        return d
    big = [s_[1] - s_[0] >= min_seg for s_ in segs]
    if not any(big):
        return [d[0], d[-1]]
    owner = list(range(len(segs)))       # index of the full-size segment each segment joins
    i = 0
    while i < len(segs):
        if big[i]:
            i += 1
            continue
        j = i
        while j < len(segs) and not big[j]:
            j += 1                       # run of slivers: segs[i:j]
        left = i - 1 if i > 0 else None
        right = j if j < len(segs) else None
        run = list(range(i, j))
        if left is None or right is None:
            for k in run:
                owner[k] = right if left is None else left
        elif len(run) == 1:
            wl, wr = segs[left][1] - segs[left][0], segs[right][1] - segs[right][0]
            owner[run[0]] = left if wl <= wr else right
        else:
            half = len(run) // 2
            for n, k in enumerate(run):
                if len(run) % 2 and n == half:
                    wl, wr = segs[left][1] - segs[left][0], segs[right][1] - segs[right][0]
                    owner[k] = left if wl <= wr else right
                else:
                    owner[k] = left if n < half else right
        i = j
    edges = [d[0]]
    for k in range(1, len(segs)):
        if owner[k] != owner[k - 1]:
            edges.append(segs[k][0])
    return edges + [d[-1]]


def columns(panels: List[dict], r: dict) -> List[tuple]:
    """Panel columns (x0, x1) from the main panels' vertical edges; joint slivers merged."""
    main = [p['bbox_mm'] for p in panels if not p.get('top_strip') and not p.get('strip')]
    if not main:
        return []
    # every main-panel edge, the part's outer edges included; joint / return slivers merged away
    xs = sorted({round(e) for a in main for e in (a[0], a[2])})
    xs = assign_slivers(xs, r['min_segment_mm'])
    return [(a, b) for a, b in zip(xs, xs[1:]) if any(p[0] < b - 1 and p[2] > a + 1 for p in main)]


def layout(panels: List[dict], rules: dict = None) -> Dict[str, object]:
    r = rules or load_rules()
    main = [p['bbox_mm'] for p in panels if not p.get('top_strip') and not p.get('strip')]
    chans, fixes = [], []
    for a, b in columns(panels, r):
        inside = [p for p in main if p[0] < b - 1 and p[2] > a + 1]
        y0, y1 = min(p[1] for p in inside), max(p[3] for p in inside)
        w = b - a
        xs = [(a + b) / 2] if w < r['single_channel_below_width_mm'] else [a + r['edge_offset_mm'], b - r['edge_offset_mm']]
        joints = sorted({round(y) for p in inside for y in (p[1], p[3])})
        for x in xs:
            chans.append(dict(x=round(x, 1), y0=y0 - r['bottom_overhang_mm'], y1=y1 + r['top_overhang_mm'], column=(a, b)))
            fixes += [dict(x=round(x, 1), y=y) for y in joints]
    length = sum(c['y1'] - c['y0'] for c in chans) / 1000
    return dict(channels=chans, fixings=fixes, channel_length_m=round(length, 2),
                clips=len(fixes) * r['fixings_per_point'])


def compare(ours: List[float], theirs: List[float], tol: float = 5.0) -> Dict[str, object]:
    """Channel centre lines: how many of the reference's are reproduced, and how many we add."""
    theirs, ours = sorted(theirs), sorted(ours)
    hit = [t for t in theirs if any(abs(t - o) <= tol for o in ours)]
    extra = [o for o in ours if not any(abs(t - o) <= tol for t in theirs)]
    return dict(reference=len(theirs), ours=len(ours), matched=len(hit),
                recall_pct=round(100 * len(hit) / len(theirs), 1) if theirs else None,
                extra=extra, missed=[t for t in theirs if t not in hit])
