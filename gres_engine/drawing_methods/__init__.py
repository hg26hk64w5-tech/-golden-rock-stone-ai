"""Drawing methods database -> executable checks and AutoCAD plans.

The house method for stone shop-drawing details (layers, hatches, labels, workflow,
required data per detail, conflict rules, sheet rules) lives as data in methods.json.
This module turns that data into code the digital draftsman runs:

* resolve()        - golden rule: verified data in, values + RFIs out (no guessing)
* plan()           - ordered, validated AutoCAD action plan for one detail
* layer_script()   - AutoCAD .scr that creates the GR-SECTION-* layers
* audit_block()    - checks a drawn detail block against the database
* audit_document() - checks a whole generated DXF (blocks + DT sheets)
* coverage()       - which typical details of a complete package are still missing
* general_notes(), panel_weight_kg(), rough_quantities() - sheet notes and take-off checks

Conflict rules are expressions in the database. They are evaluated by a small
whitelisted evaluator (names, numbers, arithmetic, comparisons, and/or/not, min/max),
never by eval().
"""
from __future__ import annotations

import ast
import re
import json
import math
import operator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional

DB_PATH = Path(__file__).with_name('methods.json')


# ---------------------------------------------------------------- database

@lru_cache(maxsize=4)
def _load_cached(path: str) -> dict:
    with open(path, encoding='utf-8') as f:
        db = json.load(f)
    errors = validate_database(db)
    if errors:
        raise ValueError('Invalid drawing methods database: ' + '; '.join(errors))
    return db


def load(path: Optional[str] = None) -> dict:
    """Load and validate the database. The returned dict must be treated as read-only."""
    return _load_cached(str(path or DB_PATH))


def validate_database(db: dict) -> List[str]:
    errors: List[str] = []
    for key in ('layers', 'materials', 'label_templates', 'workflow', 'datum_groups',
                'rule_sets', 'detail_types', 'sheet', 'build_up_order'):
        if key not in db:
            errors.append(f'missing section {key}')
    if errors:
        return errors
    layers = db['layers']
    for name, mat in db['materials'].items():
        if mat.get('layer') not in layers:
            errors.append(f'material {name}: unknown layer {mat.get("layer")}')
        if not mat.get('hatch') or not isinstance(mat.get('hatch_color'), int):
            errors.append(f'material {name}: hatch pattern and colour required')
    for name, layer in layers.items():
        if not name.startswith('GR-SECTION-') or not isinstance(layer.get('color'), int) or not 1 <= layer['color'] <= 255:
            errors.append(f'layer {name}: GR-SECTION- name and ACI colour 1..255 required')
    known_components = set(db['materials']) | {'WATERPROOF', 'FIXING', 'SEALANT'}
    for c in db['build_up_order']:
        if c not in known_components:
            errors.append(f'build_up_order: unknown component {c}')
    try:
        from draftsman_core.autocad_mastery import COMMANDS
    except ImportError:  # pragma: no cover - package always ships with draftsman_core
        COMMANDS = None
    steps = [s['step'] for s in db['workflow']]
    if steps != sorted(steps) or len(set(steps)) != len(steps):
        errors.append('workflow steps must be unique and ordered')
    for s in db['workflow']:
        for c in s['commands']:
            if COMMANDS is not None and c not in COMMANDS:
                errors.append(f'workflow {s["id"]}: command {c} not in the validated AutoCAD registry')
    all_fields = {f for g in db['datum_groups'].values() for f in g.get('fields', []) + g.get('optional', [])}
    all_fields |= {f for d in db['detail_types'].values() for f in d.get('extra_fields', [])}
    names = all_fields | {'stone_thickness_mm', 'corner_joint'}
    for set_name, rules in db['rule_sets'].items():
        for r in rules:
            try:
                for n in _names(r['fail_if']):
                    if n not in names:
                        errors.append(f'rule {r["id"]}: unknown name {n}')
            except ValueError as e:
                errors.append(f'rule {r["id"]}: {e}')
    for name, d in db['detail_types'].items():
        if not d.get('title', '').startswith('SECTION: '):
            errors.append(f'detail {name}: title must start with "SECTION: "')
        if d.get('status') != 'IMPLEMENTED':
            if not d.get('needs'):
                errors.append(f'detail {name}: unimplemented detail must list the data it needs')
            continue
        for g in d['groups']:
            if g not in db['datum_groups']:
                errors.append(f'detail {name}: unknown datum group {g}')
        for rs in d['rule_sets']:
            if rs not in db['rule_sets']:
                errors.append(f'detail {name}: unknown rule set {rs}')
        for c in d['components']:
            if c not in known_components:
                errors.append(f'detail {name}: unknown component {c}')
        for f in d['dimensions']:
            if f not in names:
                errors.append(f'detail {name}: dimension {f} is not a datum field')
    for group, members in db.get('complete_package', {}).get('groups', {}).items():
        for m in members:
            if m not in db['detail_types']:
                errors.append(f'complete_package {group}: unknown detail {m}')
    return errors


# ---------------------------------------------------------------- safe expressions

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_CMP = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
        ast.Eq: operator.eq, ast.NotEq: operator.ne}
_FUNCS = {'min': min, 'max': max, 'abs': abs}


@lru_cache(maxsize=256)
def _parse(expr: str) -> ast.Expression:
    tree = ast.parse(expr, mode='eval')
    for node in ast.walk(tree):
        if isinstance(node, (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.USub,
                             ast.BinOp, ast.Compare, ast.Name, ast.Load, ast.Constant)) or type(node) in _BIN or type(node) in _CMP:
            if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, str)):
                raise ValueError('only number and text constants allowed')
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
            continue
        raise ValueError(f'expression element {type(node).__name__} not allowed')
    return tree


def _names(expr: str) -> set:
    return {n.id for n in ast.walk(_parse(expr)) if isinstance(n, ast.Name) and n.id not in _FUNCS}


def evaluate(expr: str, values: Dict[str, object]):
    """Evaluate a database rule expression against named values (whitelisted AST only)."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            return values[n.id]
        if isinstance(n, ast.BoolOp):
            if isinstance(n.op, ast.And):
                return all(ev(v) for v in n.values)
            return any(ev(v) for v in n.values)
        if isinstance(n, ast.UnaryOp):
            return (not ev(n.operand)) if isinstance(n.op, ast.Not) else -ev(n.operand)
        if isinstance(n, ast.BinOp):
            return _BIN[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.Compare):
            left = ev(n.left)
            for op, comp in zip(n.ops, n.comparators):
                right = ev(comp)
                if not _CMP[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(n, ast.Call):
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        raise ValueError(type(n).__name__)
    return ev(_parse(expr))


# ---------------------------------------------------------------- golden rule

def usable(name: str, datum, db: Optional[dict] = None) -> bool:
    """A datum is usable only if verified, sourced and (for *_mm) a finite number in mm."""
    db = db or load()
    if not isinstance(datum, dict) or datum.get('verified') is not True:
        return False
    src = datum.get('source')
    if not isinstance(src, str) or not src.strip():
        return False
    value = datum.get('value')
    if name.endswith('_mm'):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or datum.get('unit') != 'mm':
            return False
        return value >= 0 or name in db['signed_fields']
    return isinstance(value, str) and bool(value.strip())


@dataclass
class Decision:
    detail_type: str
    status: str
    values: Dict[str, float] = field(default_factory=dict)
    specs: Dict[str, str] = field(default_factory=dict)
    sources: Dict[str, str] = field(default_factory=dict)
    missing: List[str] = field(default_factory=list)
    explanations: Dict[str, str] = field(default_factory=dict)
    context: Dict[str, object] = field(default_factory=dict)
    holds: List[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return self.status == 'READY_TO_DRAW'


def resolve(detail_type: str, data: Dict[str, Dict[str, dict]], context: Dict[str, object],
            db: Optional[dict] = None) -> Decision:
    """Apply the golden rule to one detail.

    data:    {group: {field: datum}} for the detail's datum groups (installation, opening, base, corner)
    context: stone_thickness_mm (approved), fixing_system, opening_kind, corner_kind
    Nothing is defaulted: an unusable required datum is an RFI and the detail is not drawn.
    """
    db = db or load()
    spec = db['detail_types'].get(detail_type)
    if spec is None:
        raise ValueError(f'Unknown detail type {detail_type}')
    out = Decision(detail_type, 'RFI_REQUIRED', context=dict(context), holds=list(db.get('holds', [])))
    if spec['status'] != 'IMPLEMENTED':
        out.missing = [f'{detail_type}_{spec["status"]}'] + ['NEEDS: ' + n for n in spec['needs']]
        return out
    missing: List[str] = []
    for gname in spec['groups']:
        g = db['datum_groups'][gname]
        prefix = g['prefix']
        supplied = data.get(gname) or {}
        fields = list(g.get('fields', []))
        if gname == 'opening':
            fields += spec.get('extra_fields', [])
        for f in fields:
            d = supplied.get(f)
            if usable(f, d, db):
                out.values[f] = d['value']
                out.sources[f'{prefix}.{f}'] = d['source']
            else:
                missing.append(f'{prefix}.{f}')
        for f in g.get('optional', []):
            if f in supplied:
                if usable(f, supplied[f], db):
                    out.values[f] = supplied[f]['value']
                    out.sources[f'{prefix}.{f}'] = supplied[f]['source']
                else:
                    missing.append(f'{prefix}.{f}')
        for s in g.get('specs', []):
            d = supplied.get(s)
            if usable(s, d, db):
                out.specs[s] = d['value']
                out.sources[f'{prefix}.{s}'] = d['source']
            else:
                missing.append(f'{prefix}.{s}')
        for f, needed in g.get('requires_with', {}).items():
            if f in out.values and needed.split('.', 1)[1] not in out.values:
                missing.append(needed)
    systems = spec.get('systems')
    if systems and context.get('fixing_system') not in systems:
        missing.append('SYSTEM_DETAIL_NOT_IMPLEMENTED')
    if spec.get('corner_kinds') and context.get('corner_kind') not in spec['corner_kinds']:
        missing.append('INTERNAL_CORNER_DETAIL_NOT_IMPLEMENTED')
    joint = out.specs.get('corner_joint')
    if joint is not None and joint not in db['corner_joints']:
        missing.append('CORNER_JOINT_UNSUPPORTED')
    for f in db['positive_fields']:
        if f in out.values and out.values[f] <= 0:
            missing.append('POSITIVE_' + f)
    t = context.get('stone_thickness_mm')
    names = dict(out.values)
    if isinstance(t, (int, float)) and not isinstance(t, bool):
        names['stone_thickness_mm'] = t
    else:
        missing.append('STONE_THICKNESS_NOT_APPROVED')
    if joint is not None:
        names['corner_joint'] = joint
    for rs in spec['rule_sets']:
        for r in db['rule_sets'][rs]:
            if 'sides' in r and detail_type not in r['sides']:
                continue
            if not _names(r['fail_if']) <= set(names):
                continue  # rule needs data that is itself already an RFI
            try:
                failed = evaluate(r['fail_if'], names)
            except ZeroDivisionError:
                failed = True
            if failed:
                missing.append(r['id'])
                out.explanations[r['id']] = r['why']
    out.missing = sorted(set(missing))
    out.status = 'RFI_REQUIRED' if out.missing else 'READY_TO_DRAW'
    return out


# ---------------------------------------------------------------- labels and plans

def _g(v) -> str:
    return f'{v:g}' if isinstance(v, (int, float)) else str(v)


def labels(decision: Decision, db: Optional[dict] = None) -> List[str]:
    """Standard component labels (capitals, one per component) for a ready detail."""
    db = db or load()
    T = db['label_templates']
    v, s, c = decision.values, decision.specs, decision.context
    spec = db['detail_types'][decision.detail_type]
    out = []
    for comp in spec['components']:
        if comp == 'STONE':
            out.append(T['STONE'].format(t=_g(c['stone_thickness_mm'])))
        elif comp == 'SUBSTRATE' and c.get('substrate'):
            out.append(T['SUBSTRATE'].format(spec=c['substrate']))
        elif comp == 'WATERPROOF' and 'waterproofing' in s:
            out.append(T['WATERPROOF'].format(spec=s['waterproofing']))
        elif comp == 'INSULATION' and v.get('insulation_mm'):
            out.append(T['INSULATION'].format(t=_g(v['insulation_mm'])))
        elif comp == 'CHANNEL':
            out.append(T['CHANNEL'].format(w=_g(v['channel_width_mm']), d=_g(v['channel_depth_mm']), g=_g(v['channel_gauge_mm'])))
        elif comp == 'FIXING':
            out.append(T['FIXING'])
        elif comp == 'FRAME':
            out.append(T['FRAME'].format(kind=c.get('opening_kind', 'OPENING')))
        elif comp == 'SEALANT' and 'sealant' in s:
            out.append(T['SEALANT'].format(spec=s['sealant']))
        elif comp == 'MORTAR' and 'mortar_backfill_mm' in v:
            out.append(db['materials']['MORTAR']['label'].format(h=_g(v['mortar_backfill_mm'])))
        elif comp == 'GROUND':
            out.append(db['materials']['GROUND']['label'])
        elif comp == 'SUPPORT':
            out.append(db['materials']['SUPPORT']['label'].format(leg=_g(v['start_angle_leg_mm']), t=_g(v['start_angle_thickness_mm'])))
    if 'corner_joint' in s:
        out.append(T['CORNER_JOINT'].format(joint=db['corner_joints'][s['corner_joint']]['label']))
    return out


def title(decision: Decision, db: Optional[dict] = None) -> str:
    db = db or load()
    return db['detail_types'][decision.detail_type]['title'].format(kind=decision.context.get('opening_kind', 'OPENING'))


def _components_present(decision: Decision, db: dict) -> List[str]:
    v = decision.values
    spec = db['detail_types'][decision.detail_type]
    present = []
    for c in db['build_up_order'] + [c for c in spec['components'] if c not in db['build_up_order']]:
        if c not in spec['components']:
            continue
        if c == 'INSULATION' and not v.get('insulation_mm'):
            continue
        if c == 'MORTAR' and 'mortar_backfill_mm' not in v:
            continue
        present.append(c)
    return present


def plan(decision: Decision, db: Optional[dict] = None, scale: int = 5):
    """Ordered AutoCAD plan (workflow order, layers back to front). None if the detail is an RFI."""
    from draftsman_core.autocad_mastery import CADAction, CADPlan, validate_cad_plan
    db = db or load()
    if not decision.ready:
        return None
    actions: List[CADAction] = []
    A = lambda cmd, purpose, effect, **p: actions.append(CADAction(cmd, purpose, parameters=p, expected_effect=effect))
    A('DXFIN', 'Import the architect section/elevation to draw over', 'reference geometry on an xref/underlay layer')
    for name, layer in db['layers'].items():
        A('LAYER', f'Create {name}', f'{name} exists with colour {layer["color"]}', name=name, color=layer['color'])
    comps = _components_present(decision, db)
    for c in comps:
        mat = db['materials'].get(c)
        layer = mat['layer'] if mat else f'GR-SECTION-{c}'
        A('PLINE', f'Draw {c} as a closed outline', f'closed polyline on {layer}', layer=layer, closed=bool(mat))
    A('TRIM', 'Fit outlines to the real wall/opening', 'no overlaps past crossing edges')
    A('STRETCH', 'Stretch to the actual wall/opening extent', 'outlines meet the real conditions')
    for c in comps:
        mat = db['materials'].get(c)
        if mat:
            A('HATCH', f'Hatch {c}', f'{mat["hatch"]} colour {mat["hatch_color"]} on {mat["layer"]}',
              layer=mat['layer'], pattern=mat['hatch'], color=mat['hatch_color'], scale=mat['scale'])
    allowed = dict(decision.values)
    allowed['stone_thickness_mm'] = decision.context['stone_thickness_mm']
    for f in db['detail_types'][decision.detail_type]['dimensions']:
        if f in allowed:
            A('DIMLINEAR', f'Dimension {f} (verified)', f'dimension reads {_g(allowed[f])}', layer='GR-SECTION-DIM', value=allowed[f], field=f)
    joint = decision.specs.get('corner_joint')
    for k in (db['corner_joints'][joint]['constant_dims_mm'] if joint else []):
        A('DIMLINEAR', 'Dimension corner nose (defined by the approved joint option)', f'dimension reads {k}', layer='GR-SECTION-DIM', value=k)
    for text in labels(decision, db):
        A('MLEADER', 'Label component', f'leader + "{text}"', layer='GR-SECTION-LABEL', text=text)
    A('CIRCLE', 'Title bubble', 'circle with cross under the detail', layer='GR-SECTION-TITLE')
    A('TEXT', 'Detail title', title(decision, db), layer='GR-SECTION-TITLE', text=title(decision, db))
    note = db['label_templates']['TITLE_NOTE'].format(n=scale)
    A('TEXT', 'Scale note (standard scale)', note, layer='GR-SECTION-TITLE', text=note)
    A('AUDIT', 'Audit drawing before release', 'no errors; drawing passes drawing_methods.audit_document')
    p = CADPlan(goal=f'{decision.detail_type} detail from verified data', actions=actions,
                checkpoints=['geometry closed', 'hatches per materials table', 'dimensions = verified values only',
                             'labels per templates', 'title + scale note present'])
    errors = validate_cad_plan(p)
    if errors:
        raise ValueError('; '.join(errors))
    return p


def layer_script(db: Optional[dict] = None) -> str:
    """AutoCAD script (.scr) that creates every GR-SECTION-* layer with its colour."""
    db = db or load()
    lines = ['-LAYER']
    for name, layer in db['layers'].items():
        lines += ['M', name, 'C', str(layer['color']), name]
    lines += ['', '']
    return '\n'.join(lines)


# ---------------------------------------------------------------- audits

def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 0.01


def audit_block(block, detail: dict, db: Optional[dict] = None) -> List[str]:
    """Check one drawn detail block (ezdxf BlockLayout) against the database.

    detail: a compiled detail dict (side, values, stone_thickness_mm, corner_joint, opening_kind).
    """
    db = db or load()
    findings: List[str] = []
    side = detail['side']
    spec = db['detail_types'].get(side) or db.get('engine_detail_types', {}).get(side)
    if spec is None or spec['status'] != 'IMPLEMENTED':
        return [f'{side}: drawn but not an implemented detail type']
    by_layer = {m['layer']: (name, m) for name, m in db['materials'].items()}
    for e in block:
        if e.dxf.layer not in db['layers']:
            findings.append(f'{side}: {e.dxftype()} on unknown layer {e.dxf.layer}')
    for h in block.query('HATCH'):
        if h.dxf.layer not in by_layer:
            findings.append(f'{side}: hatch on non-material layer {h.dxf.layer}')
            continue
        name, m = by_layer[h.dxf.layer]
        if h.dxf.pattern_name != m['hatch'] or h.dxf.color != m['hatch_color']:
            findings.append(f'{side}: {name} hatch is {h.dxf.pattern_name}/{h.dxf.color}, method requires {m["hatch"]}/{m["hatch_color"]}')
    stone_hatches = [h for h in block.query('HATCH') if h.dxf.layer == db['materials']['STONE']['layer']]
    if not stone_hatches:
        findings.append(f'{side}: stone is not hatched')
    allowed = [v for v in detail['values'].values() if isinstance(v, (int, float))] + [detail['stone_thickness_mm']]
    allowed += [v for v in detail.get('derived_mm', {}).values() if isinstance(v, (int, float))]  # computed from verified values, formula in derived_from
    if detail.get('corner_joint'):
        allowed += db['corner_joints'].get(detail['corner_joint'], {}).get('constant_dims_mm', [])
    for dim in block.query('DIMENSION'):
        m = dim.get_measurement()
        m = m if isinstance(m, (int, float)) else float('nan')
        if not any(_close(m, a) for a in allowed):
            findings.append(f'{side}: dimension {m:g} is not a verified value')
        if dim.dxf.layer != 'GR-SECTION-DIM':
            findings.append(f'{side}: dimension on {dim.dxf.layer}, expected GR-SECTION-DIM')
    texts = [t.dxf.text for t in block.query('TEXT')]
    if 'title_pattern' in spec:  # engine detail types: title varies with the confirmed kind
        if not any(re.fullmatch(spec['title_pattern'], t) for t in texts):
            findings.append(f'{side}: title matching "{spec["title_pattern"]}" missing')
    else:
        expected_title = spec['title'].format(kind=detail.get('opening_kind', 'OPENING'))
        if expected_title not in texts:
            findings.append(f'{side}: title "{expected_title}" missing')
    note = re.compile(re.escape(db['label_templates']['TITLE_NOTE']).replace(re.escape('{n}'), '[0-9]+'))
    if not any(note.fullmatch(t) for t in texts):
        findings.append(f'{side}: scale / verified-data note missing')
    for t in block.query('TEXT'):
        s = t.dxf.text
        if any(ord(ch) < 32 or ord(ch) > 126 for ch in s):
            findings.append(f'{side}: non-ASCII CAD text "{s}"')
        free_text = s.startswith(('SUBSTRATE: ', 'WATERPROOFING: ', 'SEALANT: '))  # project spec wording kept as given
        if t.dxf.layer == 'GR-SECTION-LABEL' and not free_text and s != s.upper().replace(' X ', ' x '):
            findings.append(f'{side}: label not in capitals "{s}"')
    stone_label = db['label_templates']['STONE'].format(t=_g(detail['stone_thickness_mm']))
    if stone_label not in texts:
        findings.append(f'{side}: stone label "{stone_label}" missing')
    return findings


def audit_document(doc, package: dict, db: Optional[dict] = None) -> Dict[str, object]:
    """Audit a generated DXF against the database: every drawn detail block, RFI details
    drawn as nothing, and DT sheet rules (details per sheet, plotted text heights, layer colours)."""
    from ezdxf.math import BoundingBox
    db = db or load()
    sheet = db['sheet']
    findings: List[str] = []
    for name, layer in db['layers'].items():
        if name in doc.layers and doc.layers.get(name).dxf.color != layer['color']:
            findings.append(f'layer {name} colour {doc.layers.get(name).dxf.color}, method requires {layer["color"]}')
    drawn = 0
    for d in package['details']:
        exists = d['id'] in doc.blocks
        if d['missing']:
            if exists:
                findings.append(f'{d["id"]}: geometry drawn for an RFI detail')
            continue
        if not exists:
            findings.append(f'{d["id"]}: ready detail has no drawing')
            continue
        drawn += 1
        findings += [f'{d["id"]} {f}' for f in audit_block(doc.blocks[d['id']], d, db)]
    pw, ph = sheet['printable_mm']
    ids = {d['id'] for d in package['details']}
    for layout in doc.layouts:
        if not layout.name.startswith('DT-'):
            continue
        inserts = [i for i in layout.query('INSERT') if i.dxf.name in ids]
        if len(inserts) > sheet['max_details_per_sheet']:
            findings.append(f'{layout.name}: {len(inserts)} details, max {sheet["max_details_per_sheet"]}')
        for i in inserts:
            k = i.dxf.xscale
            for t in doc.blocks[i.dxf.name].query('TEXT'):
                h = t.dxf.height * k
                need = sheet['min_title_height_mm'] if t.dxf.text.startswith('SECTION: ') else sheet['min_label_height_mm']
                if t.dxf.layer in ('GR-SECTION-LABEL', 'GR-SECTION-TITLE') and h < need - 1e-6:
                    findings.append(f'{layout.name}: "{t.dxf.text}" plots {h:.2f} mm < {need} mm')
        # printable area of this sheet (paper minus its margins; the DQ style uses the full A3 paper)
        pw = layout.dxf.paper_width - layout.dxf.left_margin - layout.dxf.right_margin or sheet['printable_mm'][0]
        ph = layout.dxf.paper_height - layout.dxf.top_margin - layout.dxf.bottom_margin or sheet['printable_mm'][1]
        box = BoundingBox()
        for t in layout.query('TEXT'):
            box.extend([t.dxf.insert])
        for i in inserts:
            box.extend([i.dxf.insert])
        if box.has_data and (box.extmin.x < -0.01 or box.extmin.y < -0.01 or box.extmax.x > pw or box.extmax.y > ph):
            findings.append(f'{layout.name}: content outside the {pw:g} x {ph:g} printable area')
    return dict(passed=not findings, findings=findings, drawn_details=drawn,
                database_version=db['meta']['version'])


# ---------------------------------------------------------------- package / notes / quantities

def coverage(detail_types: Iterable[str], db: Optional[dict] = None) -> Dict[str, object]:
    """Which groups of a complete typical-detail package are covered by the given detail types."""
    db = db or load()
    have = set(detail_types)
    cp = db['complete_package']
    report = {}
    for group, members in cp['groups'].items():
        if cp.get('any_of', {}).get(group):
            report[group] = [] if have & set(members) else list(members)
        else:
            report[group] = [m for m in members if m not in have]
    return dict(complete=not any(report.values()), missing=report)


def general_notes(db: Optional[dict] = None) -> List[str]:
    db = db or load()
    return list(db['fixing_principles']) + list(db['pre_installation_conditions'])


def panel_weight_kg(length_mm: float, width_mm: float, thickness_mm: float, density_kg_m3: Optional[float] = None,
                    db: Optional[dict] = None) -> float:
    """Panel weight = L x W x t x density. Density defaults to the database site-practice value."""
    db = db or load()
    for v in (length_mm, width_mm, thickness_mm):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
            raise ValueError('panel dimensions must be positive numbers in mm')
    rho = density_kg_m3 if density_kg_m3 is not None else db['site_practice_checks']['stone_density_kg_m3']
    return length_mm * width_mm * thickness_mm / 1e9 * rho


def rough_quantities(face_area_m2: float, db: Optional[dict] = None) -> Dict[str, float]:
    """Site-practice rough take-off for checking a ventilated rail system (never a design)."""
    db = db or load()
    if isinstance(face_area_m2, bool) or not isinstance(face_area_m2, (int, float)) or face_area_m2 < 0:
        raise ValueError('face area must be a non-negative number')
    per = db['site_practice_checks']['per_m2']
    return {k: round(v * face_area_m2, 2) for k, v in per.items()}


def check_takeoff(face_area_m2: float, counted: Dict[str, float], db: Optional[dict] = None) -> List[str]:
    """Flag take-off counts far from the rough site-practice ratio (outside +/- tolerance_ratio)."""
    db = db or load()
    tol = db['site_practice_checks']['tolerance_ratio']
    expected = rough_quantities(face_area_m2, db)
    flags = []
    for k, v in counted.items():
        e = expected.get(k)
        if e and not (1 - tol) * e <= v <= (1 + tol) * e:
            flags.append(f'{k}: counted {v:g}, rough check {e:g} - review take-off')
    return flags
