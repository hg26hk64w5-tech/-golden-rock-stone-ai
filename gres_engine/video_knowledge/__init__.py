"""Reference videos turned into the digital engineer's knowledge and checks.

videos.json holds every lesson taken from the reference videos with its source video and
timestamps (Arabic and English text). This module makes that knowledge executable:

* explain(), search()          - answer from the lessons, always with the video + timestamp
* review_* functions            - engineering checks, each finding cites the lesson it comes from
* steel_frame_takeoff()        - frame layout on an elevation: module array, no framing in
                                 openings, piece-by-piece lengths, steel weight and stone area
* installation_sequence(), check_sequence(), inspection_form()
* DigitalEngineer.review(raw)  - runs the applicable checks on a GRES project payload

Severity: BLOCK (breaks a mandatory principle), WARN (needs the engineer's review),
INFO (note for the drawing). Site-practice figures only flag values; they never replace
project data or the structural engineer's design.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

KB_PATH = Path(__file__).with_name('videos.json')
SEVERITIES = ('BLOCK', 'WARN', 'INFO')


# ---------------------------------------------------------------- knowledge base

def _seconds(ts: Optional[str]) -> Optional[int]:
    if ts is None:
        return None
    if not isinstance(ts, str) or not re.fullmatch(r'\d{1,2}:\d{2}', ts):
        raise ValueError(f'bad timestamp {ts!r}')
    m, s = ts.split(':')
    if int(s) >= 60:
        raise ValueError(f'bad timestamp {ts!r}')
    return int(m) * 60 + int(s)


def validate_kb(kb: dict) -> List[str]:
    errors = []
    videos = kb.get('videos', {})
    ids = set()
    for v_id, v in videos.items():
        if not v.get('url', '').startswith('https://') or not v.get('title'):
            errors.append(f'video {v_id}: https url and title required')
    for l in kb.get('lessons', []):
        if l['id'] in ids:
            errors.append(f'lesson {l["id"]}: duplicate id')
        ids.add(l['id'])
        if l.get('kind') not in kb['meta']['kinds']:
            errors.append(f'lesson {l["id"]}: unknown kind {l.get("kind")}')
        if not l.get('rule') or not l.get('ar') or not l.get('sources'):
            errors.append(f'lesson {l["id"]}: rule, Arabic text and at least one source required')
        for src in l.get('sources', []):
            if isinstance(src, dict):  # course episode source: {"video": id, "episodes": [n, ...]}
                eps = src.get('episodes')
                if src.get('video') not in videos:
                    errors.append(f'lesson {l["id"]}: unknown video {src.get("video")}')
                if not eps or not all(isinstance(e, int) and not isinstance(e, bool) and e > 0 for e in eps):
                    errors.append(f'lesson {l["id"]}: episode source needs positive episode numbers')
                continue
            v_id, start, end = src
            if v_id not in videos:
                errors.append(f'lesson {l["id"]}: unknown video {v_id}')
            try:
                a, b = _seconds(start), _seconds(end)
                if a is None or (b is not None and b < a):
                    errors.append(f'lesson {l["id"]}: source {v_id} start must be set and not after end')
            except ValueError as e:
                errors.append(f'lesson {l["id"]}: {e}')
    for step in kb.get('installation_sequence', []):
        if step['lesson'] not in ids:
            errors.append(f'sequence {step["id"]}: unknown lesson {step["lesson"]}')
    return errors


@lru_cache(maxsize=4)
def _load_cached(path: str) -> dict:
    with open(path, encoding='utf-8') as f:
        kb = json.load(f)
    errors = validate_kb(kb)
    if errors:
        raise ValueError('Invalid video knowledge base: ' + '; '.join(errors))
    return kb


def load(path: Optional[str] = None) -> dict:
    """Load and validate the knowledge base (treat as read-only)."""
    return _load_cached(str(path or KB_PATH))


def lesson(lesson_id: str, kb: Optional[dict] = None) -> dict:
    kb = kb or load()
    for l in kb['lessons']:
        if l['id'] == lesson_id:
            return l
    raise KeyError(lesson_id)


def citations(lesson_id: str, kb: Optional[dict] = None) -> List[str]:
    """'Channel - Title, m:ss-m:ss <url at that time>' for every source of a lesson."""
    kb = kb or load()
    out = []
    for src in lesson(lesson_id, kb)['sources']:
        if isinstance(src, dict):
            v = kb['videos'][src['video']]
            eps = src['episodes']
            label = 'ep. ' + (str(eps[0]) if len(eps) == 1 else f'{eps[0]}-{eps[-1]}' if eps == list(range(eps[0], eps[-1] + 1)) else ', '.join(map(str, eps)))
            out.append(f'{v["channel"]} - {v["title"]}, {label} {v["url"]}?p={eps[0]}')
            continue
        v_id, start, end = src
        v = kb['videos'][v_id]
        t = _seconds(start)
        if 'bilibili.com' in v['url']:
            link = f'{v["url"]}?t={t}'
        else:
            link = f'{v["url"]}&t={t}s'
        span = start + (f'-{end}' if end else '')
        out.append(f'{v["channel"]} - {v["title"]}, {span} {link}')
    return out


def explain(lesson_id: str, language: str = 'en', kb: Optional[dict] = None) -> str:
    kb = kb or load()
    l = lesson(lesson_id, kb)
    text = l['ar'] if language == 'ar' else l['rule']
    head = 'المصدر' if language == 'ar' else 'Source'
    return text + '\n' + '\n'.join(f'{head}: {c}' for c in citations(lesson_id, kb))


_ARABIC = re.compile('[؀-ۿ]+')
_AR_PREFIXES = ('وال', 'بال', 'لل', 'ال', 'و', 'ب', 'ل', 'ف', 'ا')
_AR_SUFFIXES = ('ات', 'ة', 'ه')


def _stem(t: str) -> str:
    """Light stemming so Arabic words match their keyword: drop one prefix and one suffix."""
    if _ARABIC.fullmatch(t):
        for p in _AR_PREFIXES:
            if t.startswith(p) and len(t) - len(p) >= 2:
                t = t[len(p):]
                break
        for x in _AR_SUFFIXES:
            if t.endswith(x) and len(t) - len(x) >= 2:
                t = t[:-len(x)]
                break
    elif len(t) > 4 and t.endswith('s'):
        t = t[:-1]
    return t


def _tokens(text: str) -> set:
    return {_stem(t) for t in re.findall('[\\w؀-ۿ]+', text.lower()) if len(t) > 1}


def search(query: str, limit: int = 5, kb: Optional[dict] = None) -> List[dict]:
    """Find lessons for an English or Arabic question. Keywords weigh more than rule text."""
    kb = kb or load()
    q = _tokens(query)
    if not q:
        return []
    ranked = []
    for l in kb['lessons']:
        kw = set()
        for k in l.get('keywords', []):
            kw |= _tokens(k)
        body = _tokens(l['rule'] + ' ' + l['ar'] + ' ' + l['topic'].replace('_', ' '))
        score = 3 * len(q & kw) + len(q & body)
        # Arabic words often carry a prefix (ال / و / ب): match on containment too
        score += sum(1 for a in q for b in kw if a != b and len(b) > 2 and b in a)
        if score:
            ranked.append((score, l['id']))
    ranked.sort(key=lambda x: (-x[0], x[1]))
    return [dict(id=i, score=s, rule=lesson(i, kb)['rule'], ar=lesson(i, kb)['ar'], sources=citations(i, kb))
            for s, i in ranked[:limit]]


# ---------------------------------------------------------------- findings

@dataclass
class Finding:
    code: str
    severity: str
    lesson: str
    message_en: str
    message_ar: str
    target: str = ''
    sources: List[str] = field(default_factory=list)

    def __post_init__(self):
        if self.severity not in SEVERITIES:
            raise ValueError(self.severity)
        if not self.sources:
            self.sources = citations(self.lesson)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _typ(lesson_id: str) -> dict:
    return lesson(lesson_id)['value']


# ---------------------------------------------------------------- checks

WET_METHODS = {'ADHESIVE', 'WET', 'MORTAR', 'MORTAR_DAB', 'GLUE', 'DIRECT_ADHESIVE'}


def review_fixing_method(method: str, location: str = 'EXTERNAL', target: str = '') -> List[Finding]:
    m = (method or '').strip().upper().replace('-', '_').replace(' ', '_')
    if location.upper() == 'EXTERNAL' and m in WET_METHODS:
        return [Finding('WET_FIXING_EXTERNAL', 'BLOCK', 'MECHANICAL_FIXING_EXTERNAL',
                        f'{m} fixing is not permitted alone on external cladding; use a mechanical (dry) system.',
                        f'طريقة {m} وحدها غير مسموحة للواجهات الخارجية؛ يجب التثبيت الميكانيكي.', target)]
    return []


def review_stone_edge(cut_tool: Optional[str] = None, embed_mm: Optional[float] = None, anchor_leg_mm: Optional[float] = None,
                      adhesive: Optional[str] = None, target: str = '') -> List[Finding]:
    out = []
    tool = (cut_tool or '').upper()
    if 'GRINDER' in tool:
        out.append(Finding('GROOVE_BY_GRINDER', 'BLOCK', 'GROOVE_CUTTER_NOT_GRINDER',
                           'Groove cut or widened with an angle grinder: anchor can pull out. Use a groove cutter.',
                           'المجرى مقطوع أو موسع بالصاروخ: الأنكور قد ينخلع. استخدم ماكينة مجاري.', target))
    elif not tool:
        out.append(Finding('GROOVE_TOOL_UNSTATED', 'INFO', 'GROOVE_CUTTER_NOT_GRINDER',
                           'State on the drawing: groove cut with a groove cutter, narrow and straight.',
                           'اذكر في المخطط: المجرى بماكينة مجاري، ضيق ومستقيم.', target))
    if _num(embed_mm) and _num(anchor_leg_mm) and anchor_leg_mm > 0:
        ratio = embed_mm / anchor_leg_mm
        if not 0.4 <= ratio <= 0.6:
            out.append(Finding('ANCHOR_EMBEDMENT_REVIEW', 'WARN', 'ANCHOR_HALF_IN_GROOVE_BONDED',
                               f'Anchor embedment {embed_mm:g} of a {anchor_leg_mm:g} mm leg ({ratio:.0%}); site practice is about half. Engineer to confirm.',
                               f'دخول الأنكور {embed_mm:g} من رجل {anchor_leg_mm:g} مم ({ratio:.0%})؛ الممارسة حوالي النصف. يعتمدها المهندس.', target))
    if not adhesive:
        out.append(Finding('GROOVE_ADHESIVE_PENDING', 'WARN', 'ANCHOR_HALF_IN_GROOVE_BONDED',
                           'Groove adhesive not specified: EDGE_AND_GROOVE_DESIGN_PENDING.',
                           'مادة تعبئة المجرى غير محددة: تصميم الحافة والمجرى معلق.', target))
    return out


def review_supports(fixings: Sequence[dict], target: str = '') -> List[Finding]:
    """fixings: [{'stone': id, 'role': 'LOAD_BEARING'|'RESTRAINT', 'position': 'BELOW'|'ABOVE'|...}].
    Every stone needs a load-bearing support below and a restraint above."""
    stones: Dict[str, set] = {}
    for f in fixings:
        stones.setdefault(str(f['stone']), set()).add((str(f.get('role', '')).upper(), str(f.get('position', '')).upper()))
    out = []
    for s, roles in sorted(stones.items()):
        if ('LOAD_BEARING', 'BELOW') not in roles:
            out.append(Finding('NO_SUPPORT_BELOW', 'BLOCK', 'SUPPORT_BELOW_RESTRAINT_ABOVE',
                               f'Stone {s} has no load-bearing support below.', f'الحجر {s} بدون دعم تحميل من الأسفل.', target or s))
        if not any(r == 'RESTRAINT' and p == 'ABOVE' for r, p in roles):
            out.append(Finding('NO_RESTRAINT_ABOVE', 'BLOCK', 'SUPPORT_BELOW_RESTRAINT_ABOVE',
                               f'Stone {s} has no restraint above against overturning.', f'الحجر {s} بدون تقييد من الأعلى ضد الانقلاب.', target or s))
    return out


def review_pinned_stone(stone_thickness_mm: float, uses_pins: bool, holes_before_wall_check: bool = False,
                        target: str = '') -> List[Finding]:
    out = []
    if not uses_pins:
        return out
    t_min = _typ('HOOKS_AND_PINS')['min_pinned_stone_mm']
    if _num(stone_thickness_mm) and stone_thickness_mm < t_min:
        out.append(Finding('PINNED_STONE_THIN', 'WARN', 'HOOKS_AND_PINS',
                           f'Pinned stone {stone_thickness_mm:g} mm is thinner than the {t_min} mm site practice (breaks when drilled). Engineer and testing to confirm.',
                           f'حجر بمسامير سماكته {stone_thickness_mm:g} مم أقل من {t_min} مم المتبعة (ينكسر عند الثقب). يعتمده المهندس والاختبار.', target))
    if holes_before_wall_check:
        out.append(Finding('PIN_HOLES_BEFORE_SURVEY', 'WARN', 'PIN_SUPPORT_RISK',
                           'Pin holes drilled before the wall is checked: prefer slotted / channel anchors.',
                           'ثقوب المسامير قبل فحص الجدار: الأفضل أنكورات مشقوقة أو قنوات.', target))
    return out


def review_rail_system(bracket_spacing_mm=None, rail_length_mm=None, rail_end_gap_mm=None, galvanising=None,
                       hook_thickness_mm=None, target: str = '') -> List[Finding]:
    out = []
    b, r, h = _typ('RAIL_BRACKETS'), _typ('RAILS'), _typ('HOOKS_AND_PINS')

    def warn(code, lesson_id, en, ar):
        out.append(Finding(code, 'WARN', lesson_id, en, ar, target))
    if _num(bracket_spacing_mm) and bracket_spacing_mm > b['bracket_spacing_max_mm']:
        warn('BRACKET_SPACING_WIDE', 'RAIL_BRACKETS', f'Bracket spacing {bracket_spacing_mm:g} mm > about {b["bracket_spacing_max_mm"]} mm; add intermediate brackets or confirm by calculation.',
             f'المسافة بين الزوايا {bracket_spacing_mm:g} مم أكبر من حوالي {b["bracket_spacing_max_mm"]} مم؛ أضف زوايا وسطية أو اعتمدها بالحساب.')
    if _num(rail_length_mm) and not r['rail_length_min_mm'] <= rail_length_mm <= r['rail_length_max_mm']:
        warn('RAIL_LENGTH_UNUSUAL', 'RAILS', f'Rail length {rail_length_mm:g} mm outside the usual 1-6 m stock.', f'طول القضيب {rail_length_mm:g} مم خارج المعتاد 1-6 م.')
    if _num(rail_end_gap_mm) and not r['rail_end_gap_min_mm'] <= rail_end_gap_mm <= r['rail_end_gap_max_mm']:
        warn('RAIL_END_GAP', 'RAILS', f'Rail end gap {rail_end_gap_mm:g} mm; expansion gap is usually 10-20 mm.', f'فاصل نهاية القضيب {rail_end_gap_mm:g} مم؛ فاصل التمدد عادة 10-20 مم.')
    if galvanising and 'COLD' in str(galvanising).upper():
        warn('COLD_GALVANISED', 'RAILS', 'Cold galvanised rails are not preferred; hot-dip galvanised or stainless.', 'الجلفنة على البارد غير مفضلة؛ على الساخن أو ستانلس.')
    if _num(hook_thickness_mm) and not h['hook_thickness_min_mm'] <= hook_thickness_mm <= h['hook_thickness_max_mm']:
        warn('HOOK_THICKNESS', 'HOOKS_AND_PINS', f'Hook {hook_thickness_mm:g} mm outside the usual 2-4 mm.', f'سماكة الكلبس {hook_thickness_mm:g} مم خارج المعتاد 2-4 مم.')
    return out


def review_paving(sub_base_mm=None, compaction_layer_mm=None, joint_mm=None, bed=None, primer_on=None,
                  falls_shown=None, target: str = '') -> List[Finding]:
    out = []
    sb, jt = _typ('PAVING_SUB_BASE'), _typ('PAVING_JOINTS')
    if _num(sub_base_mm) and sub_base_mm < sb['sub_base_min_mm']:
        out.append(Finding('SUB_BASE_THIN', 'WARN', 'PAVING_SUB_BASE', f'Sub-base {sub_base_mm:g} mm < {sb["sub_base_min_mm"]} mm.', f'طبقة الأساس {sub_base_mm:g} مم أقل من {sb["sub_base_min_mm"]} مم.', target))
    if _num(compaction_layer_mm) and compaction_layer_mm > sb['layer_max_mm']:
        out.append(Finding('COMPACTION_LAYER_THICK', 'WARN', 'PAVING_SUB_BASE', f'Compaction layers {compaction_layer_mm:g} mm; compact in 50-75 mm layers.', f'طبقات الدمك {compaction_layer_mm:g} مم؛ الدمك على طبقات 50-75 مم.', target))
    if _num(joint_mm) and not jt['joint_min_mm'] <= joint_mm <= jt['joint_max_mm']:
        out.append(Finding('PAVING_JOINT', 'WARN', 'PAVING_JOINTS', f'Joint {joint_mm:g} mm; usual 10-15 mm.', f'الفاصل {joint_mm:g} مم؛ المعتاد 10-15 مم.', target))
    if bed and str(bed).upper() != 'FULL':
        out.append(Finding('PAVING_DAB_BED', 'BLOCK', 'PAVING_FULL_BED_PRIMER', 'Use a full mortar bed, not dabs.', 'فرشة مونة كاملة وليس نقاط.', target))
    if primer_on and str(primer_on).upper() != 'BACK':
        out.append(Finding('PRIMER_POSITION', 'WARN', 'PAVING_FULL_BED_PRIMER', 'Bond slurry / primer goes on the back of the slab, not its edges.', 'مادة الربط على ظهر البلاطة وليس الحواف.', target))
    if falls_shown is False:
        out.append(Finding('FALLS_NOT_SHOWN', 'WARN', 'PAVING_FALLS_ON_STRINGS', 'Show falls with arrows and % on the drawing.', 'وضح الميول بأسهم ونسبة مئوية في المخطط.', target))
    return out


# ---------------------------------------------------------------- sequence and inspection

def installation_sequence(insulation: bool = False, kb: Optional[dict] = None) -> List[dict]:
    kb = kb or load()
    return [dict(step=s['id'], lesson=s['lesson'], rule=lesson(s['lesson'], kb)['rule'], ar=lesson(s['lesson'], kb)['ar'])
            for s in kb['installation_sequence'] if insulation or not s.get('optional')]


def check_sequence(steps: Sequence[str], kb: Optional[dict] = None) -> List[Finding]:
    """Check a proposed method statement order against the video sequence."""
    kb = kb or load()
    order = [s['id'] for s in kb['installation_sequence']]
    pos = {s: i for i, s in enumerate(order)}
    known = [s for s in steps if s in pos]
    out = []
    for a, b in zip(known, known[1:]):
        if pos[a] > pos[b]:
            l = next(x['lesson'] for x in kb['installation_sequence'] if x['id'] == b)
            out.append(Finding('SEQUENCE_ORDER', 'BLOCK', l, f'{b} must come before {a}.', f'{b} يجب أن يسبق {a}.', b))
    required = [s['id'] for s in kb['installation_sequence'] if not s.get('optional')]
    for s in required:
        if s not in steps:
            l = next(x['lesson'] for x in kb['installation_sequence'] if x['id'] == s)
            out.append(Finding('SEQUENCE_STEP_MISSING', 'WARN', l, f'Step {s} is missing from the method statement.', f'الخطوة {s} غير موجودة في طريقة التنفيذ.', s))
    return out


INSPECTION_ITEMS = [
    ('MEMBRANE_CONTINUOUS', 'Waterproofing membrane continuous', 'العزل المائي مستمر'),
    ('FRAME_PLUMB_LEVEL', 'Frame plumb and level (strings along rows and full height)', 'الهيكل شاقولي ومستوٍ (خيوط على الصفوف وكامل الارتفاع)'),
    ('FIXINGS_TIGHT', 'Hooks / fixings tight', 'الكلبسات والتثبيتات مربوطة'),
    ('PANELS_FIRM', 'Panels do not move when pushed', 'الألواح لا تتحرك عند الدفع'),
    ('JOINTS_OK', 'Joints equal, aligned and fully sealed', 'الفواصل متساوية ومستقيمة ومعبأة'),
    ('AS_SHOP_DRAWINGS', 'Built as per the approved shop drawings', 'مطابق للمخططات المعتمدة'),
]


def inspection_form(area: str = '') -> List[dict]:
    src = citations('INSPECTION')
    return [dict(item=c, check_en=en, check_ar=ar, area=area, result=None, sources=src) for c, en, ar in INSPECTION_ITEMS]


# ---------------------------------------------------------------- steel frame take-off

Rect = Tuple[float, float, float, float]  # x, y, width, height (mm)


def _subtract(a: float, b: float, cuts: Iterable[Tuple[float, float]]) -> List[Tuple[float, float]]:
    segs = [(a, b)]
    for c0, c1 in sorted(cuts):
        nxt = []
        for s0, s1 in segs:
            if c1 <= s0 or c0 >= s1:
                nxt.append((s0, s1))
                continue
            if c0 > s0:
                nxt.append((s0, c0))
            if c1 < s1:
                nxt.append((c1, s1))
        segs = nxt
    return [(s0, s1) for s0, s1 in segs if s1 - s0 > 1e-6]


def member_insertion_offset(member_depth_mm: float, stone_thickness_mm: float, cavity_to_stone_mm: float = 0.0) -> Dict[str, float]:
    """Insertion is the member centre line: wall face -> centre = depth/2; stone face = depth + gap + stone."""
    for v in (member_depth_mm, stone_thickness_mm, cavity_to_stone_mm):
        if not _num(v) or v < 0:
            raise ValueError('member depth, stone thickness and gap must be non-negative numbers')
    return dict(centre_line_from_wall_mm=member_depth_mm / 2,
                stone_back_from_wall_mm=member_depth_mm + cavity_to_stone_mm,
                stone_face_from_wall_mm=member_depth_mm + cavity_to_stone_mm + stone_thickness_mm)


def steel_frame_takeoff(wall_width_mm: float, wall_height_mm: float, openings: Sequence[Rect],
                        vertical_spacing_mm: float, module_mm: float, first_horizontal_mm: float,
                        vertical_kg_m: float, horizontal_kg_m: float, piecewise: bool = True) -> dict:
    """Frame on an elevation from project values only (sections and kg/m from the node detail).

    Verticals at 0, s, 2s ... and at the wall end; horizontals at first + k * module. No member
    crosses an opening. piecewise=True splits horizontals at every vertical (exact take-off).
    """
    vals = (wall_width_mm, wall_height_mm, vertical_spacing_mm, module_mm, vertical_kg_m, horizontal_kg_m)
    if not all(_num(v) and v > 0 for v in vals) or not _num(first_horizontal_mm) or first_horizontal_mm < 0:
        raise ValueError('all frame inputs must be positive numbers from the project node detail')
    W, H = wall_width_mm, wall_height_mm
    for x, y, w, h in openings:
        if not all(_num(v) for v in (x, y, w, h)) or w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > W or y + h > H:
            raise ValueError('opening outside the wall or not a positive rectangle')
    xs = []
    x = 0.0
    while x < W - 1e-6:
        xs.append(round(x, 3))
        x += vertical_spacing_mm
    xs.append(W)
    ys = []
    y = first_horizontal_mm
    while y <= H + 1e-6:
        ys.append(round(y, 3))
        y += module_mm
    verticals, horizontals = [], []
    for x in xs:
        cuts = [(oy, oy + oh) for ox, oy, ow, oh in openings if ox < x < ox + ow]
        for a, b in _subtract(0, H, cuts):
            verticals.append(dict(x=x, y0=a, y1=b, length_mm=b - a))
    for y in ys:
        cuts = [(ox, ox + ow) for ox, oy, ow, oh in openings if oy < y < oy + oh]
        for a, b in _subtract(0, W, cuts):
            if piecewise:
                stops = sorted({a, b} | {x for x in xs if a < x < b})
                for p, q in zip(stops, stops[1:]):
                    horizontals.append(dict(y=y, x0=p, x1=q, length_mm=q - p))
            else:
                horizontals.append(dict(y=y, x0=a, x1=b, length_mm=b - a))
    v_len = sum(m['length_mm'] for m in verticals) / 1000
    h_len = sum(m['length_mm'] for m in horizontals) / 1000
    face = (W * H - sum(w * h for _, _, w, h in openings)) / 1e6
    return dict(verticals=verticals, horizontals=horizontals,
                vertical_length_m=round(v_len, 3), horizontal_length_m=round(h_len, 3),
                vertical_kg=round(v_len * vertical_kg_m, 2), horizontal_kg=round(h_len * horizontal_kg_m, 2),
                steel_kg=round(v_len * vertical_kg_m + h_len * horizontal_kg_m, 2),
                stone_face_m2=round(face, 3), pieces=len(verticals) + len(horizontals),
                method='PIECE_BY_PIECE' if piecewise else 'CONTINUOUS_ROUGH',
                sources=citations('FRAME_MODULE_NO_OPENINGS') + citations('FRAME_PIECEWISE_TAKEOFF'))


# ---------------------------------------------------------------- project review

class DigitalEngineer:
    """Applies the video lessons to a GRES project payload and explains every finding."""

    def __init__(self, kb: Optional[dict] = None):
        self.kb = kb or load()
        self._raw: dict = {}

    def _f(self, *a, **k) -> Finding:
        return Finding(*a, **k)

    def review_wall(self, wall: dict) -> List[Finding]:
        wid = str(wall.get('id', '?'))
        out: List[Finding] = []
        system = str(wall.get('fixing_system') or '')
        out += review_fixing_method(system, 'EXTERNAL', wid)
        inst = wall.get('installation') or {}
        components: List[str] = []
        try:
            from draftsman_core.fixing import get_assembly
            components = get_assembly(system).components if system else []
        except ValueError:
            pass
        uses_pins = any('pin' in c.lower() for c in components)
        t = wall.get('stone_thickness_mm')
        out += review_pinned_stone(t, uses_pins, target=wid)
        base = wall.get('base')
        if not base:
            out.append(self._f('STARTER_SUPPORT_DETAIL_MISSING', 'WARN', 'BOTTOM_COURSE_FIRST',
                               'No wall base data: the first course needs a starter (load-bearing) support detail.',
                               'لا توجد بيانات قاعدة الجدار: الصف الأول يحتاج تفصيلة دعم بداية.', wid))
        elif 'mortar_backfill_mm' not in base:
            out.append(self._f('FIRST_COURSE_MORTAR_NOT_STATED', 'INFO', 'FIRST_COURSE_MORTAR_BACKED',
                               'Mortar backing behind the first course / lowest zone is not stated; confirm whether it is specified.',
                               'ملء المونة خلف الصف الأول غير مذكور؛ أكد هل هو مطلوب في المشروع.', wid))
        if 'insulation_mm' in inst:
            out.append(self._f('ROCKWOOL_SPECIFIED', 'INFO', 'ROCKWOOL_ONLY_IF_SPECIFIED',
                               'Rockwool drawn because the project specifies it; keep the stone-side cavity open.',
                               'الصوف الصخري مرسوم لأنه محدد في المشروع؛ يبقى الفراغ أمام الحجر مفتوحاً.', wid))
        for name, kwargs in (('rail_system', review_rail_system), ('stone_edge', review_stone_edge)):
            data = wall.get(name)
            if isinstance(data, dict):
                out += kwargs(**{k: v for k, v in data.items() if k in kwargs.__code__.co_varnames}, target=wid)
        if isinstance(wall.get('fixings'), list):
            out += review_supports(wall['fixings'], wid)
        from .course import review_pin_use, review_wall_course
        out += review_wall_course(wall, self._raw)
        if uses_pins:
            p = wall.get('preferred_panel_width_mm')
            h = wall.get('max_panel_height_mm')
            area = p * h / 1e6 if _num(p) and _num(h) else None
            out += review_pin_use(self._raw.get('building_height_m'), area, True, wid)
        return out

    def review(self, raw: dict) -> dict:
        from .course import check_ordering, review_bottom_and_fire
        self._raw = raw
        findings: List[Finding] = []
        if raw.get('site_survey_returned') is False:
            findings += check_ordering(False, 'PROJECT')
        if _num(raw.get('slab_edges')) and _num(raw.get('fire_stops')):
            findings += review_bottom_and_fire(slab_edges=raw['slab_edges'], fire_stops=raw['fire_stops'], target='PROJECT')
        for wall in raw.get('walls', []):
            findings += self.review_wall(wall)
        if isinstance(raw.get('paving'), dict):
            p = raw['paving']
            findings += review_paving(**{k: v for k, v in p.items() if k in review_paving.__code__.co_varnames}, target='PAVING')
        if isinstance(raw.get('method_statement'), list):
            findings += check_sequence(raw['method_statement'], self.kb)
        holds = [self._f('DESIGN_LOADS_PENDING', 'INFO', 'DESIGN_LOADS',
                         'Dead load, wind pressure and suction, dynamic / impact load: fixing sizes DESIGN PENDING (structural engineer).',
                         'الأحمال (الذاتي، الرياح ضغطاً وسحباً، الديناميكية والصدمات): مقاسات التثبيت معلقة حتى يعتمدها الإنشائي.', 'PROJECT'),
                 self._f('ADJUSTMENT_ONLY_IF_CONFIRMED', 'INFO', 'TOLERANCE_ADJUSTMENT',
                         'Fixings need site-tolerance adjustment; show slots / channel adjustment only where project data confirms them.',
                         'التثبيتات تحتاج قابلية ضبط؛ تُرسم الفتحات المشقوقة أو ضبط القناة فقط إذا أكدتها بيانات المشروع.', 'PROJECT')]
        findings += holds
        any_insulation = any('insulation_mm' in (w.get('installation') or {}) for w in raw.get('walls', []))
        return dict(
            knowledge_version=self.kb['meta']['version'],
            blocked=any(f.severity == 'BLOCK' for f in findings),
            counts={s: sum(f.severity == s for f in findings) for s in SEVERITIES},
            findings=[asdict(f) for f in findings],
            installation_sequence=installation_sequence(any_insulation, self.kb),
            inspection_form=inspection_form(str(raw.get('id', ''))),
            package_review_form=package_review_form(),
        )


def review(raw: dict) -> dict:
    return DigitalEngineer().review(raw)


from .course import (assign_marks, check_change_order, check_ordering, cut_length_with_allowance,  # noqa: E402
                     mullion_install_check, package_review_form, parapet_anchor, review_adjustment,
                     review_anchor_type, review_back_anchor, review_bolt_set, review_bottom_and_fire,
                     review_bracket, review_build_up, review_corner_fixing, review_mullion_splice,
                     review_open_joint, review_panel_size, review_pin_use, review_post_installed_anchor,
                     review_short_slot, review_stone_material, stone_design_weight_kg_m2, wind_zones)
