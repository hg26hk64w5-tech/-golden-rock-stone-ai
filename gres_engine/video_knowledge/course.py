"""Checks and calculations from the stone episodes of the 28-episode Chinese facade course
(V-CWCOURSE in videos.json). Chinese practice (JGJ 102 / JGJ 133): every figure only flags a
value for the engineer's review (WARN); it never becomes a drawn value. A BLOCK is used only
for a broken principle (e.g. a corner held by glue alone). Missing inputs are skipped, never
assumed. Each finding cites its lesson and episodes.
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence

from . import Finding, _num, _typ


def _w(code, lesson, en, ar, target='', severity='WARN'):
    return Finding(code, severity, lesson, en, ar, target)


# ---------------------------------------------------------------- stone and edge working

def review_stone_material(thickness_mm=None, water_absorption_pct=None, stone_type=None, finish=None,
                          sealed_faces=None, target: str = '') -> List[Finding]:
    v = _typ('STONE_MATERIAL')
    out = []
    t_min = v['stone_min_mm'] + (v['flamed_extra_mm'] if finish and 'FLAME' in str(finish).upper() else 0)
    if _num(thickness_mm) and thickness_mm < t_min:
        out.append(_w('STONE_THIN_COURSE', 'STONE_MATERIAL',
                      f'Stone {thickness_mm:g} mm < {t_min:g} mm (course practice{", flamed +3 mm" if t_min > v["stone_min_mm"] else ""}).',
                      f'الحجر {thickness_mm:g} مم أقل من {t_min:g} مم (ممارسة الدورة{"، المحروق +3 مم" if t_min > v["stone_min_mm"] else ""}).', target))
    if _num(water_absorption_pct) and stone_type and 'GRANITE' in str(stone_type).upper() and water_absorption_pct >= v['granite_absorption_max_pct']:
        out.append(_w('GRANITE_ABSORPTION', 'STONE_MATERIAL',
                      f'Granite water absorption {water_absorption_pct:g}% (should be < {v["granite_absorption_max_pct"]}%).',
                      f'امتصاص الجرانيت {water_absorption_pct:g}% (يجب أقل من {v["granite_absorption_max_pct"]}%).', target))
    if _num(sealed_faces) and sealed_faces < v['sealed_faces_min']:
        out.append(_w('STONE_FACES_NOT_SEALED', 'STONE_MATERIAL', f'Only {sealed_faces:g} faces sealed; seal 5-6 faces.',
                      f'تم عزل {sealed_faces:g} أوجه فقط؛ يجب عزل 5-6 أوجه.', target))
    return out


def review_short_slot(stone_thickness_mm=None, slot_length_mm=None, slot_depth_mm=None, slot_width_mm=None,
                      anchor_material=None, anchor_thickness_mm=None, edge_distance_mm=None, target: str = '') -> List[Finding]:
    v = _typ('SHORT_SLOT_ANCHOR')
    out = []
    L = 'SHORT_SLOT_ANCHOR'
    if _num(slot_length_mm) and slot_length_mm < v['slot_length_min_mm']:
        out.append(_w('SLOT_SHORT', L, f'Slot length {slot_length_mm:g} < {v["slot_length_min_mm"]} mm.', f'طول المجرى {slot_length_mm:g} أقل من {v["slot_length_min_mm"]} مم.', target))
    if _num(slot_depth_mm) and slot_depth_mm < v['slot_depth_min_mm']:
        out.append(_w('SLOT_SHALLOW', L, f'Slot depth {slot_depth_mm:g} < {v["slot_depth_min_mm"]} mm.', f'عمق المجرى {slot_depth_mm:g} أقل من {v["slot_depth_min_mm"]} مم.', target))
    if _num(slot_width_mm) and not v['slot_width_min_mm'] <= slot_width_mm <= v['slot_width_max_mm']:
        out.append(_w('SLOT_WIDTH', L, f'Slot width {slot_width_mm:g} mm outside 6-7 mm.', f'عرض المجرى {slot_width_mm:g} مم خارج 6-7 مم.', target))
    if _num(slot_width_mm) and _num(stone_thickness_mm) and slot_width_mm >= stone_thickness_mm / 2:
        out.append(_w('SLOT_TOO_WIDE_FOR_STONE', L, f'Slot {slot_width_mm:g} mm leaves less than a quarter of the {stone_thickness_mm:g} mm stone each side.',
                      f'المجرى {slot_width_mm:g} مم يترك أقل من ربع سماكة الحجر {stone_thickness_mm:g} مم من كل جهة.', target, 'BLOCK'))
    if _num(anchor_thickness_mm) and anchor_material:
        m = str(anchor_material).upper()
        need = v['anchor_al_min_mm'] if m.startswith('AL') else v['anchor_ss_min_mm'] if ('STAINLESS' in m or m.startswith('SS')) else None
        if need and anchor_thickness_mm < need:
            out.append(_w('ANCHOR_THIN', L, f'{m} anchor {anchor_thickness_mm:g} mm < {need} mm.', f'مرساة {m} سماكتها {anchor_thickness_mm:g} مم أقل من {need} مم.', target))
    if _num(edge_distance_mm):
        lo = max(v['edge_min_mm'], v['edge_min_ratio_t'] * stone_thickness_mm) if _num(stone_thickness_mm) else v['edge_min_mm']
        if not lo <= edge_distance_mm <= v['edge_max_mm']:
            out.append(_w('SLOT_EDGE_DISTANCE', L, f'Slot edge distance {edge_distance_mm:g} mm outside {lo:g}-{v["edge_max_mm"]} mm.',
                          f'بعد المجرى عن الطرف {edge_distance_mm:g} مم خارج {lo:g}-{v["edge_max_mm"]} مم.', target))
    return out


def review_back_anchor(stone_thickness_mm=None, bolt=None, hole_depth_mm=None, edge_distance_mm=None,
                       spacing_mm=None, target: str = '') -> List[Finding]:
    v = _typ('BACK_ANCHOR')
    L = 'BACK_ANCHOR'
    out = []
    t = stone_thickness_mm if _num(stone_thickness_mm) else None
    if _num(hole_depth_mm):
        need = [t / 2] if t else []
        b = str(bolt or '').upper()
        if b == 'M6':
            need.append(v['m6_depth_min_mm'])
        elif b == 'M8':
            need.append(v['m8_depth_min_mm'])
        if need and hole_depth_mm < max(need):
            out.append(_w('BACK_ANCHOR_SHALLOW', L, f'Hole depth {hole_depth_mm:g} < {max(need):g} mm.', f'عمق الثقب {hole_depth_mm:g} أقل من {max(need):g} مم.', target))
        if t and t - hole_depth_mm < v['remaining_min_mm']:
            out.append(_w('BACK_ANCHOR_THROUGH_RISK', L, f'Only {t - hole_depth_mm:g} mm stone left behind the hole (min {v["remaining_min_mm"]}).',
                          f'يبقى {t - hole_depth_mm:g} مم فقط خلف الثقب (الحد الأدنى {v["remaining_min_mm"]}).', target, 'BLOCK' if t - hole_depth_mm <= 0 else 'WARN'))
    if _num(edge_distance_mm):
        lo = v['edge_min_ratio_t'] * t if t else 0
        if edge_distance_mm < lo or edge_distance_mm > v['edge_max_mm']:
            out.append(_w('BACK_ANCHOR_EDGE', L, f'Edge distance {edge_distance_mm:g} mm outside {lo:g}-{v["edge_max_mm"]} mm.',
                          f'البعد عن الطرف {edge_distance_mm:g} مم خارج {lo:g}-{v["edge_max_mm"]} مم.', target))
    if _num(spacing_mm) and spacing_mm > v['spacing_max_mm']:
        out.append(_w('BACK_ANCHOR_SPACING', L, f'Spacing {spacing_mm:g} > {v["spacing_max_mm"]} mm.', f'المسافة بين البراغي {spacing_mm:g} أكبر من {v["spacing_max_mm"]} مم.', target))
    return out


def review_pin_use(building_height_m=None, panel_area_m2=None, uses_pins=True, target: str = '') -> List[Finding]:
    if not uses_pins:
        return []
    v = _typ('PIN_LIMITS')
    out = []
    if _num(building_height_m) and building_height_m >= v['max_height_m']:
        out.append(_w('PINS_ON_TALL_BUILDING', 'PIN_LIMITS', f'Pins on a {building_height_m:g} m building (course: under {v["max_height_m"]} m only).',
                      f'مسامير على مبنى ارتفاعه {building_height_m:g} م (الدورة: أقل من {v["max_height_m"]} م فقط).', target))
    if _num(panel_area_m2) and panel_area_m2 > v['max_panel_m2']:
        out.append(_w('PINS_ON_LARGE_PANEL', 'PIN_LIMITS', f'Pinned panel {panel_area_m2:.2f} m2 > {v["max_panel_m2"]} m2.',
                      f'لوح بمسامير مساحته {panel_area_m2:.2f} م2 أكبر من {v["max_panel_m2"]} م2.', target))
    return out


def review_anchor_type(anchor_type=None, target: str = '') -> List[Finding]:
    a = str(anchor_type or '').upper()
    if any(k in a for k in ('BUTTERFLY', 'TRAPEZOID')):
        return [_w('ANCHOR_TYPE_BEING_BANNED', 'INDEPENDENT_PANEL_ANCHORS', f'{a} anchors tie panels together and are being banned; prefer SE-type anchors.',
                   f'مرابط {a} تربط الألواح ببعضها وفي طريقها للمنع؛ الأفضل مرابط SE.', target)]
    return []


def review_corner_fixing(method=None, target: str = '') -> List[Finding]:
    m = str(method or '').upper()
    if m and any(k in m for k in ('GLUE', 'ADHESIVE', 'EPOXY')) and not any(k in m for k in ('PIN', 'BOLT', 'MECHANICAL', 'ANCHOR')):
        return [_w('CORNER_GLUED_ONLY', 'CORNERS_MECHANICAL', 'Corner piece held by glue only; fix it mechanically (pins / back-bolts).',
                   'قطعة الزاوية ملصوقة فقط؛ يجب تثبيتها ميكانيكياً (مسامير/براغي خلفية).', target, 'BLOCK')]
    return []


def review_open_joint(open_joints=False, rain_screen=None, target: str = '') -> List[Finding]:
    if not open_joints:
        return []
    r = str(rain_screen or '').upper()
    if not r:
        return [_w('OPEN_JOINT_NO_RAIN_SCREEN', 'OPEN_JOINT_RAIN_SCREEN', 'Open joints without a rear rain screen.', 'فواصل مفتوحة بدون حاجز مطر خلفي.', target)]
    if 'GALV' in r:
        return [_w('RAIN_SCREEN_GALVANISED', 'OPEN_JOINT_RAIN_SCREEN', 'Galvanised rain screen corrodes; use 2 mm aluminium.', 'حاجز المطر المجلفن يصدأ؛ استخدم ألمنيوم 2 مم.', target)]
    return []


# ---------------------------------------------------------------- fixings, brackets, anchors

def review_bolt_set(parts: Iterable[str] = (), metals: Iterable[str] = (), isolation=None, target: str = '') -> List[Finding]:
    have = {str(p).upper() for p in parts}
    out = []
    if have:
        missing = [p for p in ('NUT', 'SPRING_WASHER', 'FLAT_WASHER_X2') if p not in have]
        if missing:
            out.append(_w('BOLT_SET_INCOMPLETE', 'BOLT_SET_AND_ISOLATION', 'Bolt set missing: ' + ', '.join(missing) + '.',
                          'طقم البراغي ينقصه: ' + '، '.join(missing) + '.', target))
    m = {str(x).upper() for x in metals}
    if any(x.startswith('AL') for x in m) and any('STEEL' in x and 'STAINLESS' not in x for x in m) and not isolation:
        out.append(_w('BIMETALLIC_NO_ISOLATION', 'BOLT_SET_AND_ISOLATION', 'Steel and aluminium in contact without isolation pads.',
                      'حديد وألمنيوم متلامسان بدون عازل.', target))
    return out


def review_adjustment(up_down_mm=None, in_out_mm=None, left_right=None, target: str = '') -> List[Finding]:
    """Three-direction adjustment must exist; the course figures are examples, so only absence is flagged."""
    out = []
    for name, val, ar in (('UP_DOWN', up_down_mm, 'أعلى/أسفل'), ('IN_OUT', in_out_mm, 'داخل/خارج'), ('LEFT_RIGHT', left_right, 'يمين/يسار')):
        if val in (None, 0, False):
            out.append(_w(f'NO_{name}_ADJUSTMENT', 'THREE_WAY_ADJUSTMENT', f'No {name.replace("_", "/").lower()} adjustment stated.',
                          f'لا يوجد ضبط {ar} محدد.', target, 'INFO'))
    return out


def review_bracket(material=None, thickness_mm=None, bolts=None, bolt_size=None, target: str = '') -> List[Finding]:
    v = _typ('BRACKETS_AND_ANCHORS')
    L = 'BRACKETS_AND_ANCHORS'
    out = []
    m = str(material or '').upper()
    need = v['al_bracket_min_mm'] if m.startswith('AL') else v['steel_bracket_min_mm'] if 'STEEL' in m else None
    if need and _num(thickness_mm) and thickness_mm < need:
        out.append(_w('BRACKET_THIN', L, f'{m} bracket {thickness_mm:g} mm < {need} mm.', f'كانة {m} سماكتها {thickness_mm:g} مم أقل من {need} مم.', target))
    if _num(bolts) and bolts < v['bolts_min']:
        out.append(_w('BRACKET_FEW_BOLTS', L, f'{bolts:g} bolt(s) per bracket; at least {v["bolts_min"]}.', f'{bolts:g} برغي للكانة؛ الحد الأدنى {v["bolts_min"]}.', target))
    size = _m_size(bolt_size)
    if size is not None and size < v['bolt_min_m']:
        out.append(_w('BRACKET_BOLT_SMALL', L, f'Bolt M{size:g} < M{v["bolt_min_m"]}.', f'البرغي M{size:g} أصغر من M{v["bolt_min_m"]}.', target))
    return out


def _m_size(b) -> Optional[float]:
    s = str(b or '').upper().lstrip('M')
    try:
        return float(s) if s else None
    except ValueError:
        return None


def review_post_installed_anchor(anchor_type=None, per_point=None, size=None, pull_out_test=None,
                                 design_load_kn=None, ultimate_kn=None, embed_plate_mm=None, target: str = '') -> List[Finding]:
    v = _typ('BRACKETS_AND_ANCHORS')
    L = 'BRACKETS_AND_ANCHORS'
    out = []
    if anchor_type and 'CHEM' in str(anchor_type).upper():
        out.append(_w('CHEMICAL_ANCHOR', L, 'Chemical anchors lose strength with heat; mechanical expansion anchors preferred (fire review).',
                      'الأنكورات الكيميائية تضعف بالحرارة؛ الميكانيكية أفضل (مراجعة الحريق).', target))
    if _num(per_point) and per_point < v['anchors_min']:
        out.append(_w('FEW_ANCHORS_PER_POINT', L, f'{per_point:g} anchor(s) per point; at least {v["anchors_min"]}.', f'{per_point:g} أنكور لكل نقطة؛ الحد الأدنى {v["anchors_min"]}.', target))
    s = _m_size(size)
    if s is not None and s < v['bolt_min_m']:
        out.append(_w('ANCHOR_SMALL', L, f'Anchor M{s:g} < M{v["bolt_min_m"]}.', f'الأنكور M{s:g} أصغر من M{v["bolt_min_m"]}.', target))
    if pull_out_test is False:
        out.append(_w('NO_PULL_OUT_TEST', L, 'No site pull-out test planned.', 'لا يوجد اختبار سحب في الموقع.', target))
    if _num(design_load_kn) and _num(ultimate_kn) and ultimate_kn > 0 and design_load_kn / ultimate_kn > v['design_to_ultimate_max']:
        out.append(_w('ANCHOR_UTILISATION', L, f'Design load is {design_load_kn / ultimate_kn:.0%} of ultimate (max 50%).',
                      f'الحمل التصميمي {design_load_kn / ultimate_kn:.0%} من الحمل الأقصى (الحد 50%).', target))
    if _num(embed_plate_mm) and embed_plate_mm < v['embed_plate_min_mm']:
        out.append(_w('EMBED_PLATE_THIN', L, f'Embed plate {embed_plate_mm:g} < {v["embed_plate_min_mm"]} mm.', f'الصفيحة المزروعة {embed_plate_mm:g} أقل من {v["embed_plate_min_mm"]} مم.', target))
    return out


def review_mullion_splice(gap_mm=None, spigot_mm=None, galvanised_after_fabrication=None, target: str = '') -> List[Finding]:
    v = _typ('MULLION_SPLICE_AND_GALVANISING')
    L = 'MULLION_SPLICE_AND_GALVANISING'
    out = []
    if _num(gap_mm) and gap_mm < v['splice_gap_mm']:
        out.append(_w('SPLICE_GAP_SMALL', L, f'Splice gap {gap_mm:g} < {v["splice_gap_mm"]} mm.', f'فاصل الوصلة {gap_mm:g} أقل من {v["splice_gap_mm"]} مم.', target))
    if _num(spigot_mm) and spigot_mm < v['spigot_stone_min_mm']:
        out.append(_w('SPIGOT_SHORT', L, f'Spigot {spigot_mm:g} < {v["spigot_stone_min_mm"]} mm (steel-frame stone).', f'القطعة الداخلية {spigot_mm:g} أقل من {v["spigot_stone_min_mm"]} مم.', target))
    if galvanised_after_fabrication is False:
        out.append(_w('SITE_CUT_AFTER_GALV', L, 'Steel cut/drilled after galvanising; cut and drill before hot-dip galvanising.',
                      'الحديد يُقص/يُثقب بعد الجلفنة؛ يجب القص والثقب قبل الجلفنة على الساخن.', target))
    return out


# ---------------------------------------------------------------- nodes, grid, closures

def review_build_up(standoff_mm=None, steel_to_structure_mm=None, target: str = '') -> List[Finding]:
    v = _typ('STANDOFF_AND_STEEL_CLEARANCE')
    out = []
    if _num(steel_to_structure_mm) and steel_to_structure_mm < v['steel_to_structure_min_mm']:
        out.append(_w('STEEL_TOO_CLOSE', 'STANDOFF_AND_STEEL_CLEARANCE', f'Steel {steel_to_structure_mm:g} mm off the structure (about {v["steel_to_structure_min_mm"]} min).',
                      f'الحديد على بعد {steel_to_structure_mm:g} مم من الهيكل (الحد حوالي {v["steel_to_structure_min_mm"]}).', target))
    if _num(standoff_mm) and not v['standoff_min_mm'] <= standoff_mm <= v['standoff_max_mm']:
        out.append(_w('STANDOFF_UNUSUAL', 'STANDOFF_AND_STEEL_CLEARANCE', f'Standoff {standoff_mm:g} mm outside the usual 200-300 mm of a steel-frame system; confirm the node.',
                      f'المسافة {standoff_mm:g} مم خارج المعتاد 200-300 مم لنظام الهيكل الحديدي؛ أكد العقدة.', target, 'INFO'))
    return out


def review_bottom_and_fire(bottom_clearance_mm=None, slab_edges=None, fire_stops=None, target: str = '') -> List[Finding]:
    v = _typ('BOTTOM_TOP_CLOSURES')
    out = []
    if _num(bottom_clearance_mm) and bottom_clearance_mm < v['bottom_clearance_mm']:
        out.append(_w('BOTTOM_CLEARANCE_SMALL', 'BOTTOM_TOP_CLOSURES', f'Bottom of facade {bottom_clearance_mm:g} mm off the slab/ground (about {v["bottom_clearance_mm"]}).',
                      f'أسفل الواجهة على بعد {bottom_clearance_mm:g} مم من البلاطة/الأرض (حوالي {v["bottom_clearance_mm"]}).', target))
    if _num(slab_edges) and _num(fire_stops) and fire_stops < slab_edges:
        out.append(_w('FIRE_STOP_MISSING', 'BOTTOM_TOP_CLOSURES', f'{slab_edges - fire_stops:g} slab edge(s) without a fire / smoke stop.',
                      f'{slab_edges - fire_stops:g} حافة بلاطة بدون عازل حريق/دخان.', target, 'BLOCK'))
    return out


def review_panel_size(width_mm, height_mm, target: str = '') -> List[Finding]:
    v = _typ('PANEL_GRID')
    out = []
    if _num(width_mm) and width_mm > v['width_cost_mm']:
        out.append(_w('PANEL_WIDTH_COST', 'PANEL_GRID', f'Panel width {width_mm:g} mm > {v["width_cost_mm"]} mm raises stone cost sharply.',
                      f'عرض اللوح {width_mm:g} مم أكبر من {v["width_cost_mm"]} مم يرفع تكلفة الحجر كثيراً.', target, 'INFO'))
    if _num(width_mm) and _num(height_mm) and min(width_mm, height_mm) > 0:
        r = max(width_mm, height_mm) / min(width_mm, height_mm)
        if r > 2 * v['ratio']:  # far slenderer than the ~2:3 the course recommends
            out.append(_w('PANEL_PROPORTION', 'PANEL_GRID', f'Panel proportion 1:{r:.2f}; about 2:3 reads well.', f'نسبة اللوح 1:{r:.2f}؛ حوالي 2:3 أفضل بصرياً.', target, 'INFO'))
    return out


def parapet_anchor(parapet_thickness_mm) -> Dict[str, object]:
    """Anchor choice by parapet thickness (course): >= 200 expansion; 100-150 through-bolts; else RFI."""
    v = _typ('PARAPET_ANCHOR')
    if not _num(parapet_thickness_mm) or parapet_thickness_mm <= 0:
        raise ValueError('parapet thickness must be a measured positive value (site survey)')
    if parapet_thickness_mm >= v['expansion_min_mm']:
        choice = 'EXPANSION_ANCHOR'
    elif v['through_min_mm'] <= parapet_thickness_mm <= v['through_max_mm']:
        choice = 'THROUGH_BOLT'
    else:
        choice = 'RFI_ENGINEER_TO_DECIDE'
    from . import citations
    return dict(parapet_thickness_mm=parapet_thickness_mm, anchor=choice, sources=citations('PARAPET_ANCHOR'))


# ---------------------------------------------------------------- calculations

def stone_design_weight_kg_m2(thickness_mm: float, density_t_m3: Optional[float] = None) -> float:
    """Self-weight per m2 for design: t x density (course: 2.8 t/m3 -> 25 mm about 70 kg/m2)."""
    if not _num(thickness_mm) or thickness_mm <= 0:
        raise ValueError('stone thickness must be a positive number in mm')
    rho = density_t_m3 if density_t_m3 is not None else _typ('STONE_DESIGN_WEIGHT')['density_t_m3']
    return round(thickness_mm / 1000 * rho * 1000, 2)


def wind_zones(building_height_m: float, building_width_m: float, basic_pressure_kpa: float) -> Dict[str, object]:
    """Course method: corner zone width = min(2H/5, B/5); shape factors wall 1.0 / corner 1.4 /
    soffit 2.0; design pressure not below 1.0 kPa. The basic pressure comes from the project's
    wind study / local code, never assumed."""
    for x in (building_height_m, building_width_m, basic_pressure_kpa):
        if not _num(x) or x <= 0:
            raise ValueError('height, width and basic wind pressure must be positive project values')
    v = _typ('WIND_ZONES')
    corner = min(2 * building_height_m / 5, building_width_m / 5)
    zones = {}
    for name, k in (('WALL', v['shape_wall']), ('CORNER', v['shape_corner']), ('SOFFIT', v['shape_soffit'])):
        p = basic_pressure_kpa * k
        zones[name] = dict(shape_factor=k, pressure_kpa=round(max(p, v['min_kpa']), 3), raised_to_minimum=p < v['min_kpa'])
    from . import citations
    return dict(corner_zone_width_m=round(corner, 3), zones=zones, sources=citations('WIND_ZONES'),
                note='Course (Chinese) method for checking; the structural engineer and local code govern.')


def assign_marks(items: Sequence[dict], keys: Sequence[str], prefix: str) -> List[dict]:
    """Same mark only when every key matches (size, edge working, fixing / length, machining)."""
    groups: Dict[tuple, str] = {}
    out = []
    for it in items:
        missing = [k for k in keys if k not in it]
        if missing:
            raise ValueError(f'item {it.get("id")} lacks {missing}: cannot mark without them')
        sig = tuple(_norm(it[k]) for k in keys)
        if sig not in groups:
            groups[sig] = f'{prefix}-{len(groups) + 1:02d}'
        out.append(dict(it, mark=groups[sig]))
    return out


def _norm(v):
    if isinstance(v, float):
        return round(v, 3)
    if isinstance(v, (list, tuple, set)):
        return tuple(sorted(_norm(x) for x in v))
    return v


def cut_length_with_allowance(length_mm: float, angle_deg: float) -> float:
    """45-degree parts are ordered with an allowance (course example L + 22) so a mistake can be re-cut."""
    if not _num(length_mm) or length_mm <= 0:
        raise ValueError('length must be positive')
    return length_mm + (_typ('CUT_ALLOWANCE_AND_CHANGES')['mitre_allowance_mm'] if abs(angle_deg - 45) < 1e-6 else 0)


def check_change_order(material: str, old_length_mm: float, new_length_mm: float, target: str = '') -> List[Finding]:
    m = str(material).upper()
    if new_length_mm > old_length_mm and any(k in m for k in ('ALUMIN', 'GLASS', 'STONE', 'MARBLE', 'GRANITE')):
        return [_w('CANNOT_LENGTHEN', 'CUT_ALLOWANCE_AND_CHANGES', f'{m} part cannot be lengthened ({old_length_mm:g} -> {new_length_mm:g} mm): re-order.',
                   f'لا يمكن إطالة قطعة {m} ({old_length_mm:g} ← {new_length_mm:g} مم): يلزم طلب جديد.', target, 'BLOCK')]
    return []


def check_ordering(site_survey_returned: bool, target: str = '') -> List[Finding]:
    if not site_survey_returned:
        return [_w('ORDER_BEFORE_SURVEY', 'ORDERING_DOCUMENTS', 'Do not order stone or frame before the site survey is back.',
                   'لا طلب للحجر أو الهيكل قبل عودة المسح الميداني.', target, 'BLOCK')]
    return []


def mullion_install_check(top_levels_mm: Sequence[float], target: str = '') -> List[Finding]:
    tol = _typ('EMBED_AND_FRAME_MARKS')['mullion_top_tol_mm']
    out = []
    for i, (a, b) in enumerate(zip(top_levels_mm, top_levels_mm[1:]), 1):
        if abs(a - b) > tol:
            out.append(_w('MULLION_TOPS_OUT', 'EMBED_AND_FRAME_MARKS', f'Mullions {i}/{i + 1} tops differ {abs(a - b):g} mm (> {tol}).',
                          f'رؤوس القائمين {i}/{i + 1} تختلف {abs(a - b):g} مم (> {tol}).', target))
    return out


# ---------------------------------------------------------------- package review checklist

PACKAGE_ITEMS = [
    ('STYLES_CONSISTENT', 'Title block, scale, text and dimension styles consistent on every sheet', 'لوحة العنوان والمقياس وأنماط النص والأبعاد موحدة'),
    ('MATERIAL_LEGEND', 'Material legend on the elevations', 'مفتاح المواد على الواجهات'),
    ('NODE_ASSEMBLY', 'Every node shows assembly, gaps and fastener specs', 'كل عقدة تبين التجميع والفواصل ومواصفات البراغي'),
    ('NODE_SET', 'Node set complete: typical H/V, openings, junctions, internal/external corners, top/edge/bottom closures, fire stop, lightning, movement joints, structure connection, embeds, profiles',
     'مجموعة العقد كاملة: أفقي/رأسي، فتحات، التقاءات، زوايا داخلية/خارجية، إغلاقات، عازل حريق، صواعق، فواصل حركة، اتصال بالهيكل، مزروعات، مقاطع'),
    ('DESIGN_NOTES', 'Design notes: project data, parameters, design life (facade 25 y, anchors 50 y), codes, grades, materials, finishes, sealants, corrosion, isolation, fire',
     'ملاحظات التصميم: بيانات المشروع، المعاملات، العمر (الواجهة 25 سنة، الأنكورات 50)، الكودات، المواد، التشطيبات، السيليكون، الحماية من الصدأ، العزل، الحريق'),
    ('CALCULATION', 'Calculation report covers every material and make-up', 'تقرير الحساب يغطي كل مادة وتركيبة'),
]


def package_review_form() -> List[dict]:
    from . import citations
    src = citations('PACKAGE_REVIEW')
    return [dict(item=c, check_en=en, check_ar=ar, result=None, sources=src) for c, en, ar in PACKAGE_ITEMS]


# ---------------------------------------------------------------- project hook

def review_wall_course(wall: dict, raw: dict) -> List[Finding]:
    """Course checks on a GRES wall. Only data present in the payload is checked."""
    wid = str(wall.get('id', '?'))
    t = wall.get('stone_thickness_mm')
    out: List[Finding] = []
    out += review_stone_material(thickness_mm=t, **_pick(wall.get('stone'), review_stone_material, 'thickness_mm'), target=wid)
    for key, fn in (('short_slot', review_short_slot), ('back_anchor', review_back_anchor)):
        if isinstance(wall.get(key), dict):
            out += fn(stone_thickness_mm=t, **_pick(wall[key], fn, 'stone_thickness_mm'), target=wid)
    for key, fn in (('bracket', review_bracket), ('post_installed_anchor', review_post_installed_anchor),
                    ('mullion_splice', review_mullion_splice), ('build_up', review_build_up),
                    ('adjustment', review_adjustment), ('open_joint', review_open_joint), ('bolt_set', review_bolt_set)):
        if isinstance(wall.get(key), dict):
            out += fn(**_pick(wall[key], fn), target=wid)
    if wall.get('anchor_type'):
        out += review_anchor_type(wall['anchor_type'], wid)
    for c in wall.get('corners') or []:
        if isinstance(c, dict) and c.get('fixing_method'):
            out += review_corner_fixing(c['fixing_method'], f'{wid}/{c.get("id")}')
    base = wall.get('base') or {}
    gc = base.get('ground_clearance_mm')
    if isinstance(gc, dict) and gc.get('verified') is True and _num(gc.get('value')):
        out += review_bottom_and_fire(bottom_clearance_mm=gc['value'], target=wid)
    w = wall.get('preferred_panel_width_mm')
    if _num(w):
        out += review_panel_size(w, None, wid)
    return out


def _pick(data, fn, *exclude):
    if not isinstance(data, dict):
        return {}
    names = fn.__code__.co_varnames[:fn.__code__.co_argcount]
    return {k: v for k, v in data.items() if k in names and k not in exclude and k != 'target'}
