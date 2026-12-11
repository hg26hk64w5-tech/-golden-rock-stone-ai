"""Wall-level typical details beyond openings, base and external corners: internal corner, coping /
parapet, bracket + anchor per substrate, typical horizontal and vertical sections, fire stop at slab,
vertical and horizontal movement joints, weep holes, soffit, column and beam cladding, interface
with another finish, drip groove, service penetration.

Input (verified data only, never defaulted):
    wall['details'] = [{"id": "CP1", "kind": "COPING", "x_mm": 1200, "y_mm": 3200,   # optional callout point
                        "<field>": {"value", "unit": "mm", "verified": true, "source"}, ...}]
Fields, specs and conflict rules per kind live in drawing_methods/methods.json (datum_groups, rule
sets INSTALLATION / DETAILS); drawing_methods.resolve() decides READY_TO_DRAW or RFI. Every dimension
written on a detail is a verified value (or a sum of verified values recorded in values); extents
of walls, slabs and stones beyond those are graphic only and never dimensioned.
"""
from __future__ import annotations

import hashlib
import math
import re

KIND_GROUP = {
    'COPING': 'coping', 'ANCHOR_BRACKET': 'anchor', 'TYPICAL_HORIZONTAL_SECTION': 'hsection',
    'TYPICAL_VERTICAL_SECTION': 'vsection', 'FIRE_STOP': 'firestop', 'MOVEMENT_JOINT_VERTICAL': 'movement',
    'MOVEMENT_JOINT_HORIZONTAL': 'movement', 'WEEP': 'weep', 'SOFFIT': 'soffit', 'COLUMN': 'column',
    'BEAM': 'beam', 'MATERIAL_INTERFACE': 'interface', 'DRIP': 'drip', 'SERVICE_PENETRATION': 'service'}
NO_INSTALLATION = {'SERVICE_PENETRATION'}
EXTRA_HOLDS = {'SOFFIT': ['OVERHEAD_SAFETY_FIXING_REVIEW_PENDING'], 'BEAM': ['OVERHEAD_SAFETY_FIXING_REVIEW_PENDING'],
               'FIRE_STOP': ['FIRE_RATING_APPROVAL_PENDING'], 'ANCHOR_BRACKET': ['ANCHOR_PULL_OUT_TEST_PENDING'],
               'SERVICE_PENETRATION': ['CUT_OUT_EDGE_DISTANCE_CHECK_PER_STONE']}
SUBSTRATE_KINDS = {'CONCRETE': 'SUBSTRATE', 'AAC_BLOCK': 'BLOCK', 'CONCRETE_BLOCK': 'BLOCK'}
DRAWN_CORNER_JOINTS = {'COLUMN': ('45_DEGREE_MITRE', 'BUTT'), 'BEAM': ('45_DEGREE_MITRE', 'BUTT'),
                       'INTERNAL_CORNER': ('45_DEGREE_MITRE', 'BUTT')}


def _pd():
    import project_details
    return project_details


# ---------------------------------------------------------------- compile

def corner_joint_checks(kind, joint, values):
    """Joint types this engine draws for the given detail and the sizes they need."""
    missing = []
    if joint is None:
        return missing
    allowed = DRAWN_CORNER_JOINTS.get(kind)
    if allowed and joint not in allowed:
        missing.append('CORNER_JOINT_NOT_DRAWN_FOR_' + kind)
    if joint == 'BUTT' and 'corner_joint_mm' not in values:
        missing.append('corner.corner_joint_mm')
    if joint == 'QUIRK_MITRE' and 'quirk_mm' not in values:
        missing.append('corner.quirk_mm')
    return missing


def compile_wall(raw, wall, fix, cursor):
    """Detail records for wall['details'] (same shape as the opening / corner / base details)."""
    import drawing_methods as dm
    entries = wall.get('details', [])
    if not isinstance(entries, list):
        raise ValueError('details must be a list')
    out, seen = [], {str(o.get('id')) for o in wall.get('openings', [])} | {str(c.get('id')) for c in wall.get('corners', []) if isinstance(c, dict)}
    for e in entries:
        if not isinstance(e, dict) or e.get('kind') not in KIND_GROUP:
            raise ValueError(f'Each wall detail needs a kind among {sorted(KIND_GROUP)}')
        if not isinstance(e.get('id'), str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', e['id']) or e['id'] in seen:
            raise ValueError('Each wall detail needs its own id (letters, digits, _ or -), not used by another detail, opening or corner of the wall')
        seen.add(e['id'])
        kind, group = e['kind'], KIND_GROUP[e['kind']]
        data = {group: e} if kind in NO_INSTALLATION else {group: e, 'installation': fix}
        dec = dm.resolve(kind, data, dict(stone_thickness_mm=wall['stone_thickness_mm'], fixing_system=wall['fixing_system']))
        missing = list(dec.missing)
        values = dict(dec.values)
        joint = dec.specs.get('corner_joint')
        missing += corner_joint_checks(kind, joint, values)
        kind_name = dec.specs.get('substrate_kind', '').strip().upper().replace(' ', '_')
        if kind == 'ANCHOR_BRACKET' and 'substrate_kind' in dec.specs and kind_name not in SUBSTRATE_KINDS:
            missing.append('ANCHOR_SUBSTRATE_KIND_UNSUPPORTED')
        t = wall['stone_thickness_mm']
        # derived dimensions (sums of verified values) recorded so the audit accepts them
        if kind == 'MATERIAL_INTERFACE' and {'cavity_mm', 'other_thickness_mm'} <= set(values):
            values['face_step_mm'] = abs(values['cavity_mm'] + t - values['other_thickness_mm'])
        if kind == 'SERVICE_PENETRATION' and {'service_width_mm', 'service_height_mm', 'service_clearance_mm'} <= set(values):
            values['cutout_width_mm'] = values['service_width_mm'] + 2 * values['service_clearance_mm']
            values['cutout_height_mm'] = values['service_height_mm'] + 2 * values['service_clearance_mm']
        point = None
        if isinstance(e.get('x_mm'), (int, float)) and isinstance(e.get('y_mm'), (int, float)) and not isinstance(e.get('x_mm'), bool):
            if not (math.isfinite(e['x_mm']) and math.isfinite(e['y_mm']) and 0 <= e['x_mm'] <= wall['width'] and 0 <= e['y_mm'] <= wall['height']):
                raise ValueError(f"{e['id']}: callout point outside the wall")
            point = (cursor + e['x_mm'], e['y_mm'])
        token = hashlib.sha256((raw['id'] + '\0' + wall['id'] + '\0' + e['id'] + '\0' + kind).encode()).hexdigest()[:12].upper()
        holds = list(dec.holds) + EXTRA_HOLDS.get(kind, [])
        out.append(dict(id='D-' + token, wall_id=wall['id'], opening_id=e['id'], side=kind,
                        missing=sorted(set(missing)), status='RFI_REQUIRED' if missing else 'COORDINATION_DRAFT',
                        values=values, stone_thickness_mm=t, point_mm=point, panel_ids=[], opening_kind='WALL',
                        substrate=wall.get('substrate'), specs=dict(dec.specs), corner_joint=joint,
                        substrate_material=SUBSTRATE_KINDS.get(kind_name), sources=dict(dec.sources), holds=holds))
    return out


def summary(d):
    """Right-hand column of the DT band: the verified values, in the database's field order."""
    import drawing_methods as dm
    db = dm.load()
    out = [f"Stone: {d['stone_thickness_mm']:g} mm"]
    names = db['datum_groups'][KIND_GROUP[d['side']]]['fields'] + db['datum_groups'][KIND_GROUP[d['side']]].get('optional', [])
    for f in names:
        if f in d['values']:
            out.append(f"{f[:-3].replace('_', ' ').capitalize()}: {d['values'][f]:g} mm")
    if 'cavity_mm' in d['values']:
        out.append(f"Cavity: {d['values']['cavity_mm']:g} mm")
    return out[:9]


# ---------------------------------------------------------------- drawing helpers

def _mat(block, name, pts):
    """Closed outline + the method database's hatch for that material (audited)."""
    import drawing_methods as dm
    m = dm.load()['materials'][name]
    block.add_lwpolyline(pts, close=True, dxfattribs={'layer': m['layer']})
    _pd()._fill(block, pts, m['layer'], m['hatch_color'], None if m['hatch'] == 'SOLID' else m['hatch'], m['scale'])


def _line(block, a, b, layer):
    block.add_line(a, b, dxfattribs={'layer': layer})


def _xform(block, n0, matrix):
    """Transform the entities drawn since n0, keeping hatch patterns."""
    for e in list(block)[n0:]:
        pat = (e.dxf.pattern_name, e.dxf.pattern_scale, e.dxf.color) if e.dxftype() == 'HATCH' and e.pattern else None
        e.transform(matrix)
        if pat:
            e.set_pattern_fill(pat[0], color=pat[2], scale=pat[1])


def _u(block, cx, y_open, y_web, v, bolt=True):
    """U-channel profile in plan (substrate below y_web). bolt=False: no direct bolt to the wall."""
    if bolt:
        return _pd()._channel(block, cx, y_open, y_web, v)
    cw, g = v['channel_width_mm'], v['channel_gauge_mm']
    a, b = cx - cw / 2, cx + cw / 2
    pts = [(a, y_open), (a, y_web), (b, y_web), (b, y_open), (b - g, y_open), (b - g, y_web + g), (a + g, y_web + g), (a + g, y_open)]
    _mat(block, 'CHANNEL', pts)
    return (b, (y_open + y_web) / 2), (cx, y_web + g + 1)


def _vchannel(block, cy, v, sx):
    """U-channel at height cy in a vertical section (stone face x=0, substrate face x=sx)."""
    from ezdxf.math import Matrix44
    cav, clr, cd = v['cavity_mm'], v['channel_clearance_mm'], v['channel_depth_mm']
    n0 = len(block)
    a, b = _pd()._channel(block, cy, cav - clr, cav - clr - cd, v)
    _xform(block, n0, Matrix44.chain(Matrix44.z_rotate(math.pi / 2), Matrix44.translate(sx, 0, 0)))
    rot = lambda p: (sx - p[1], p[0])
    return rot(a), rot(b)


def _hung_channel(block, cx, face_y, v, cav):
    """U-channel hung below a slab / beam underside at face_y (stone below)."""
    from ezdxf.math import Matrix44
    clr, cd = v['channel_clearance_mm'], v['channel_depth_mm']
    n0 = len(block)
    a, b = _pd()._channel(block, cx, cav - clr, cav - clr - cd, v)
    _xform(block, n0, Matrix44.chain(Matrix44.scale(1, -1, 1), Matrix44.translate(0, face_y, 0)))
    return (a[0], face_y - a[1]), (b[0], face_y - b[1])


def _labels(block, items, x, right=False, pad=40):
    pd = _pd()
    items = [(p, s) for p, s in items if s]
    ys = [p[1] for p, _ in items]
    top, bottom = max(ys) + pad, min(ys) - pad
    step = (top - bottom) / max(len(items) - 1, 1)
    for n, (target, text) in enumerate(sorted(items, key=lambda l: -l[0][1])):
        pd._label(block, target, text, (x, top - n * step), right=right)


def _spec(d, key, prefix):
    return f"{prefix}: {str(d['specs'][key]).upper()}" if d['specs'].get(key) else None


def _common(d):
    v = d['values']
    t = d['stone_thickness_mm']
    cav = v.get('cavity_mm', 0)
    return v, t, cav, t + cav


def _channel_label(v):
    return f"U-CHANNEL {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g}"


def _substrate_label(d):
    return 'SUBSTRATE: ' + str(d.get('substrate') or 'PER PROJECT')


def _wall_section(block, sx, y0, y1, w=200):
    """Substrate strip behind a vertical section + waterproofing line on its face."""
    _mat(block, 'SUBSTRATE', [(sx, y0), (sx + w, y0), (sx + w, y1), (sx, y1)])
    _line(block, (sx - 1, y0), (sx - 1, y1), 'GR-SECTION-WATERPROOF')


def _breaks_h(block, y, x0, x1):
    _line(block, (x0 - 10, y), (x1 + 10, y), 'GR-SECTION-BREAK')


def _breaks_v(block, x, y0, y1):
    _line(block, (x, y0 - 10), (x, y1 + 10), 'GR-SECTION-BREAK')


# ---------------------------------------------------------------- details

def draw_internal_corner(block, d):
    """Plan section of an INTERNAL corner: substrate faces y=0 (leg A, x>0) and x=0 (leg B, y>0)."""
    from ezdxf.math import Matrix44
    pd = _pd()
    v, t, cav, T = _common(d)
    clr, cw, cd, ins = v['channel_clearance_mm'], v['channel_width_mm'], v['channel_depth_mm'], v.get('insulation_mm')
    L = max(400, cw * 8)
    sub = [(0, 0), (L, 0), (L, -200), (-200, -200), (-200, L), (0, L)]
    _mat(block, 'SUBSTRATE', sub)
    block.add_lwpolyline([(L, 1), (1, 1), (1, L)], dxfattribs={'layer': 'GR-SECTION-WATERPROOF'})
    if d['corner_joint'] == 'BUTT':
        j = v['corner_joint_mm']
        B = [(cav, cav), (T, cav), (T, L), (cav, L)]
        A = [(T + j, cav), (L, cav), (L, T), (T + j, T)]
    else:
        A = [(cav, cav), (L, cav), (L, T), (T, T)]
        B = [(cav, cav), (T, T), (T, L), (cav, L)]
    for leg in (A, B):
        _mat(block, 'STONE', leg)
    _breaks_v(block, L, cav, T)
    _breaks_h(block, L, cav, T)
    cx = L * .55
    ch, nut = _u(block, cx, cav - clr, cav - clr - cd, v)
    n0 = len(block)
    _u(block, cx, cav - clr, cav - clr - cd, v)
    _xform(block, n0, Matrix44([0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]))
    if ins:
        for a, b in ((1 + ins, cx - cw / 2 - 4), (cx + cw / 2 + 4, L)):
            _mat(block, 'INSULATION', [(a, 1), (b, 1), (b, 1 + ins), (a, 1 + ins)])
            _mat(block, 'INSULATION', [(1, a), (1, b), (1 + ins, b), (1 + ins, a)])
    pd._dim(block, (L - 30, 0), (L - 30, cav), (L + 25, 0), 90)
    pd._dim(block, (L - 30, cav), (L - 30, T), (L + 25, 0), 90)
    pd._dim(block, (0, L - 30), (cav, L - 30), (0, L + 25))
    pd._dim(block, (cav, L - 30), (T, L - 30), (0, L + 25))
    pd._dim(block, (cx - cw / 2, cav - clr - cd), (cx + cw / 2, cav - clr - cd), (0, -240))
    if d['corner_joint'] == 'BUTT':
        pd._dim(block, (T, T), (T + v['corner_joint_mm'], T), (0, T + 60))
    labels = [((L * .8, -120), _substrate_label(d)),
              ((L * .9, 1), 'WATERPROOFING: ' + d.get('specs', {}).get('waterproofing', 'RFI')),
              (ch, _channel_label(v)), (nut, pd._fix_label(d, 'SPRING NUT + BOLT')),
              ((L * .75, cav + t / 2), f'STONE CLADDING {t:g} MM')]
    if ins:
        labels.append(((L * .9, 1 + ins / 2), f'ROCKWOOL {ins:g} MM'))
    _labels(block, labels, L + 90 + 3 * pd._h('dimension'))
    pd._label(block, ((cav + T) / 2, (cav + T) / 2), 'CORNER JOINT: ' + pd.CORNER_JOINTS[d['corner_joint']], (T + 80, T + 200))
    pd._title_bubble(block, d)


def draw_coping(block, d):
    """Vertical section through the parapet top: cladding face x=0, parapet x=sx..sx+pw, top y=0."""
    pd = _pd()
    v, t, cav, sx = _common(d)
    ct, pw, fo, bo, fall = (v[k] for k in ('coping_thickness_mm', 'parapet_width_mm', 'front_overhang_mm', 'back_overhang_mm', 'fall_mm'))
    bed = v.get('bed_mm', 0)
    H = 400
    _mat(block, 'SUBSTRATE', [(sx, -H), (sx + pw, -H), (sx + pw, 0), (sx, 0)])
    block.add_lwpolyline([(sx - 1, -H), (sx - 1, 1), (sx + pw + 1, 1), (sx + pw + 1, -H * .4)], dxfattribs={'layer': 'GR-SECTION-WATERPROOF'})
    _mat(block, 'STONE', [(0, -H), (t, -H), (t, 0), (0, 0)])
    _breaks_h(block, -H, 0, sx + pw)
    if bed:
        _mat(block, 'MORTAR', [(0, 0), (sx + pw, 0), (sx + pw, bed), (0, bed)])
    x0, x1 = -fo, sx + pw + bo
    pts = [(x0, bed)]
    drip = 'drip_width_mm' in v
    if drip:
        s, w, dd = v['drip_setback_mm'], v['drip_width_mm'], v['drip_depth_mm']
        pts += [(x0 + s, bed), (x0 + s, bed + dd), (x0 + s + w, bed + dd), (x0 + s + w, bed)]
    pts += [(x1, bed), (x1, bed + ct), (x0, bed + ct + fall)]
    _mat(block, 'STONE', pts)
    ch, nut = _vchannel(block, -H * .55, v, sx)
    top = bed + ct + fall + 40
    for a, b in ((x0, 0), (0, t), (t, sx), (sx, sx + pw), (sx + pw, x1)):
        pd._dim(block, (a, bed + ct), (b, bed + ct), (0, top))
    pd._dim(block, (x1, bed), (x1, bed + ct), (x1 + 40, 0), 90)
    pd._dim(block, (x0, bed + ct), (x0, bed + ct + fall), (x0 - 40, 0), 90)
    if bed:
        pd._dim(block, (sx + pw, 0), (sx + pw, bed), (x1 + 80, 0), 90)
    if drip:
        pd._dim(block, (x0, bed), (x0 + s, bed), (0, bed - 40))
        pd._dim(block, (x0 + s, bed), (x0 + s + w, bed), (0, bed - 40))
        pd._dim(block, (x0 + s + w, bed), (x0 + s + w, bed + dd), (x0 - 80, 0), 90)
    labels = [(((x0 + x1) / 2, bed + ct / 2), f'COPING STONE {ct:g} MM - FALLS TO THE ROOF SIDE'),
              ((sx + pw / 2, -H * .7), _substrate_label(d)),
              ((sx + pw + 1, -H * .2), 'WATERPROOFING: ' + str(d['specs'].get('waterproofing', 'RFI'))),
              ((t / 2, -H * .8), f'STONE CLADDING {t:g} MM'), (ch, _channel_label(v)), (nut, pd._fix_label(d, 'SPRING NUT + BOLT')),
              (((x0 + x1) / 2, bed + ct * .8), _spec(d, 'coping_fixing', 'COPING FIXING'))]
    if bed:
        labels.append(((sx + pw / 2, bed / 2), f'MORTAR BED {bed:g} MM'))
    if drip:
        labels.append(((x0 + s + w / 2, bed + dd / 2), f'DRIP GROOVE {w:g} x {dd:g}'))
    _labels(block, labels, x1 + 160)
    pd._title_bubble(block, d)


def draw_anchor(block, d):
    """Plan section at a bracket: substrate y<0 (concrete or block hatch per substrate_kind), L-bracket
    from the substrate across the cavity, bolted to the channel side; anchor into the substrate."""
    pd = _pd()
    v, t, cav, T = _common(d)
    clr, cw, cd, g, ins = v['channel_clearance_mm'], v['channel_width_mm'], v['channel_depth_mm'], v['channel_gauge_mm'], v.get('insulation_mm')
    bp, fl, bt, ad, emb = (v[k] for k in ('bracket_projection_mm', 'bracket_flange_mm', 'bracket_thickness_mm', 'anchor_diameter_mm', 'anchor_embedment_mm'))
    W = max(300, fl + cw + 200)
    D = max(200, emb + 60)
    _mat(block, d['substrate_material'], [(-W, -D), (W, -D), (W, 0), (-W, 0)])
    _line(block, (-W, 1), (W, 1), 'GR-SECTION-WATERPROOF')
    _mat(block, 'STONE', [(-W, cav), (W, cav), (W, T), (-W, T)])
    _breaks_v(block, -W, cav, T)
    _breaks_v(block, W, cav, T)
    y_open, y_web = cav - clr, cav - clr - cd
    ch, _ = _u(block, 0, y_open, y_web, v, bolt=False)
    b = cw / 2
    _mat(block, 'SUPPORT', [(b, 0), (b + fl, 0), (b + fl, bt), (b + bt, bt), (b + bt, bp), (b, bp)])
    ym = (max(y_web, 0) + min(bp, y_open)) / 2
    _line(block, (b - g - 4, ym), (b + bt + 8, ym), 'GR-SECTION-FIXING')
    ax = b + bt + (fl - bt) / 2
    block.add_lwpolyline([(ax - ad / 2, -emb), (ax + ad / 2, -emb), (ax + ad / 2, bt + 8), (ax - ad / 2, bt + 8)], close=True,
                         dxfattribs={'layer': 'GR-SECTION-FIXING'})
    if ins:
        for a, c in ((-W, -b - 4), (b + fl + 4, W)):
            _mat(block, 'INSULATION', [(a, 1), (c, 1), (c, 1 + ins), (a, 1 + ins)])
    pd._dim(block, (-W + 30, 0), (-W + 30, cav), (-W - 30, 0), 90)
    pd._dim(block, (-W + 30, cav), (-W + 30, T), (-W - 30, 0), 90)
    pd._dim(block, (b + bt, 0), (b + bt, bp), (W + 30, 0), 90)
    pd._dim(block, (ax, 0), (ax, -emb), (W + 30, 0), 90)
    pd._dim(block, (b, 0), (b + fl, 0), (0, -D - 40))
    pd._dim(block, (ax - ad / 2, -emb), (ax + ad / 2, -emb), (0, -D - 80))
    pd._dim(block, (b, bp), (b + bt, bp), (0, T + 40))
    kind = 'AAC / CONCRETE BLOCK' if d['substrate_material'] == 'BLOCK' else 'CONCRETE'
    labels = [((-W * .6, -D / 2), f'SUBSTRATE: {kind}'),
              ((ax, -emb * .6), f"ANCHOR: {str(d['specs']['anchor_type']).upper()} - SEE SCHEDULE"),
              ((b + bt / 2, bp * .7), f'L-BRACKET {fl:g} x {bp:g} x {bt:g}'),
              ((b + bt + 4, ym), pd._fix_label(d, 'BOLT BRACKET TO CHANNEL')),
              (ch, _channel_label(v)), ((-W * .5, cav + t / 2), f'STONE CLADDING {t:g} MM')]
    if ins:
        labels.append(((-W * .8, 1 + ins / 2), f'ROCKWOOL {ins:g} MM'))
    _labels(block, labels, -W - 80 - 3 * pd._h('dimension'), right=True)
    pd._title_bubble(block, d)


def draw_horizontal_section(block, d):
    """Typical plan section at a vertical joint: two stones, channels at channel_edge_mm from each edge."""
    pd = _pd()
    v, t, cav, T = _common(d)
    clr, cw, cd, ins = v['channel_clearance_mm'], v['channel_width_mm'], v['channel_depth_mm'], v.get('insulation_mm')
    j, ce = v['vertical_joint_mm'], v['channel_edge_mm']
    W = j / 2 + ce + cw + 250
    _mat(block, 'SUBSTRATE', [(-W, -200), (W, -200), (W, 0), (-W, 0)])
    _line(block, (-W, 1), (W, 1), 'GR-SECTION-WATERPROOF')
    _mat(block, 'STONE', [(-W, cav), (-j / 2, cav), (-j / 2, T), (-W, T)])
    _mat(block, 'STONE', [(j / 2, cav), (W, cav), (W, T), (j / 2, T)])
    _breaks_v(block, -W, cav, T)
    _breaks_v(block, W, cav, T)
    cl, cr = -j / 2 - ce, j / 2 + ce
    _u(block, cl, cav - clr, cav - clr - cd, v)
    ch, nut = _u(block, cr, cav - clr, cav - clr - cd, v)
    if ins:
        for a, b in ((-W, cl - cw / 2 - 4), (cl + cw / 2 + 4, cr - cw / 2 - 4), (cr + cw / 2 + 4, W)):
            _mat(block, 'INSULATION', [(a, 1), (b, 1), (b, 1 + ins), (a, 1 + ins)])
    for a, b in ((cl, -j / 2), (-j / 2, j / 2), (j / 2, cr)):
        pd._dim(block, (a, T), (b, T), (0, T + 40))
    pd._dim(block, (-W + 30, 0), (-W + 30, cav), (-W - 30, 0), 90)
    pd._dim(block, (-W + 30, cav), (-W + 30, T), (-W - 30, 0), 90)
    pd._dim(block, (cr - cw / 2, cav - clr - cd), (cr + cw / 2, cav - clr - cd), (0, -240))
    labels = [((W * .7, -120), _substrate_label(d)), ((0, T - 2), f'VERTICAL JOINT {j:g} MM'),
              (ch, _channel_label(v)), (nut, pd._fix_label(d, 'SPRING NUT + BOLT')),
              ((W * .7, cav + t / 2), f'STONE CLADDING {t:g} MM')]
    if ins:
        labels.append(((W * .9, 1 + ins / 2), f'ROCKWOOL {ins:g} MM'))
    _labels(block, labels, W + 120)
    pd._title_bubble(block, d)


def draw_vertical_section(block, d):
    """Typical vertical section at a horizontal joint: kerfs in both stones, clip from the channel."""
    pd = _pd()
    v, t, cav, sx = _common(d)
    clr, cd = v['channel_clearance_mm'], v['channel_depth_mm']
    j, kd, kw, ct = (v[k] for k in ('horizontal_joint_mm', 'kerf_depth_mm', 'kerf_width_mm', 'clip_thickness_mm'))
    H = 300
    k0, k1 = t / 2 - kw / 2, t / 2 + kw / 2
    _mat(block, 'STONE', [(0, -H), (t, -H), (t, 0), (k1, 0), (k1, -kd), (k0, -kd), (k0, 0), (0, 0)])
    _mat(block, 'STONE', [(0, j), (k0, j), (k0, j + kd), (k1, j + kd), (k1, j), (t, j), (t, j + H), (0, j + H)])
    _breaks_h(block, -H, 0, t)
    _breaks_h(block, j + H, 0, t)
    _wall_section(block, sx, -H, j + H)
    bl, br, xc = t / 2 - ct / 2, t / 2 + ct / 2, t + clr + cd / 2
    _mat(block, 'SUPPORT', [(bl, -kd + 1), (br, -kd + 1), (br, j / 2 - ct / 2), (xc, j / 2 - ct / 2), (xc, j / 2 + ct / 2),
                            (br, j / 2 + ct / 2), (br, j + kd - 1), (bl, j + kd - 1)])
    ch, nut = _vchannel(block, j / 2, v, sx)
    pd._dim(block, (0, 0), (0, j), (-60, 0), 90)
    pd._dim(block, (k0, 0), (k0, -kd), (-100, 0), 90)
    pd._dim(block, (0, j + H), (t, j + H), (0, j + H + 30))
    pd._dim(block, (t, j + H), (sx, j + H), (0, j + H + 30))
    pd._dim(block, (k0, j + kd), (k1, j + kd), (0, j + H + 70))
    pd._dim(block, (xc, j / 2 - ct / 2), (xc, j / 2 + ct / 2), (sx + 240, 0), 90)
    labels = [((t / 2, -H * .6), f'STONE CLADDING {t:g} MM'), ((br + 2, j / 2), f'KERF CLIP {ct:g} MM - SEE SCHEDULE'),
              ((1, j / 2), _spec(d, 'joint_type', 'JOINT')), (ch, _channel_label(v)), (nut, pd._fix_label(d, 'SPRING NUT + BOLT')),
              ((sx + 100, H * .6), _substrate_label(d)), ((k0, -kd / 2), f'KERF {kw:g} x {kd:g} BOTH STONES')]
    _labels(block, labels, sx + 300)
    pd._title_bubble(block, d)


def draw_fire_stop(block, d):
    """Vertical section at a slab: fire-rated cavity barrier across the full cavity at the slab."""
    pd = _pd()
    v, t, cav, sx = _common(d)
    bh, st, ins = v['barrier_height_mm'], v['slab_thickness_mm'], v.get('insulation_mm')
    H = 220
    _mat(block, 'SUBSTRATE', [(sx, -H), (sx + 200, -H), (sx + 200, 0), (sx + 450, 0), (sx + 450, st), (sx + 200, st), (sx + 200, st + H), (sx, st + H)])
    _line(block, (sx - 1, -H), (sx - 1, st + H), 'GR-SECTION-WATERPROOF')
    _mat(block, 'STONE', [(0, -H), (t, -H), (t, st + H), (0, st + H)])
    _breaks_h(block, -H, 0, sx + 200)
    _breaks_h(block, st + H, 0, sx + 200)
    b0, b1 = st / 2 - bh / 2, st / 2 + bh / 2
    _mat(block, 'FIRESTOP', [(t, b0), (sx - 1, b0), (sx - 1, b1), (t, b1)])
    cy = st + H * .6
    ch, nut = _vchannel(block, cy, v, sx)
    cw = v['channel_width_mm']
    if ins:
        for a, b in ((-H, b0), (b1, cy - cw / 2 - 4), (cy + cw / 2 + 4, st + H)):
            if b - a > 1:
                _mat(block, 'INSULATION', [(sx - 1 - ins, a), (sx - 1, a), (sx - 1, b), (sx - 1 - ins, b)])
    pd._dim(block, (t, b0), (t, b1), (-60, 0), 90)
    pd._dim(block, (sx + 450, 0), (sx + 450, st), (sx + 490, 0), 90)
    pd._dim(block, (0, st + H), (t, st + H), (0, st + H + 30))
    pd._dim(block, (t, st + H), (sx, st + H), (0, st + H + 30))
    labels = [(((t + sx) / 2, st / 2), _spec(d, 'barrier_spec', 'FIRE BARRIER')), ((sx + 330, st / 2), 'SLAB EDGE'),
              ((t / 2, -H * .6), f'STONE CLADDING {t:g} MM'), (ch, _channel_label(v)), (nut, pd._fix_label(d, 'SPRING NUT + BOLT')),
              ((sx + 100, -H * .6), _substrate_label(d)), ((t + 2, b1 - 2), 'BARRIER TIGHT TO STONE AND ROUND THE CHANNELS')]
    if ins:
        labels.append(((sx - 1 - ins / 2, -H * .3), f'ROCKWOOL {ins:g} MM'))
    _labels(block, labels, sx + 560)
    pd._title_bubble(block, d)


def _joint_core(block, d, sj, stj, sd, W):
    """Movement joint in plan frame: substrate y<0 split by sj, stones split by stj, sealant + backer rod."""
    v, t, cav, T = _common(d)
    _mat(block, 'SUBSTRATE', [(-W, -200), (-sj / 2, -200), (-sj / 2, 0), (-W, 0)])
    _mat(block, 'SUBSTRATE', [(sj / 2, -200), (W, -200), (W, 0), (sj / 2, 0)])
    _line(block, (-W, 1), (-sj / 2, 1), 'GR-SECTION-WATERPROOF')
    _line(block, (sj / 2, 1), (W, 1), 'GR-SECTION-WATERPROOF')
    _mat(block, 'STONE', [(-W, cav), (-stj / 2, cav), (-stj / 2, T), (-W, T)])
    _mat(block, 'STONE', [(stj / 2, cav), (W, cav), (W, T), (stj / 2, T)])
    _mat(block, 'SEALANT', [(-stj / 2, T - sd), (stj / 2, T - sd), (stj / 2, T), (-stj / 2, T)])
    block.add_circle((0, T - sd - stj / 2), stj / 2, dxfattribs={'layer': 'GR-SECTION-SEALANT'})


def draw_movement_vertical(block, d):
    pd = _pd()
    v, t, cav, T = _common(d)
    sj, stj, sd = v['structural_joint_mm'], v['stone_joint_mm'], v['sealant_depth_mm']
    clr, cd = v['channel_clearance_mm'], v['channel_depth_mm']
    W = 350
    _joint_core(block, d, sj, stj, sd, W)
    _breaks_v(block, -W, cav, T)
    _breaks_v(block, W, cav, T)
    _u(block, -W * .55, cav - clr, cav - clr - cd, v)
    ch, nut = _u(block, W * .55, cav - clr, cav - clr - cd, v)
    pd._dim(block, (-stj / 2, T), (stj / 2, T), (0, T + 40))
    pd._dim(block, (-sj / 2, -200), (sj / 2, -200), (0, -240))
    pd._dim(block, (stj / 2, T - sd), (stj / 2, T), (W + 40, 0), 90)
    pd._dim(block, (-W + 30, 0), (-W + 30, cav), (-W - 30, 0), 90)
    pd._dim(block, (-W + 30, cav), (-W + 30, T), (-W - 30, 0), 90)
    labels = [((0, T - sd / 2), _spec(d, 'sealant', 'SEALANT')), ((0, T - sd - stj / 2), 'BACKER ROD'),
              ((0, -100), 'STRUCTURAL MOVEMENT JOINT'), ((W * .8, cav + t / 2), f'STONE CLADDING {t:g} MM'),
              (ch, _channel_label(v) + ' - NOT ACROSS THE JOINT'), (nut, pd._fix_label(d, 'SPRING NUT + BOLT')),
              ((W * .8, -150), _substrate_label(d))]
    _labels(block, labels, W + 120)
    pd._title_bubble(block, d)


def draw_movement_horizontal(block, d):
    """Vertical section: the plan-frame joint turned so the joint runs horizontally (at a slab)."""
    from ezdxf.math import Matrix44
    pd = _pd()
    v, t, cav, T = _common(d)
    sj, stj, sd = v['structural_joint_mm'], v['stone_joint_mm'], v['sealant_depth_mm']
    W = 300
    n0 = len(block)
    _joint_core(block, d, sj, stj, sd, W)
    # plan (x, y) -> section: y_plan (from the substrate) becomes distance from the stone face
    _xform(block, n0, Matrix44.chain(Matrix44.z_rotate(math.pi / 2), Matrix44.translate(T, 0, 0)))
    tr = lambda p: (T - p[1], p[0])
    _breaks_h(block, -W, 0, T)
    _breaks_h(block, W, 0, T)
    ch, nut = _vchannel(block, W * .55, v, T)
    _vchannel(block, -W * .55, v, T)
    pd._dim(block, (0, -stj / 2), (0, stj / 2), (-60, 0), 90)
    pd._dim(block, (T + 200, -sj / 2), (T + 200, sj / 2), (T + 240, 0), 90)
    pd._dim(block, (0, -stj / 2), (sd, -stj / 2), (0, -W - 40))
    pd._dim(block, (0, W), (t, W), (0, W + 30))
    pd._dim(block, (t, W), (T, W), (0, W + 30))
    labels = [(tr((0, T - sd / 2)), _spec(d, 'sealant', 'SEALANT')), (tr((0, T - sd - stj / 2)), 'BACKER ROD'),
              ((T + 100, 0), 'STRUCTURAL MOVEMENT JOINT'), ((t / 2, -W * .8), f'STONE CLADDING {t:g} MM'),
              (ch, _channel_label(v) + ' - NOT ACROSS THE JOINT'), (nut, pd._fix_label(d, 'SPRING NUT + BOLT')),
              ((T + 150, -W * .7), _substrate_label(d))]
    _labels(block, labels, T + 300)
    pd._title_bubble(block, d)


def draw_weep(block, d):
    pd = _pd()
    v, t, cav, sx = _common(d)
    g0, wd, ws, wh = (v[k] for k in ('ground_clearance_mm', 'weep_diameter_mm', 'weep_spacing_mm', 'weep_height_mm'))
    H = max(400, wh + wd + 200)
    _line(block, (-160, 0), (sx + 220, 0), 'GR-SECTION-GROUND')
    _mat(block, 'GROUND', [(-160, 0), (sx, 0), (sx, -60), (-160, -60)])
    _wall_section(block, sx, -80, H)
    _mat(block, 'STONE', [(0, g0), (t, g0), (t, wh - wd / 2), (0, wh - wd / 2)])
    _mat(block, 'STONE', [(0, wh + wd / 2), (t, wh + wd / 2), (t, H), (0, H)])
    _breaks_h(block, H, 0, t)
    block.add_lwpolyline([(-3, wh - wd / 2), (t + 15, wh - wd / 2), (t + 15, wh + wd / 2), (-3, wh + wd / 2)], close=True,
                         dxfattribs={'layer': 'GR-SECTION-FIXING'})
    ch, nut = _vchannel(block, H * .7, v, sx)
    pd._dim(block, (0, 0), (0, g0), (-60, 0), 90)
    pd._dim(block, (0, 0), (0, wh), (-110, 0), 90)
    pd._dim(block, (t, wh - wd / 2), (t, wh + wd / 2), (-160, 0), 90)
    pd._dim(block, (0, H), (t, H), (0, H + 30))
    pd._dim(block, (t, H), (sx, H), (0, H + 30))
    labels = [((t / 2, wh), f'WEEP HOLES DIA {wd:g} MM AT {ws:g} MM CENTRES'), ((t / 2, H * .8), f'STONE CLADDING {t:g} MM'),
              (ch, _channel_label(v)), (nut, pd._fix_label(d, 'SPRING NUT + BOLT')), ((sx + 100, H * .5), _substrate_label(d)),
              ((sx + 150, 0), 'FINISHED GROUND LEVEL'), ((t + 5, g0 / 2), 'OPEN BASE JOINT - KEEP CLEAR')]
    _labels(block, labels, sx + 280)
    pd._title_bubble(block, d)


def _fascia_and_soffit(block, d, face_y, under_cav, x_back, joint, j):
    """Front stone (x 0..t) turning under a slab / beam whose underside is face_y; the soffit stone
    hangs under_cav below it. joint: 45_DEGREE_MITRE or BUTT (soffit stops j short of the front stone)."""
    v, t, cav, sx = _common(d)
    yi, yo = face_y - under_cav, face_y - under_cav - t
    top = d.get('_top', 300)
    if joint == '45_DEGREE_MITRE':
        _mat(block, 'STONE', [(0, yo), (t, yi), (t, top), (0, top)])
        _mat(block, 'STONE', [(0, yo), (x_back, yo), (x_back, yi), (t, yi)])
    else:
        _mat(block, 'STONE', [(0, yo), (t, yo), (t, top), (0, top)])
        _mat(block, 'STONE', [(t + j, yo), (x_back, yo), (x_back, yi), (t + j, yi)])
    _breaks_h(block, top, 0, t)
    _breaks_v(block, x_back, yo, yi)
    return yi, yo


def draw_soffit(block, d):
    pd = _pd()
    v, t, cav, sx = _common(d)
    sc, j = v['soffit_cavity_mm'], v['soffit_joint_mm']
    xb = sx + 800
    _mat(block, 'SUBSTRATE', [(sx, 0), (xb, 0), (xb, 250), (sx + 200, 250), (sx + 200, 450), (sx, 450)])
    _line(block, (sx - 1, 0), (sx - 1, 450), 'GR-SECTION-WATERPROOF')
    yi, yo = _fascia_and_soffit(block, d, 0, sc, xb, 'BUTT', j)
    ch, nut = _vchannel(block, 125, v, sx)
    sch, snut = _hung_channel(block, sx + 450, 0, v, sc)
    pd._dim(block, (xb - 100, 0), (xb - 100, yi), (xb + 40, 0), 90)
    pd._dim(block, (xb - 100, yi), (xb - 100, yo), (xb + 40, 0), 90)
    pd._dim(block, (t, yo), (t + j, yo), (0, yo - 40))
    pd._dim(block, (0, 300), (t, 300), (0, 340))
    pd._dim(block, (t, 300), (sx, 300), (0, 340))
    labels = [((t / 2, 200), f'STONE CLADDING {t:g} MM'), (((t + xb) / 2, (yi + yo) / 2), f'SOFFIT STONE {t:g} MM'),
              (ch, _channel_label(v)), (sch, _channel_label(v) + ' - HUNG FROM THE SLAB'),
              (snut, _spec(d, 'hanger', 'HANGER')), ((sx + 300, yi + 5), _spec(d, 'safety_fixing', 'SAFETY FIXING')),
              ((sx + 500, 125), _substrate_label(d)), (nut, pd._fix_label(d, 'SPRING NUT + BOLT'))]
    _labels(block, labels, xb + 160)
    pd._title_bubble(block, d)


def draw_beam(block, d):
    pd = _pd()
    v, t, cav, sx = _common(d)
    bw, bd = v['beam_width_mm'], v['beam_depth_mm']
    xb = sx + bw
    _mat(block, 'SUBSTRATE', [(sx, -bd), (xb, -bd), (xb, 0), (xb + 300, 0), (xb + 300, 60), (sx, 60)])
    _line(block, (sx - 1, -bd), (sx - 1, 60), 'GR-SECTION-WATERPROOF')
    d = dict(d, _top=60)
    j = v.get('corner_joint_mm', 0)
    yi, yo = _fascia_and_soffit(block, d, -bd, cav, xb, d['corner_joint'], j)
    ch, nut = _vchannel(block, -bd / 2, v, sx)
    sch, _ = _hung_channel(block, sx + bw / 2, -bd, v, cav)
    pd._dim(block, (sx, -bd), (xb, -bd), (0, yo - 40))
    pd._dim(block, (xb, 0), (xb, -bd), (xb + 40, 0), 90)
    pd._dim(block, (xb, -bd), (xb, yi), (xb + 40, 0), 90)
    pd._dim(block, (xb, yi), (xb, yo), (xb + 40, 0), 90)
    pd._dim(block, (0, 60), (t, 60), (0, 100))
    pd._dim(block, (t, 60), (sx, 60), (0, 100))
    if d['corner_joint'] == 'BUTT':
        pd._dim(block, (t, yo), (t + j, yo), (0, yo - 40))
    labels = [((t / 2, -bd * .2), f'STONE CLADDING {t:g} MM'), (((t + xb) / 2, (yi + yo) / 2), f'BEAM SOFFIT STONE {t:g} MM'),
              (ch, _channel_label(v)), (sch, _channel_label(v) + ' - UNDER THE BEAM'),
              ((sx + bw / 2, yi + 5), _spec(d, 'safety_fixing', 'SAFETY FIXING')), ((sx + bw / 2, -bd / 2), 'BEAM'),
              ((t / 2, yo + t / 2), 'CORNER JOINT: ' + pd.CORNER_JOINTS[d['corner_joint']]), (nut, pd._fix_label(d, 'SPRING NUT + BOLT'))]
    _labels(block, labels, xb + 400)
    pd._title_bubble(block, d)


def draw_column(block, d):
    """Plan section of a cladded column: stone on four faces at the wall's cavity."""
    from ezdxf.math import Matrix44
    pd = _pd()
    v, t, cav, T = _common(d)
    clr, cd = v['channel_clearance_mm'], v['channel_depth_mm']
    cwid, cdep = v['column_width_mm'], v['column_depth_mm']
    X0, Y0 = cwid / 2 + cav, cdep / 2 + cav
    X1, Y1 = X0 + t, Y0 + t
    _mat(block, 'SUBSTRATE', [(-cwid / 2, -cdep / 2), (cwid / 2, -cdep / 2), (cwid / 2, cdep / 2), (-cwid / 2, cdep / 2)])
    block.add_lwpolyline([(-cwid / 2 - 1, -cdep / 2 - 1), (cwid / 2 + 1, -cdep / 2 - 1), (cwid / 2 + 1, cdep / 2 + 1), (-cwid / 2 - 1, cdep / 2 + 1)],
                         close=True, dxfattribs={'layer': 'GR-SECTION-WATERPROOF'})
    if d['corner_joint'] == 'BUTT':
        j = v['corner_joint_mm']
        faces = [[(-X1, Y0), (X1, Y0), (X1, Y1), (-X1, Y1)], [(-X1, -Y1), (X1, -Y1), (X1, -Y0), (-X1, -Y0)],
                 [(X0, -Y0 + j), (X1, -Y0 + j), (X1, Y0 - j), (X0, Y0 - j)], [(-X1, -Y0 + j), (-X0, -Y0 + j), (-X0, Y0 - j), (-X1, Y0 - j)]]
    else:
        faces = [[(-X0, Y0), (X0, Y0), (X1, Y1), (-X1, Y1)], [(-X1, -Y1), (X1, -Y1), (X0, -Y0), (-X0, -Y0)],
                 [(X0, -Y0), (X1, -Y1), (X1, Y1), (X0, Y0)], [(-X1, -Y1), (-X0, -Y0), (-X0, Y0), (-X1, Y1)]]
    for f in faces:
        _mat(block, 'STONE', f)
    targets = None
    for ang, h in ((0, cdep / 2), (math.pi, cdep / 2), (-math.pi / 2, cwid / 2), (math.pi / 2, cwid / 2)):
        n0 = len(block)
        a, b = _u(block, 0, cav - clr, cav - clr - cd, v)
        _xform(block, n0, Matrix44.chain(Matrix44.translate(0, h, 0), Matrix44.z_rotate(ang)))
        if targets is None:
            targets = ((a[0], a[1] + h), (b[0], b[1] + h))
    pd._dim(block, (-cwid / 2, -cdep / 2), (cwid / 2, -cdep / 2), (0, -Y1 - 40))
    pd._dim(block, (cwid / 2, -cdep / 2), (cwid / 2, cdep / 2), (X1 + 40, 0), 90)
    pd._dim(block, (-cwid / 2, cdep / 2), (-cwid / 2, Y0), (-X1 - 40, 0), 90)
    pd._dim(block, (-cwid / 2, Y0), (-cwid / 2, Y1), (-X1 - 40, 0), 90)
    if d['corner_joint'] == 'BUTT':
        pd._dim(block, (X0, Y0 - v['corner_joint_mm']), (X0, Y0), (X1 + 80, 0), 90)
    labels = [((0, 0), 'COLUMN - ' + _substrate_label(d)), ((X0 * .5, Y0 + t / 2), f'STONE CLADDING {t:g} MM'),
              (targets[0], _channel_label(v)), (targets[1], pd._fix_label(d, 'SPRING NUT + BOLT')),
              (((X0 + X1) / 2, (Y0 + Y1) / 2), 'CORNER JOINT: ' + pd.CORNER_JOINTS[d['corner_joint']])]
    _labels(block, labels, X1 + 160)
    pd._title_bubble(block, d)


def draw_interface(block, d):
    """Plan section where the stone stops against another finish (by others) with a sealed joint."""
    pd = _pd()
    v, t, cav, T = _common(d)
    clr, cd = v['channel_clearance_mm'], v['channel_depth_mm']
    ij, ot = v['interface_joint_mm'], v['other_thickness_mm']
    W = 500
    _mat(block, 'SUBSTRATE', [(-W, -200), (W, -200), (W, 0), (-W, 0)])
    _line(block, (-W, 1), (0, 1), 'GR-SECTION-WATERPROOF')
    _mat(block, 'STONE', [(-W, cav), (-ij, cav), (-ij, T), (-W, T)])
    _mat(block, 'OTHER_FINISH', [(0, 0), (W, 0), (W, ot), (0, ot)])
    _breaks_v(block, -W, cav, T)
    _breaks_v(block, W, 0, ot)
    ch, nut = _u(block, -ij - W * .5, cav - clr, cav - clr - cd, v)
    top = max(T, ot) + 40
    pd._dim(block, (-ij, T), (0, ot), (0, top))
    pd._dim(block, (W, 0), (W, ot), (W + 40, 0), 90)
    if v['face_step_mm'] > 0:
        pd._dim(block, (-ij, T), (W, ot), (W + 40, 0), 90)
    pd._dim(block, (-W + 30, 0), (-W + 30, cav), (-W - 30, 0), 90)
    pd._dim(block, (-W + 30, cav), (-W + 30, T), (-W - 30, 0), 90)
    labels = [((W * .6, ot / 2), _spec(d, 'other_material', 'OTHER FINISH') + ' - BY OTHERS'),
              ((-ij / 2, T - 1), _spec(d, 'sealant', 'SEALANT')), ((-W * .7, cav + t / 2), f'STONE CLADDING {t:g} MM'),
              (ch, _channel_label(v)), (nut, pd._fix_label(d, 'SPRING NUT + BOLT')), ((-W * .5, -120), _substrate_label(d))]
    _labels(block, labels, W + 120)
    pd._title_bubble(block, d)


def draw_drip(block, d):
    """Vertical section at an opening head: the head return stone with a drip groove underneath."""
    pd = _pd()
    v, t, cav, sx = _common(d)
    rd, w, dd, s = (v[k] for k in ('drip_return_mm', 'drip_width_mm', 'drip_depth_mm', 'drip_setback_mm'))
    xr = max(rd, sx) + 200
    _mat(block, 'SUBSTRATE', [(sx, cav), (xr, cav), (xr, 300), (sx, 300)])
    _mat(block, 'STONE', [(0, 0), (t, 0), (t, 300), (0, 300)])
    _mat(block, 'STONE', [(0, -t), (s, -t), (s, -t + dd), (s + w, -t + dd), (s + w, -t), (rd, -t), (rd, 0), (0, 0)])
    _breaks_h(block, 300, 0, t)
    pd._dim(block, (0, -t), (s, -t), (0, -t - 30))
    pd._dim(block, (s, -t), (s + w, -t), (0, -t - 30))
    pd._dim(block, (0, -t), (rd, -t), (0, -t - 70))
    pd._dim(block, (s + w, -t), (s + w, -t + dd), (rd + 80, 0), 90)
    pd._dim(block, (0, 300), (t, 300), (0, 340))
    pd._dim(block, (t, 300), (sx, 300), (0, 340))
    labels = [((s + w / 2, -t + dd / 2), f'DRIP GROOVE {w:g} x {dd:g}'), ((rd * .7, -t / 2), f'HEAD RETURN STONE {t:g} MM'),
              ((t / 2, 200), f'STONE CLADDING {t:g} MM'), ((sx + 100, 200), 'LINTEL - ' + _substrate_label(d)),
              ((rd * .5, -t - 5), 'OPENING BELOW')]
    _labels(block, labels, xr + 120)
    pd._title_bubble(block, d)


def draw_service(block, d):
    """Elevation of a stone cut-out round a service (light, pipe, box) with a sealed clearance."""
    pd = _pd()
    v, t, cav, T = _common(d)
    sw, sh, c = v['service_width_mm'], v['service_height_mm'], v['service_clearance_mm']
    w, h = v['cutout_width_mm'], v['cutout_height_mm']
    PX, PY = w / 2 + 150, h / 2 + 150
    outer = [(-PX, -PY), (PX, -PY), (PX, PY), (-PX, PY)]
    cut = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    svc = [(-sw / 2, -sh / 2), (sw / 2, -sh / 2), (sw / 2, sh / 2), (-sw / 2, sh / 2)]
    import drawing_methods as dm
    mats = dm.load()['materials']
    for name, paths in (('STONE', (outer, cut)), ('SEALANT', (cut, svc))):
        m = mats[name]
        hatch = block.add_hatch(color=m['hatch_color'], dxfattribs={'layer': m['layer']})
        for p in paths:
            hatch.paths.add_polyline_path(p, is_closed=True)
            block.add_lwpolyline(p, close=True, dxfattribs={'layer': m['layer']})
    block.add_lwpolyline(svc, close=True, dxfattribs={'layer': 'GR-SECTION-FIXING'})
    for b in (-PX, PX):
        _breaks_v(block, b, -PY, PY)
    pd._dim(block, (-sw / 2, -sh / 2), (sw / 2, -sh / 2), (0, -PY - 40))
    pd._dim(block, (-w / 2, -h / 2), (w / 2, -h / 2), (0, -PY - 80))
    pd._dim(block, (sw / 2, sh / 2), (w / 2, sh / 2), (0, PY + 40))
    pd._dim(block, (sw / 2, -sh / 2), (sw / 2, sh / 2), (PX + 40, 0), 90)
    pd._dim(block, (w / 2, -h / 2), (w / 2, h / 2), (PX + 80, 0), 90)
    labels = [((0, 0), _spec(d, 'service', 'SERVICE')), ((w / 2 - c / 2, 0), _spec(d, 'sealant', 'SEALANT')),
              ((-w / 2, h / 2), f'STONE CUT-OUT {w:g} x {h:g}'), ((-PX * .8, PY * .8), f'STONE CLADDING {t:g} MM')]
    _labels(block, labels, PX + 160)
    pd._title_bubble(block, d)


DRAW = {'INTERNAL_CORNER': draw_internal_corner, 'COPING': draw_coping, 'ANCHOR_BRACKET': draw_anchor,
        'TYPICAL_HORIZONTAL_SECTION': draw_horizontal_section, 'TYPICAL_VERTICAL_SECTION': draw_vertical_section,
        'FIRE_STOP': draw_fire_stop, 'MOVEMENT_JOINT_VERTICAL': draw_movement_vertical,
        'MOVEMENT_JOINT_HORIZONTAL': draw_movement_horizontal, 'WEEP': draw_weep, 'SOFFIT': draw_soffit,
        'COLUMN': draw_column, 'BEAM': draw_beam, 'MATERIAL_INTERFACE': draw_interface, 'DRIP': draw_drip,
        'SERVICE_PENETRATION': draw_service}
