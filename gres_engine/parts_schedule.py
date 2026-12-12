"""Stone schedule and quantities from wall parts (panels in mm), e.g. the parts read from a
reference shop drawing. Same mark only for identical stones (course rule, video_knowledge:
STONE_NUMBERING_RULE): same size, same kind (face / TOP strip / return strip), same shape.
Faces narrower than min_stone_mm in either direction are returns / joints of the neighbouring
stone (edge work), counted but not scheduled as stones.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Dict, List

MIN_STONE_MM = 100.0


def _area_mm2(p: dict) -> float:
    if p.get('poly_mm'):
        q = p['poly_mm']
        return abs(sum(q[i][0] * q[i - 1][1] - q[i - 1][0] * q[i][1] for i in range(len(q)))) / 2
    a = p['bbox_mm']
    return (a[2] - a[0]) * (a[3] - a[1])


def kind(p: dict) -> str:
    if p.get('top_strip'):
        return 'TOP'
    if p.get('strip'):
        return 'RETURN'
    return 'FACE'


def schedule(parts: List[dict], thickness_mm: float = None, min_stone_mm: float = MIN_STONE_MM,
             max_panel_height_mm: float = 700.0) -> Dict[str, object]:
    """Marks for every stone of every part. Returns rows (one per mark), per-panel marks, and checks."""
    from video_knowledge.course import assign_marks
    from fixing_layout import assign_slivers
    stones, slivers = [], Counter()
    for part in parts:
        panels = part.get('panels') or []
        # FACE rows: a thin face next to a stone is that stone's own return -> stone = face + return
        rows = defaultdict(list)
        for p in panels:
            if kind(p) == 'FACE' and not p.get('poly_mm'):
                a = p['bbox_mm']
                rows[(round(a[1]), round(a[3]))].append(p)
        absorbed = set()
        for (y0, y1), ps in rows.items():
            if y1 - y0 < min_stone_mm:
                continue
            ps.sort(key=lambda p: p['bbox_mm'][0])
            runs, cur = [], [ps[0]]           # touching faces only (an opening breaks the row)
            for p in ps[1:]:
                if abs(p['bbox_mm'][0] - cur[-1]['bbox_mm'][2]) <= 1:
                    cur.append(p)
                else:
                    runs.append(cur)
                    cur = [p]
            runs.append(cur)
            for run in runs:
                edges = assign_slivers(sorted({round(e) for p in run for e in (p['bbox_mm'][0], p['bbox_mm'][2])}), min_stone_mm)
                for a, b in zip(edges, edges[1:]):
                    members = [p for p in run if p['bbox_mm'][0] >= a - 1 and p['bbox_mm'][2] <= b + 1]
                    main = max(members, key=lambda p: p['bbox_mm'][2] - p['bbox_mm'][0])
                    returns = len(members) - 1
                    stones.append(dict(id=main['id'], part=part['part'], kind='FACE', shape='RECT', w=b - a, h=y1 - y0,
                                       area=(b - a) * (y1 - y0), returns=returns))
                    absorbed |= {p['id'] for p in members}
                    slivers[part['part']] += returns
        for p in panels:
            if p['id'] in absorbed:
                continue
            a = p['bbox_mm']
            w, h = round(a[2] - a[0]), round(a[3] - a[1])
            if min(w, h) < min_stone_mm:
                slivers[part['part']] += 1
                continue
            shape = 'RECT' if not p.get('poly_mm') else 'SHAPED'
            # a stone is the same whichever way round it is drawn: W >= H for TOP / return strips
            W, H = (w, h) if kind(p) == 'FACE' else (max(w, h), min(w, h))
            stones.append(dict(id=p['id'], part=part['part'], kind=kind(p), shape=shape, w=W, h=H, area=_area_mm2(p), returns=0))
    order = sorted(stones, key=lambda s: ({'FACE': 0, 'TOP': 1, 'RETURN': 2}[s['kind']], s['shape'], -s['w'] * s['h'], s['w'], s['h']))
    marked = assign_marks(order, ['kind', 'shape', 'w', 'h', 'returns'], 'ST')
    rows = defaultdict(lambda: dict(qty=0, area_m2=0.0, parts=Counter()))
    for s in marked:
        r = rows[s['mark']]
        r.update(mark=s['mark'], kind=s['kind'], shape=s['shape'], w_mm=s['w'], h_mm=s['h'], returns=s['returns'],
                 check=('OVER MAX PANEL HEIGHT - CHECK JOINT ON REFERENCE' if s['kind'] == 'FACE' and s['h'] > max_panel_height_mm else ''))
        r['qty'] += 1
        r['area_m2'] += s['area'] / 1e6
        r['parts'][s['part']] += 1
    rows = [dict(r, area_m2=round(r['area_m2'], 3), parts=dict(r['parts'])) for r in rows.values()]
    rows.sort(key=lambda r: int(r['mark'].split('-')[1]))
    scheduled = sum(r['area_m2'] for r in rows)
    drawn = sum(_area_mm2(p) for part in parts for p in part.get('panels') or []) / 1e6
    return dict(rows=rows, marks={s['id']: s['mark'] for s in marked}, stones=len(marked),
                slivers=dict(slivers), scheduled_area_m2=round(scheduled, 3), drawn_area_m2=round(drawn, 3),
                sliver_area_m2=round(drawn - scheduled, 3), thickness_mm=thickness_mm)


def quantities(parts: List[dict], fixing: Dict[str, dict], sched: dict) -> List[dict]:
    """Per part: stated vs drawn area, stones, channel metres, clips (and brackets / anchors when the fixing
    data carries them, None where withheld as an RFI); plus a TOTAL row."""
    out = []
    per_part = Counter()
    for r in sched['rows']:
        for k, n in r['parts'].items():
            per_part[k] += n
    for part in parts:
        if not part.get('panels'):
            continue
        f = fixing.get(part['part'], {})
        out.append(dict(part=part['part'], sheet=part.get('sheet'), stated_m2=part.get('stated_area_m2'), drawn_m2=part.get('drawn_area_m2'),
                        difference_pct=part.get('difference_pct'), stones=per_part[part['part']], channel_m=f.get('channel_length_m'),
                        clips=f.get('clips'), status=part.get('status')))
    stated = [r['stated_m2'] for r in out if r['stated_m2'] is not None]
    total = dict(part='TOTAL', sheet='', stated_m2=round(sum(stated), 2) if stated else None,
                 drawn_m2=round(sum(r['drawn_m2'] or 0 for r in out), 3), difference_pct=None,
                 stones=sum(r['stones'] for r in out), channel_m=round(sum(r['channel_m'] or 0 for r in out), 2),
                 clips=sum(r['clips'] or 0 for r in out), status='-')
    if total['stated_m2']:
        total['difference_pct'] = round((total['drawn_m2'] - total['stated_m2']) / total['stated_m2'] * 100, 2)
    if any('brackets' in f for f in fixing.values()):   # brackets / anchors (fixing_brackets): None = RFI, withheld
        for r in out:
            f = fixing.get(r['part'], {})
            r['brackets'], r['anchors'] = f.get('brackets'), f.get('anchors')
        fixed = [r for r in out if r['channel_m'] is not None]
        known = all(r['brackets'] is not None for r in fixed)
        total['brackets'] = sum(r['brackets'] for r in fixed) if known else None
        total['anchors'] = sum(r['anchors'] for r in fixed) if known else None
    return out + [total]
