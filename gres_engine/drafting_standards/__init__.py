"""General drafting rules (standards.json) as code.

* apply(doc)            - line widths and linetypes per layer class, thin hatches, no-plot
                          layers, ISO linetypes in mm, metric header, GR-ISO dimension style
* choose_scale()        - the standard scale (ISO 5455 series) a view must use to fit
* text_height()         - lettering height for a role at a scale (ISO 3098 series)
* format_level(), grid_labels(), drawing_number(), scale_label(), general_notes()
* audit(doc, package)   - checks the detail sheets against the rules; returns findings

Project or client standards override this file; values are the usual series, not copied text.
"""
from __future__ import annotations

import json
import math
import re
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional

STD_PATH = Path(__file__).with_name('standards.json')


# ---------------------------------------------------------------- database

def validate_standards(s: dict) -> List[str]:
    errors = []
    widths = set(s['line_widths_mm'])
    for name, c in s['line_classes'].items():
        if c.get('width_mm') is not None and c['width_mm'] not in widths:
            errors.append(f'line class {name}: width {c["width_mm"]} not in the ISO series')
        if c.get('linetype') and c['linetype'] not in s['linetypes']:
            errors.append(f'line class {name}: unknown linetype {c["linetype"]}')
    for layer, cls in s['layer_classes'].items():
        if cls not in s['line_classes']:
            errors.append(f'layer {layer}: unknown class {cls}')
    series = s['lettering']['heights_mm']
    for role, h in s['lettering']['roles_mm'].items():
        if h not in series:
            errors.append(f'lettering role {role}: {h} not in the lettering series')
    for view, v in s['scales']['by_view'].items():
        if not set(v['allowed']) <= set(s['scales']['series']) or v['preferred'] not in v['allowed']:
            errors.append(f'scale view {view}: allowed/preferred must come from the series')
    for name, lt in s['linetypes'].items():
        if not lt['pattern_mm'] or lt['pattern_mm'][0] <= 0:
            errors.append(f'linetype {name}: pattern must start with a dash')
    units = {'MM': (1, ('MILLIMETRES', ' MM ')), 'CM': (0.1, ('CENTIMETRES', ' CM '))}
    for name, d in [('general', s['dimensioning'])] + [(k, dict(s['dimensioning'], **v.get('dimensioning', {})))
                                                        for k, v in (s.get('styles') or {}).items()]:
        u = units.get(d.get('units'))
        note = f" {d.get('unit_note', '')} "
        if u is None or d.get('display_factor_from_mm') != u[0] or not any(w in note for w in u[1]):
            errors.append(f'dimension unit ({name}): units, display factor and unit note must agree')
    try:
        re.compile(s['document_naming']['pattern'])
    except re.error as e:
        errors.append(f'document naming pattern: {e}')
    return errors


@lru_cache(maxsize=4)
def _load_cached(path: str) -> dict:
    with open(path, encoding='utf-8') as f:
        s = json.load(f)
    errors = validate_standards(s)
    if errors:
        raise ValueError('Invalid drafting standards: ' + '; '.join(errors))
    return s


# The drawing style of the project being drawn (raw['drawing_style'], e.g. 'DQ'). A style's
# section in standards.json overrides the general rules for that style only (DQ: dimensions
# in cm); every other project keeps the general rules (dimensions in mm).
_STYLE: ContextVar[Optional[str]] = ContextVar('drafting_style', default=None)
_CURRENT = object()


@contextmanager
def drawing_style(style: Optional[str]):
    """Use the rules of this drawing style for every load() inside the block."""
    token = _STYLE.set(style or None)
    try:
        yield
    finally:
        _STYLE.reset(token)


@lru_cache(maxsize=16)
def _styled(path: str, style: Optional[str]) -> dict:
    base = _load_cached(path)
    over = (base.get('styles') or {}).get(style) if style else None
    if not over:
        return base
    s = dict(base)
    for k, v in over.items():
        if k == 'description':
            continue
        s[k] = dict(base[k], **v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return s


def load(path: Optional[str] = None, style=_CURRENT) -> dict:
    """The rules for a drawing style (default: the style set by drawing_style(), else general)."""
    return _styled(str(path or STD_PATH), _STYLE.get() if style is _CURRENT else (style or None))


# ---------------------------------------------------------------- small rules

def choose_scale(fit_factor: float, view: str = 'DETAIL', s: Optional[dict] = None) -> int:
    """fit_factor = sheet mm per drawing mm that would just fit. Returns the largest standard scale
    1:n with 1/n <= fit_factor (the view never exceeds its space)."""
    s = s or load()
    if not isinstance(fit_factor, (int, float)) or not math.isfinite(fit_factor) or fit_factor <= 0:
        raise ValueError('fit factor must be a positive number')
    need = 1 / fit_factor
    for n in s['scales']['series']:
        if n >= need - 1e-9:
            return n
    raise ValueError(f'view needs 1:{need:.0f}, beyond the standard series')


def scale_allowed(n: int, view: str = 'DETAIL', s: Optional[dict] = None) -> bool:
    s = s or load()
    return n in s['scales']['by_view'][view]['allowed']


def scale_label(n: int, s: Optional[dict] = None) -> str:
    s = s or load()
    return s['scales']['label'].format(n=n)


def text_height(role: str, n: float = 1, s: Optional[dict] = None) -> float:
    """Model-space height of lettering for a role at scale 1:n (plotted height x n)."""
    s = s or load()
    return s['lettering']['roles_mm'][role] * n


def format_level(metres: float, s: Optional[dict] = None) -> str:
    s = s or load()
    if not isinstance(metres, (int, float)) or not math.isfinite(metres):
        raise ValueError('level must be a number in metres')
    d = s['levels']['decimals']
    if abs(metres) < 0.5 * 10 ** -d:
        return s['levels']['zero']
    return f'{metres:+.{d}f}'


def grid_labels(count: int, axis: str = 'LETTERS', s: Optional[dict] = None) -> List[str]:
    """Grid names: numbers one way, letters the other, skipping I, O, Q, Z (AA, AB ... after)."""
    s = s or load()
    if axis == 'NUMBERS':
        return [str(i) for i in range(1, count + 1)]
    skip = set(s['grids']['skip_letters'])
    letters = [c for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' if c not in skip]
    out, i = [], 0
    while len(out) < count:
        q, r = divmod(i, len(letters))
        out.append((letters[q - 1] if q else '') + letters[r])
        i += 1
    return out


def drawing_number(project: str, originator: str, volume: str, level: str, doc_type: str, role: str, number: int,
                   s: Optional[dict] = None) -> str:
    s = s or load()
    if doc_type not in s['document_naming']['types']:
        raise ValueError(f'document type must be one of {sorted(s["document_naming"]["types"])}')
    if not isinstance(number, int) or number < 1:
        raise ValueError('number must be a positive integer')
    dn = '-'.join([project, originator, volume, level, doc_type, role, f'{number:04d}']).upper()
    if not re.fullmatch(s['document_naming']['pattern'], dn):
        raise ValueError(f'{dn} does not follow the naming convention {s["document_naming"]["example"]}')
    return dn


def snap_text_height(h: float, s: Optional[dict] = None) -> float:
    """Nearest standard lettering height, never below the minimum (ISO 3098)."""
    s = s or load()
    series = s['lettering']['heights_mm']
    if not isinstance(h, (int, float)) or not math.isfinite(h) or h <= 0:
        raise ValueError('text height must be a positive number')
    return min(series, key=lambda x: (abs(x - max(h, s['lettering']['minimum_mm'])), x))


def title_block_fields(info: dict, sheet_no: str, title: str, scale: str, s: Optional[dict] = None) -> List[tuple]:
    """ISO 7200 data fields (plus client, location, project no.) for one sheet. sheet_no is the
    layout name; the printed sheet number comes from info['sheet_numbers'] (e.g. 1-6).
    Unknown values are shown as '-', never invented; the company (LEGAL_OWNER) is the
    project's own, or the house name in standards.json when the project names none."""
    s = s or load()
    v = lambda k: (str(info.get(k)).strip() or '-') if info.get(k) not in (None, '') else '-'
    owner = v('owner')
    if owner == '-':   # the project names no company: the house name (standards.json title_block)
        owner = s['sheets']['title_block'].get('default_owner') or '-'
    number = (info.get('sheet_numbers') or {}).get(sheet_no, sheet_no)
    pno, ref = info.get('project_no'), info.get('drawing_ref')
    dwg = f'{pno} / {number}' if pno else (f'{ref}-{sheet_no}' if ref else sheet_no)
    return [('LEGAL_OWNER', owner), ('PROJECT', v('project')), ('LOCATION', v('location')), ('CLIENT', v('client')),
            ('PROJECT_NO', v('project_no')), ('TITLE', title or '-'), ('DRAWING_NUMBER', dwg), ('SHEET', number),
            ('REVISION', v('revision')), ('DATE_OF_ISSUE', v('date')), ('STATUS', v('status')), ('SCALE', scale or '-'),
            ('CREATED_BY', v('drawn_by')), ('CHECKED_BY', v('checked_by')), ('APPROVED_BY', v('approved_by')),
            ('DOCUMENT_TYPE', v('document_type'))]


def fmt_length(mm: float, s: Optional[dict] = None) -> str:
    """A length (model mm) as written on the drawing, in the drawing's dimension unit
    (general rule: mm; drawing style DQ: cm)."""
    s = s or load()
    if not isinstance(mm, (int, float)) or not math.isfinite(mm):
        raise ValueError('length must be a number in mm')
    return f'{round(mm * s["dimensioning"]["display_factor_from_mm"], 2):g}'


def general_notes(s: Optional[dict] = None) -> List[str]:
    s = s or load()
    return list(s['general_notes'])


def layer_spec(name: str, s: Optional[dict] = None) -> Optional[dict]:
    s = s or load()
    cls = s['layer_classes'].get(name)
    if cls is None:
        return None
    return dict(s['line_classes'][cls], line_class=cls)


# ---------------------------------------------------------------- apply to a DXF

def _lw(width_mm: Optional[float]) -> int:
    return -3 if width_mm is None else int(round(width_mm * 100))


def _all_spaces(doc) -> Iterable:
    yield doc.modelspace()
    for l in doc.layouts:
        if l.name != 'Model':
            yield l
    for b in doc.blocks:
        if not b.name.startswith('*'):
            yield b


def apply(doc, s: Optional[dict] = None) -> Dict[str, int]:
    """Make the document follow the line, linetype, hatch and units rules. Returns counts."""
    s = s or load()
    for name, lt in s['linetypes'].items():
        if name not in doc.linetypes:
            pattern = lt['pattern_mm']
            doc.linetypes.add(name, pattern=[sum(abs(x) for x in pattern)] + list(pattern), description=lt['description'])
    for name, cls in s['layer_classes'].items():
        if name not in doc.layers and cls in ('AXIS', 'HIDDEN', 'NO_PLOT'):
            doc.layers.add(name, color=8)
    changed = 0
    for layer in doc.layers:
        spec = layer_spec(layer.dxf.name, s)
        if spec is None:
            continue
        layer.dxf.lineweight = _lw(spec.get('width_mm'))
        if spec.get('linetype'):
            layer.dxf.linetype = spec['linetype']
        if spec.get('plot') is False:
            layer.dxf.plot = 0
        changed += 1
    hatch_lw = _lw(s['hatching']['line_width_mm'])
    hatches = 0
    for space in _all_spaces(doc):
        for h in space.query('HATCH'):
            if h.dxf.solid_fill == 0:
                h.dxf.lineweight = hatch_lw
                hatches += 1
    hdr = doc.header
    hdr['$INSUNITS'] = 4      # millimetres
    hdr['$MEASUREMENT'] = 1   # metric
    hdr['$LUNITS'] = 2        # decimal
    hdr['$LWDISPLAY'] = 1     # show line widths
    hdr['$PSLTSCALE'] = 1     # linetypes in paper mm on sheets
    hdr['$LTSCALE'] = 1.0
    _dimstyle(doc, s)
    return dict(layers=changed, hatches=hatches)


def _dimstyle(doc, s: dict) -> None:
    d = s['dimensioning']
    if 'GR-ISO' in doc.dimstyles:
        return
    ds = doc.dimstyles.new('GR-ISO')
    ds.dxf.dimtxt = d['text_height_mm']
    ds.dxf.dimasz = d['terminator_size_mm']
    ds.dxf.dimexo = d['extension_gap_mm']
    ds.dxf.dimexe = d['extension_beyond_mm']
    ds.dxf.dimtad = 1
    ds.dxf.dimtih = 0
    ds.dxf.dimtoh = 0
    ds.dxf.dimzin = 8       # suppress trailing zeros
    ds.dxf.dimdec = 2
    ds.dxf.dimlfac = d['display_factor_from_mm']
    ds.dxf.dimrnd = 0.01
    ds.dxf.dimdsep = ord('.')
    ds.dxf.dimlunit = 2
    from ezdxf.render.arrows import ARROWS
    ds.set_arrows(blk=ARROWS.architectural_tick)


# ---------------------------------------------------------------- audit

def _in_series(value: float, series: Iterable[float], tol: float = 0.02) -> bool:
    return any(abs(value - x) <= tol for x in series)


def _text_box(t, k: float = 1.0, origin=(0.0, 0.0)):
    """Paper box of a TEXT, budgeting AutoCAD's txt font at ~1.05 x height per character."""
    h = t.dxf.height * k
    w = len(t.dxf.text) * h * 1.05
    p = t.dxf.align_point if t.dxf.halign or t.dxf.valign else t.dxf.insert
    x, y = p.x * k + origin[0], p.y * k + origin[1]
    if t.dxf.halign in (1, 4):
        x -= w / 2
    elif t.dxf.halign == 2:
        x -= w
    if t.dxf.valign == 3:
        y -= h
    elif t.dxf.valign == 2:
        y -= h / 2
    if round(t.dxf.rotation) % 360 == 90:
        return (x - h, y, x, y + w)
    return (x, y, x + w, y + h)


def _overlaps(doc, margin: float = 0.2) -> List[str]:
    """Texts that print on top of each other, on every sheet (block texts at their insert scale)."""
    out = []
    for layout in doc.layouts:
        if layout.name == 'Model':
            continue
        items = [(t.dxf.text, _text_box(t)) for t in layout.query('TEXT')]
        for ins in layout.query('INSERT'):
            if ins.dxf.name in doc.blocks and not ins.dxf.name.startswith('*'):
                k, o = ins.dxf.xscale, (ins.dxf.insert.x, ins.dxf.insert.y)
                items += [(t.dxf.text, _text_box(t, k, o)) for t in doc.blocks[ins.dxf.name].query('TEXT')]
        items.sort(key=lambda it: it[1][0])
        for n, (ta, a) in enumerate(items):
            for tb, b in items[n + 1:]:
                if b[0] >= a[2] - margin:
                    break
                if a[1] + margin < b[3] and b[1] + margin < a[3]:
                    out.append(f'{layout.name}: "{ta[:30]}" overlaps "{tb[:30]}"')
    return out


def audit(doc, package: dict, s: Optional[dict] = None) -> Dict[str, object]:
    """Check the detail sheets (DT-*) and detail blocks against the drafting rules.
    Legacy sheets from older generators are reported separately and do not fail the audit."""
    s = s or load()
    findings: List[str] = []
    legacy: List[str] = []
    for layer in doc.layers:
        name = layer.dxf.name
        if name in s['system_layers']:
            continue
        spec = layer_spec(name, s)
        if spec is None:
            if name.startswith('GR-'):
                findings.append(f'layer {name} has no line class')
            continue
        if spec.get('width_mm') is not None and layer.dxf.lineweight != _lw(spec['width_mm']):
            findings.append(f'layer {name}: line width {layer.dxf.lineweight / 100:g} mm, rule {spec["width_mm"]} mm ({spec["line_class"]})')
        if spec.get('plot') is False and layer.dxf.plot != 0:
            findings.append(f'layer {name} must not plot')
    for name in s['linetypes']:
        if name not in doc.linetypes:
            findings.append(f'linetype {name} missing')
    if doc.header.get('$INSUNITS') != 4 or doc.header.get('$MEASUREMENT') != 1:
        findings.append('drawing units must be millimetres (metric)')
    ids = {d['id']: d for d in package['details']}
    series = s['lettering']['heights_mm']
    minimum = s['lettering']['minimum_mm']
    allowed = s['scales']['by_view']['DETAIL']['allowed']
    sizes = {tuple(v) for v in s['sheets']['sizes_mm'].values()}
    for layout in doc.layouts:
        if layout.name == 'Model':
            continue
        paper = (round(layout.dxf.paper_width), round(layout.dxf.paper_height))
        if paper not in sizes and paper[::-1] not in sizes:
            findings.append(f'{layout.name}: paper {paper} is not an ISO A size')
        target = legacy if layout.name in ('Layout1',) else findings
        for t in list(layout.query('TEXT')) + list(layout.query('MTEXT')):
            h = t.dxf.height if t.dxftype() == 'TEXT' else t.dxf.char_height
            txt = t.dxf.text if t.dxftype() == 'TEXT' else t.text
            if h < minimum - 1e-6:
                target.append(f'{layout.name}: text "{txt[:40]}" {h:g} mm < {minimum} mm')
            elif not _in_series(h, series):
                target.append(f'{layout.name}: text "{txt[:40]}" {h:g} mm is not a lettering size')
        if layout.name != 'Layout1' and len(layout):
            texts = [t.dxf.text for t in layout.query('TEXT')]
            keys = ('SHEET NO.:', 'STATUS: ') if (package.get('sheet_info') or {}).get('style') == 'DQ' else ('DWG NO: ', 'SHEET NO: ', 'STATUS: ')
            if not all(any(x.startswith(k) for x in texts) for k in keys):
                findings.append(f'{layout.name}: title block (drawing number, sheet number, status) missing')
            numbers = (package.get('sheet_info') or {}).get('sheet_numbers')
            if numbers is not None and layout.name not in numbers:
                findings.append(f'{layout.name}: not in the sheet register')
            pw = layout.dxf.paper_width - layout.dxf.left_margin - layout.dxf.right_margin
            ph = layout.dxf.paper_height - layout.dxf.top_margin - layout.dxf.bottom_margin
            for t in layout.query('TEXT'):
                x0, y0, x1, y1 = _text_box(t)
                if x0 < -0.5 or y0 < -0.5 or x1 > pw + 0.5 or y1 > ph + 0.5:
                    findings.append(f'{layout.name}: "{t.dxf.text[:40]}" runs outside the {pw:g} x {ph:g} printable area')
        if not layout.name.startswith('DT-'):
            continue
        for ins in layout.query('INSERT'):
            if ins.dxf.name not in ids:
                continue
            k = ins.dxf.xscale
            n = 1 / k
            view = ids[ins.dxf.name].get('scale_view', 'DETAIL')
            allowed = s['scales']['by_view'][view]['allowed']
            if abs(n - round(n)) > 1e-6 or round(n) not in allowed:
                findings.append(f'{layout.name}: detail {ids[ins.dxf.name]["side"]} at 1:{n:.2f}, not a standard {view.lower()} scale {allowed}')
                continue
            n = round(n)
            label = scale_label(n, s)
            if not any(t.dxf.text == label for t in layout.query('TEXT')):
                findings.append(f'{layout.name}: "{label}" not stated for {ids[ins.dxf.name]["side"]}')
            block = doc.blocks[ins.dxf.name]
            for t in block.query('TEXT'):
                h = t.dxf.height * k
                if h < minimum - 1e-6:
                    findings.append(f'{layout.name}: "{t.dxf.text[:40]}" plots {h:.2f} mm < {minimum} mm')
                elif not _in_series(h, series):
                    findings.append(f'{layout.name}: "{t.dxf.text[:40]}" plots {h:.2f} mm, not a lettering size')
            seen = set()
            for dim in block.query('DIMENSION'):
                key = tuple(round(c, 2) for p in (dim.dxf.defpoint2, dim.dxf.defpoint3) for c in p)
                key = tuple(sorted([key[:3], key[3:]]))
                if key in seen:
                    findings.append(f'{layout.name}: duplicate dimension in {ids[ins.dxf.name]["side"]}')
                seen.add(key)
                geo = doc.blocks.get(dim.dxf.geometry) if dim.dxf.hasattr('geometry') else None
                for mt in (geo.query('MTEXT') if geo is not None else []):
                    h = mt.dxf.char_height * k
                    if h < minimum - 1e-6:
                        findings.append(f'{layout.name}: dimension "{mt.text}" plots {h:.2f} mm < {minimum} mm')
                    if re.search(r'\.0+$', mt.text):
                        findings.append(f'{layout.name}: dimension "{mt.text}" shows trailing zeros')
                    if not dim.dxf.get('text') and mt.text != fmt_length(dim.get_measurement(), s):
                        findings.append(f'{layout.name}: dimension reads "{mt.text}", measured {fmt_length(dim.get_measurement(), s)} {s["dimensioning"]["units"].lower()}')
    findings += _overlaps(doc)
    term = s['dimensioning']['terminator'].upper()
    for space in _all_spaces(doc):
        for dim in space.query('DIMENSION'):
            geo = doc.blocks.get(dim.dxf.geometry) if dim.dxf.hasattr('geometry') else None
            arrows = {i.dxf.name.upper().lstrip('_') for i in geo.query('INSERT')} if geo is not None else set()
            if arrows and arrows != {term}:
                findings.append(f'dimension terminators {sorted(arrows)} on {dim.dxf.layer}; one style ({term}) in the whole drawing')
                break
    for space in _all_spaces(doc):
        for h in space.query('HATCH'):
            if h.dxf.solid_fill == 0 and h.dxf.get('lineweight', -1) != _lw(s['hatching']['line_width_mm']):
                findings.append(f'hatch {h.dxf.pattern_name} on {h.dxf.layer} not thin')
                break
    return dict(passed=not findings, findings=findings, legacy_findings=legacy, standards_version=s['meta']['version'])
