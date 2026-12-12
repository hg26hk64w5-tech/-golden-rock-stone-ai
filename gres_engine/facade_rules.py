"""Knowledge from the reference videos, as code the drawing package uses.

Three kinds of rule, each citing its video and time:
- NOTE: written on the general-notes sheet (GN-01).
- INSPECTION: the site inspection checklist on GN-01.
- CHECK: a test on the project data that raises a warning. Warnings never block release on their
  own, never add a dimension and never change geometry; they tell the reviewer what the
  references say to look at.

Weights are computed only from a verified density (value, unit kg/m3, verified, source).
Numbers quoted from the videos are checks to question, not values to draw: the project
specification, the structural engineer and the local codes govern.
"""
import math
from dataclasses import dataclass

SOURCES = {
    'MANARA': ('Ventilated Facade System - Stone Cladding Brackets and Anchors (Manarat Al-Tanfeedh)',
               'https://www.youtube.com/watch?v=uubBX2lExvU'),
    'RAYCHEUNG': ('Stone cladding (Ray Cheung)', 'https://www.youtube.com/watch?v=5T2UYchtOmU'),
    'BCCE': ('External Stone Cladding with mechanical method (Building Construction | Civil Engineers)',
             'https://www.youtube.com/watch?v=8uw0NYscPbc'),
    'HANDASA': ('Mechanical stone installation method (Handasa wa Binaa)', 'https://www.youtube.com/watch?v=hQia7RcrMWE'),
    'SALAMA': ('Mechanical marble installation 2023 (Eng. Mohamed Salama)', 'https://www.youtube.com/watch?v=kIWucR_f9f0'),
    'TECTICONISM': ('Stone Shop Drawing (Tecticonism Studio)', 'https://www.youtube.com/watch?v=sdS6mknMxj4'),
    'CW_COURSE': ('Efficient Premium Course for Curtain Wall Designers (bilibili)', 'https://www.bilibili.com/video/BV1gCSkBZETM/'),
    'STEEL_GRID': ('Stone dry-hang and steel frame on the wall elevation (bilibili)', 'https://www.bilibili.com/video/BV1cP411a7qA/'),
    'CLIENT_P8': ('Client reference: Golden-Rock-Stone-AI-Preliminary-Details.pdf, page 8', 'project file'),
}


@dataclass(frozen=True)
class Rule:
    id: str
    kind: str      # NOTE | INSPECTION | CHECK
    source: str
    at: str        # time in the video (or page)
    text: str


RULES = [
    Rule('N-MECHANICAL', 'NOTE', 'RAYCHEUNG', '0:44-1:08',
         'External stone is mechanically fixed. Adhesive or wet (mortar) fixing alone is not accepted externally.'),
    Rule('N-PRECONDITIONS', 'NOTE', 'HANDASA', 'description',
         'Before any bracket: wall openings and gaps closed, wall plastered, waterproofing applied and continuous.'),
    Rule('N-BOTTOM-UP', 'NOTE', 'RAYCHEUNG', '1:24-2:25',
         'Install the bottom course first and work upwards; every course sits on a support below it.'),
    Rule('N-SUPPORT-RESTRAINT', 'NOTE', 'SALAMA', '0:46-1:01',
         'Each stone is supported from below and restrained from above against overturning. Set bracket legs level before tightening.'),
    Rule('N-LOADS', 'NOTE', 'RAYCHEUNG', '3:04-3:29',
         'Structural engineer to verify dead load, wind pressure and suction, and impact load for every fixing and anchor.'),
    Rule('N-TOLERANCE', 'NOTE', 'RAYCHEUNG', '2:34-2:49',
         'Fixings allow for site tolerance (slotted holes or channel adjustment); adjustment is drawn only where project data confirms it.'),
    Rule('N-GROOVE', 'NOTE', 'SALAMA', '1:05-1:26',
         'Stone grooves are cut narrow and straight with a groove cutter, never widened with an angle grinder. Anchor about half into the stone, groove filled with the approved adhesive.'),
    Rule('N-MOCKUP', 'NOTE', 'BCCE', '1:19',
         'A mock-up panel is installed and approved before production.'),
    Rule('N-BASE-MORTAR', 'NOTE', 'HANDASA', 'description',
         'Lowest course backed with mortar against impact only where the project specifies it.'),
    Rule('N-ORDER', 'NOTE', 'CW_COURSE', 'ep. 22',
         'Nothing is ordered before the site survey is returned. Stone can be shortened, never lengthened.'),
    Rule('N-BOLTSET', 'NOTE', 'CW_COURSE', 'ep. 11-12',
         'Every bolt set: nut, spring washer and flat washers. Isolate contact between different metals.'),
    Rule('N-SCALE', 'NOTE', 'CLIENT_P8', 'general notes',
         'Do not scale. Dimensions in mm, levels in m. Site dimensions verified before production.'),
    Rule('I-MEMBRANE', 'INSPECTION', 'MANARA', '6:19-7:44',
         'Waterproofing membrane continuous and undamaged at every anchor.'),
    Rule('I-PLUMB', 'INSPECTION', 'MANARA', '6:19-7:44',
         'Frame plumb and level: strings along each row and over the full height.'),
    Rule('I-TIGHT', 'INSPECTION', 'MANARA', '6:19-7:44',
         'All nuts and hooks tight; panels do not move when pushed.'),
    Rule('I-JOINTS', 'INSPECTION', 'MANARA', '6:19-7:44',
         'Joints equal, aligned and fully sealed.'),
    Rule('I-ASBUILT', 'INSPECTION', 'MANARA', '6:19-7:44',
         'Installed as per the approved shop drawings; deviations recorded.'),
    Rule('C-BASE', 'CHECK', 'RAYCHEUNG', '1:24-2:25',
         'WALL_BASE_DETAIL_MISSING: every wall needs a starter support under its first course.'),
    Rule('C-TOP', 'CHECK', 'CW_COURSE', 'ep. 9',
         'TOP_CLOSURE_DETAIL_MISSING: every wall needs a top closure (crown, coping or parapet) detail.'),
    Rule('C-TYPICAL', 'CHECK', 'CW_COURSE', 'ep. 10-11',
         'TYPICAL_SECTIONS_MISSING: the typical vertical and horizontal sections fix the build-up; every other detail follows them.'),
    Rule('C-GROOVE-DEPTH', 'CHECK', 'CW_COURSE', 'ep. 11',
         'GROOVE_SHALLOWER_THAN_15MM: short-slot grooves are at least 15 mm deep in that practice; confirm with the engineer.'),
    Rule('C-ANCHOR-THICK', 'CHECK', 'CW_COURSE', 'ep. 11',
         'ANCHOR_THINNER_THAN_3MM: stainless anchors at least 3 mm (aluminium 4 mm) in that practice; confirm with the engineer.'),
    Rule('C-FIRESTOP', 'CHECK', 'CW_COURSE', 'ep. 10-12',
         'FIRE_STOP_MISSING_AT_LEVEL: a fire and smoke stop closes the cavity at every slab edge inside the facade.'),
    Rule('C-THIN', 'CHECK', 'CW_COURSE', 'ep. 10-11',
         'STONE_THINNER_THAN_25MM: external dry-fixed stone below 25 mm needs the engineer\'s explicit acceptance.'),
    Rule('C-WIDE', 'CHECK', 'CW_COURSE', 'ep. 12',
         'PANEL_WIDTH_OVER_800MM: widths above about 800 mm raise stone cost sharply; confirm with the supplier.'),
    Rule('C-PIN-AREA', 'CHECK', 'CW_COURSE', 'ep. 11',
         'PANEL_OVER_1M2: pin (dowel) anchors only suit panels up to 1 m2 on low buildings; use channel or undercut anchors.'),
    Rule('C-WEIGHT', 'CHECK', 'MANARA', '5:38-6:19',
         'STONE_DENSITY_MISSING: panel weight = length x width x thickness x density; weights need a verified density.'),
]
_BY_ID = {r.id: r for r in RULES}


def _density(wall):
    d = wall.get('stone_density_kg_m3')
    if not isinstance(d, dict) or d.get('verified') is not True or d.get('unit') != 'kg/m3':
        return None
    v = d.get('value')
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
        return None
    if not isinstance(d.get('source'), str) or not d['source'].strip():
        return None
    return float(v)


def _warn(rule_id, wall_id=None, detail=None):
    r = _BY_ID[rule_id]
    code = r.text.split(':', 1)[0]
    return dict(code=code, rule=r.id, wall_id=wall_id, source=r.source, at=r.at,
                text=r.text.split(':', 1)[1].strip(), detail=detail)


def review(raw, detail_package):
    """Source-cited warnings + panel weights. Adds weight_kg to panel rows and panel_weight_kg to
    stone types in place when every wall involved has a verified density."""
    warnings = []
    sides = {}
    for d in detail_package['details']:
        sides.setdefault(d['wall_id'], set()).add(d['side'])
    for w in sorted(raw.get('walls', []), key=lambda w: w.get('elevation', '')):
        have = sides.get(w['id'], set())
        if 'WALL_BASE' not in have:
            warnings.append(_warn('C-BASE', w['id']))
        if not {'TYPICAL_VERTICAL', 'TYPICAL_HORIZONTAL'} <= have:
            warnings.append(_warn('C-TYPICAL', w['id']))
        if 'WALL_CROWN' not in have:
            warnings.append(_warn('C-TOP', w['id']))
        stops = [f['level_mm']['value'] for f in w.get('fire_stops', []) if isinstance(f, dict)
                 and isinstance(f.get('level_mm'), dict) and isinstance(f['level_mm'].get('value'), (int, float))]
        for lv in raw.get('levels', []):
            y = lv.get('y_mm') if isinstance(lv, dict) else None
            if isinstance(y, (int, float)) and 0 < y < w.get('height', 0) and not any(abs(y - s) < 1 for s in stops):
                warnings.append(_warn('C-FIRESTOP', w['id'], f"{lv.get('name', '')} +{y:g}"))
        ef = w.get('edge_fixing') if isinstance(w.get('edge_fixing'), dict) else {}
        num = lambda f: ef[f]['value'] if isinstance(ef.get(f), dict) and ef[f].get('verified') is True and isinstance(ef[f].get('value'), (int, float)) else None
        if num('groove_depth_mm') is not None and num('groove_depth_mm') < 15:
            warnings.append(_warn('C-GROOVE-DEPTH', w['id'], f"{num('groove_depth_mm'):g} mm"))
        if num('anchor_thickness_mm') is not None and num('anchor_thickness_mm') < 3:
            warnings.append(_warn('C-ANCHOR-THICK', w['id'], f"{num('anchor_thickness_mm'):g} mm"))
        if w.get('stone_thickness_mm', 0) < 25:
            warnings.append(_warn('C-THIN', w['id'], f"{w['stone_thickness_mm']:g} mm"))
    for wall_id in sorted({p['wall_id'] for p in detail_package['panels']}):
        rows = [p for p in detail_package['panels'] if p['wall_id'] == wall_id]
        wide = [p for p in rows if p['width_mm'] > 800 + 1e-6]
        if wide:
            warnings.append(_warn('C-WIDE', wall_id, f"{len(wide)} panels, widest {max(p['width_mm'] for p in wide):g} mm"))
        big = [p for p in rows if p['area_m2'] > 1 + 1e-9]
        if big:
            warnings.append(_warn('C-PIN-AREA', wall_id, f"{len(big)} panels over 1 m2"))
    dens = {w['id']: _density(w) for w in raw.get('walls', [])}
    missing = []
    total = None
    if detail_package['panels'] and all(dens.get(p['wall_id']) for p in detail_package['panels']):
        for p in detail_package['panels']:
            p['weight_kg'] = p['area_m2'] * p['thickness_mm'] / 1000 * dens[p['wall_id']]
        total = sum(p['weight_kg'] for p in detail_package['panels'])
        by_id = {p['panel_id']: p for p in detail_package['panels']}
        for t in detail_package['stone_types']:
            ws = {round(by_id[i]['weight_kg'], 6) for i in t['panel_ids']}
            t['panel_weight_kg'] = ws.pop() if len(ws) == 1 else None
    elif detail_package['panels']:
        missing.append('stone_density_kg_m3')
        warnings.append(_warn('C-WEIGHT'))
    elif not raw.get('walls'):
        pass
    notes = [r for r in RULES if r.kind == 'NOTE']
    return dict(warnings=warnings, missing=missing, total_weight_kg=total,
                notes=[dict(id=r.id, text=r.text, source=r.source, at=r.at) for r in notes],
                inspection=[dict(id=r.id, text=r.text, source=r.source, at=r.at) for r in RULES if r.kind == 'INSPECTION'])


def annotate_general_notes(doc, facade_review, package=None):
    """GN-01: numbered general notes, inspection checklist, project warnings and the sources.
    package: the detail package, for the title block (sheet_info)."""
    if 'GR-GENERAL-NOTE' not in doc.layers:
        doc.layers.add('GR-GENERAL-NOTE', color=7)
    lay = doc.layouts.new('GN-01')
    lay.page_setup(size=(420, 297), margins=(10, 10, 10, 10))
    from project_details import _a3_title_block
    _a3_title_block(lay, package or {}, 'GENERAL NOTES AND SITE INSPECTION', '-')
    at = {'layer': 'GR-GENERAL-NOTE'}
    floor = 34 if (package or {}).get('sheet_info', {}).get('style') == 'DQ' else 0   # DQ: title strip along the bottom
    keys = sorted({n['source'] for n in facade_review['notes'] + facade_review['inspection']} |
                  {w['source'] for w in facade_review['warnings']}, key=list(SOURCES).index)
    ref = {k: f'[{i}]' for i, k in enumerate(keys, 1)}
    lay.add_text('GENERAL NOTES', height=5, dxfattribs={**at, 'insert': (0, 268)})
    lay.add_text('FROM REFERENCE SITE PRACTICE - PROJECT SPECIFICATION AND ENGINEER GOVERN', height=2.5,
                 dxfattribs={'insert': (0, 262), 'layer': 'GR-SECTION-RFI'})

    def column(x, y, title, items, width=190):
        lay.add_text(title, height=3.5, dxfattribs={**at, 'insert': (x, y)})
        y -= 7
        for n, item in enumerate(items, 1):
            text = f"{n}. {item['text'].upper()} {ref[item['source']]}"
            lines = max(1, math.ceil(len(text) * 2.2 * 0.9 / width))
            lay.add_mtext(text, dxfattribs={**at, 'insert': (x, y), 'char_height': 1.8, 'width': width})
            y -= lines * 3.6 + 2
        return y

    column(0, 252, 'GENERAL NOTES', facade_review['notes'])
    y = column(205, 252, 'SITE INSPECTION CHECKLIST', facade_review['inspection'], width=195)
    warns = facade_review['warnings']
    room = int((y - 15 - (floor + 12 + 4.2 * len(keys))) // 4.5)   # warning lines that fit above the sources
    shown = warns[:max(0, min(10, room - 1 if len(warns) > room else room))]
    lay.add_text(f'PROJECT REVIEW WARNINGS ({len(warns)})', height=3.5, dxfattribs={**at, 'insert': (205, y - 4)})
    y -= 11
    for w in shown:
        line = f"{w['code']}{' - ' + w['wall_id'] if w['wall_id'] else ''}{' - ' + w['detail'] if w['detail'] else ''} {ref[w['source']]}"
        lay.add_mtext(line, dxfattribs={'insert': (205, y), 'char_height': 1.8, 'width': 195, 'layer': 'GR-SECTION-RFI'})
        y -= 4.5
    if len(warns) > len(shown):
        lay.add_text(f'... {len(warns) - len(shown)} more in facade_review.warnings', height=1.8,
                     dxfattribs={'insert': (205, y), 'layer': 'GR-SECTION-RFI'})
    lay.add_text('SOURCES', height=3.5, dxfattribs={**at, 'insert': (0, floor + 8 + 4.2 * len(keys))})
    for n, k in enumerate(keys):
        title, url = SOURCES[k]
        lay.add_text(f'{ref[k]} {title} - {url}', height=1.8,
                     dxfattribs={**at, 'insert': (0, floor + 4 + 4.2 * (len(keys) - 1 - n))})
