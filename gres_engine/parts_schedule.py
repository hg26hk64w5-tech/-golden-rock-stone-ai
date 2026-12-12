"""Stone schedule and quantities from wall parts (panels in mm), e.g. the parts read from a
reference shop drawing. Same mark only for identical stones (course rule, video_knowledge:
STONE_NUMBERING_RULE): same size, same kind (face / TOP strip / return strip), same shape.
Faces narrower than min_stone_mm in either direction are returns / joints of the neighbouring
stone (edge work), counted but not scheduled as stones.

Weight of a stone = its stone area (face + its returns, as scheduled) x thickness x density, in kg
to 0.1. The density per part is the verified density of its wall (part['density_kg_m3'], see
facade_rules._density); a part without one gets no weight (None) and is listed in weight_missing
for an RFI. Thin pieces not assigned to a stone are not weighed.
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
    dens = {pt['part']: pt.get('density_kg_m3') for pt in parts}
    for st in stones:
        d = dens.get(st['part'])
        st['kg'] = st['area'] / 1e6 * thickness_mm / 1000 * d if d and thickness_mm else None
    order = sorted(stones, key=lambda s: ({'FACE': 0, 'TOP': 1, 'RETURN': 2}[s['kind']], s['shape'], -s['w'] * s['h'], s['w'], s['h']))
    marked = assign_marks(order, ['kind', 'shape', 'w', 'h', 'returns'], 'ST')
    rows = defaultdict(lambda: dict(qty=0, area_m2=0.0, parts=Counter(), kgs=[]))
    for s in marked:
        r = rows[s['mark']]
        r.update(mark=s['mark'], kind=s['kind'], shape=s['shape'], w_mm=s['w'], h_mm=s['h'], returns=s['returns'],
                 check=('OVER MAX PANEL HEIGHT - CHECK JOINT ON REFERENCE' if s['kind'] == 'FACE' and s['h'] > max_panel_height_mm else ''))
        r['qty'] += 1
        r['area_m2'] += s['area'] / 1e6
        r['parts'][s['part']] += 1
        r['kgs'].append(s['kg'])
    rows = [dict({k: v for k, v in r.items() if k != 'kgs'}, area_m2=round(r['area_m2'], 3), parts=dict(r['parts']), **_mark_weight(r['kgs']))
            for r in rows.values()]
    rows.sort(key=lambda r: int(r['mark'].split('-')[1]))
    scheduled = sum(r['area_m2'] for r in rows)
    drawn = sum(_area_mm2(p) for part in parts for p in part.get('panels') or []) / 1e6
    part_kg = {}
    for pt in parts:
        kgs = [st['kg'] for st in stones if st['part'] == pt['part']]
        if kgs:
            part_kg[pt['part']] = round(sum(kgs), 1) if None not in kgs else None
    missing = [dict(part=pt['part'], material_code=pt.get('material_code')) for pt in parts if part_kg.get(pt['part'], 0) is None]
    all_kg = [st['kg'] for st in stones]
    return dict(rows=rows, marks={s['id']: s['mark'] for s in marked}, stones=len(marked),
                part_weight_kg=part_kg, total_weight_kg=round(sum(all_kg), 1) if all_kg and None not in all_kg else None,
                weight_missing=missing, densities={k: v for k, v in dens.items() if v},
                slivers=dict(slivers), scheduled_area_m2=round(scheduled, 3), drawn_area_m2=round(drawn, 3),
                sliver_area_m2=round(drawn - scheduled, 3), thickness_mm=thickness_mm)


def _mark_weight(kgs: list) -> dict:
    """Weight of one stone of the mark (the heaviest if shaped stones of one mark differ) and the
    mark total, to 0.1 kg; None for both when any stone of the mark has no weight."""
    if not kgs or None in kgs:
        return dict(weight_kg=None, total_weight_kg=None, weight_varies=False)
    each = {round(k, 1) for k in kgs}
    return dict(weight_kg=max(each), total_weight_kg=round(sum(kgs), 1), weight_varies=len(each) > 1)


def quantities(parts: List[dict], fixing: Dict[str, dict], sched: dict) -> List[dict]:
    """Per part: stated vs drawn area, stones, channel metres, clips, stone weight (kg, None without
    a verified density); plus a TOTAL row (weight None when any part has none)."""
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
                        clips=f.get('clips'), weight_kg=(sched.get('part_weight_kg') or {}).get(part['part']), status=part.get('status')))
    stated = [r['stated_m2'] for r in out if r['stated_m2'] is not None]
    total = dict(part='TOTAL', sheet='', stated_m2=round(sum(stated), 2) if stated else None,
                 drawn_m2=round(sum(r['drawn_m2'] or 0 for r in out), 3), difference_pct=None,
                 stones=sum(r['stones'] for r in out), channel_m=round(sum(r['channel_m'] or 0 for r in out), 2),
                 clips=sum(r['clips'] or 0 for r in out),
                 weight_kg=round(sum(r['weight_kg'] for r in out), 1) if out and all(r['weight_kg'] is not None for r in out) else None, status='-')
    if total['stated_m2']:
        total['difference_pct'] = round((total['drawn_m2'] - total['stated_m2']) / total['stated_m2'] * 100, 2)
    return out + [total]
