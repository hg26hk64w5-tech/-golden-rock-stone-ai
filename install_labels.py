"""Installation sequence per wall and one QR label per stone (PDF), from the wall planner stones.

Sequence: the order the site team fixes the stones. It is only numbered from a rule the user
states (SequenceRule); nothing is assumed. Without a rule the stones keep their marks, the
sequence stays empty and an RFI says so.

Labels: one page per stone, page size = label size (thermal label printers print one label per
page). Each label has a QR code whose text is the stone's identity, readable offline by any QR
app (no web address, no server):
    GRS1;W=<wall>;P=<panel id>;M=<mark>;S=<sequence or ->;D=<width>x<height>x<thickness>
and the same facts in print: mark, wall, panel id, install number, size.
Output is PRELIMINARY - NOT FOR FABRICATION, like every other fabrication output.
"""
from __future__ import annotations

import io
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

PRELIMINARY = 'PRELIMINARY - NOT FOR FABRICATION'
QR_PREFIX = 'GRS1'


class SequenceRule(BaseModel):
    """How the site team installs the stones of one wall. Every field must be stated."""
    model_config = ConfigDict(extra='forbid')
    # courses = row by row from the bottom course up; columns = column by column, each bottom up.
    order: Literal['courses', 'columns']
    # Where stone no. 1 is, seen from the front of the wall.
    start_corner: Literal['bottom-left', 'bottom-right']
    # True = snake: every second course (or column) runs back the other way.
    alternate: bool
    source: Optional[str] = Field(default=None, max_length=200)


class LabelOptions(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    width_mm: float = Field(default=100, ge=50, le=210)
    height_mm: float = Field(default=60, ge=30, le=297)
    project: Optional[str] = Field(default=None, max_length=40)


def _key(v: float) -> float:
    return round(float(v), 1)


def install_sequence(stones: List[Dict[str, Any]], rule: Optional[SequenceRule]) -> Dict[str, Any]:
    """Number the stones of each wall by the stated rule. Sets stone['sequence'] (1..n per wall,
    or None without a rule) and returns {rule, rfis, walls: {wall_id: [panel ids in order]}}."""
    for s in stones:
        s['sequence'] = None
    if rule is None:
        return dict(rule=None, walls={}, rfis=[dict(
            id='SEQ-001', field='sequence.rule',
            question='State the installation sequence: courses or columns, the starting bottom corner '
                     'and whether every second course runs back. Stones stay unnumbered until then.')])
    walls: Dict[str, List[str]] = {}
    by_wall: Dict[Any, List[Dict[str, Any]]] = {}
    for s in stones:
        by_wall.setdefault(s['wall_id'], []).append(s)
    from_left = rule.start_corner == 'bottom-left'
    for wall_id, ws in by_wall.items():
        line_key, along_key = ('y_mm', 'x_mm') if rule.order == 'courses' else ('x_mm', 'y_mm')
        lines: Dict[float, List[Dict[str, Any]]] = {}
        for s in ws:
            lines.setdefault(_key(s[line_key]), []).append(s)
        line_order = sorted(lines)                      # courses: bottom up
        if rule.order == 'columns' and not from_left:
            line_order.reverse()                        # columns: from the starting side
        ordered: List[Dict[str, Any]] = []
        for i, k in enumerate(line_order):
            if rule.order == 'courses':
                forward = from_left
            else:
                forward = True                          # each column is installed bottom up
            if rule.alternate and i % 2 == 1:
                forward = not forward
            ordered += sorted(lines[k], key=lambda s: (s[along_key], s['panel_id']), reverse=not forward)
        for n, s in enumerate(ordered, 1):
            s['sequence'] = n
        walls[wall_id] = [s['panel_id'] for s in ordered]
    return dict(rule=rule.model_dump(), walls=walls, rfis=[])


def _fmt(v: float) -> str:
    return f'{v:.1f}'.rstrip('0').rstrip('.')


def qr_payload(stone: Dict[str, Any]) -> str:
    seq = stone.get('sequence')
    size = 'x'.join(_fmt(stone[k]) for k in ('width_mm', 'height_mm', 'thickness_mm'))
    parts = [QR_PREFIX, f"W={stone['wall_id']}", f"P={stone['panel_id']}", f"M={stone['mark']}",
             f"S={seq if seq is not None else '-'}", f'D={size}']
    return ';'.join(p.replace('\n', ' ') for p in parts)


def qr_drawing(payload: str, side_pt: float) -> Drawing:
    widget = QrCodeWidget(payload, barLevel='M', barBorder=4)
    x0, y0, x1, y1 = widget.getBounds()
    d = Drawing(side_pt, side_pt, transform=[side_pt / (x1 - x0), 0, 0, side_pt / (y1 - y0), 0, 0])
    d.add(widget)
    return d


def _printable(text: str) -> bool:
    """The label fonts (Helvetica) print Windows-1252 text only."""
    try:
        text.encode('cp1252')
        return True
    except UnicodeEncodeError:
        return False


def unprintable_fields(stones: List[Dict[str, Any]], options: LabelOptions) -> List[str]:
    bad = set()
    for s in stones:
        for f in ('wall_id', 'panel_id', 'mark'):
            if not _printable(str(s[f])):
                bad.add(f)
    if options.project and not _printable(options.project):
        bad.add('project')
    return sorted(bad)


def labels_pdf(stones: List[Dict[str, Any]], options: LabelOptions) -> bytes:
    """One label page per stone, in installation order when the stones are numbered."""
    bad = unprintable_fields(stones, options)
    if bad:
        raise ValueError('Label text must use Latin letters (the label font cannot print it): ' + ', '.join(bad))
    order = sorted(stones, key=lambda s: (str(s['wall_id']), s['sequence'] if s.get('sequence') else 10**9,
                                          s['panel_id']))
    total: Dict[Any, int] = {}
    for s in stones:
        total[s['wall_id']] = total.get(s['wall_id'], 0) + 1
    w, h = options.width_mm * mm, options.height_mm * mm
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setTitle('Golden Rock stone labels - ' + PRELIMINARY)
    pad = 3 * mm
    for s in order:
        side = min(h - 2 * pad, w * 0.45)
        renderPDF.draw(qr_drawing(qr_payload(s), side), c, pad, (h - side) / 2)
        c.setLineWidth(0.5)
        c.rect(0.8 * mm, 0.8 * mm, w - 1.6 * mm, h - 1.6 * mm)
        tx = pad + side + 2.5 * mm
        width_left = w - tx - pad
        unit = h / (60 * mm)                # font scale: 1.0 at 60 mm label height
        y = h - pad
        if options.project:
            c.setFont('Helvetica', 7 * unit)
            y -= 7 * unit
            c.drawString(tx, y, options.project[:40])
        c.setFont('Helvetica-Bold', 20 * unit)
        y -= 20 * unit
        c.drawString(tx, y, str(s['mark']))
        seq = s.get('sequence')
        rows = [('Wall', str(s['wall_id'])), ('Panel', str(s['panel_id'])),
                ('Install', f"#{seq} of {total[s['wall_id']]}" if seq else 'RFI - no sequence'),
                ('Size', 'x'.join(_fmt(s[k]) for k in ('width_mm', 'height_mm', 'thickness_mm')) + ' mm')]
        vx = tx + max(c.stringWidth(label, 'Helvetica', 7 * unit) for label, _ in rows) + 2 * mm
        for label, value in rows:
            y -= 11 * unit
            c.setFont('Helvetica', 7 * unit)
            c.drawString(tx, y, label)
            c.setFont('Helvetica-Bold', 9 * unit)
            c.drawString(vx, y, _fit(c, value, 'Helvetica-Bold', 9 * unit, width_left - (vx - tx)))
        c.setFont('Helvetica', 5 * unit)
        c.drawString(tx, pad, PRELIMINARY)
        c.showPage()
    c.save()
    return buf.getvalue()


def _fit(c, text: str, font: str, size: float, room: float) -> str:
    if c.stringWidth(text, font, size) <= room:
        return text
    while text and c.stringWidth(text + '...', font, size) > room:
        text = text[:-1]
    return text + '...'


def _esc(text: Any) -> str:
    return str(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _rule_text(rule: Optional[Dict[str, Any]]) -> str:
    if not rule:
        return 'RFI: installation sequence not stated - stones are not numbered'
    what = 'course by course, bottom up' if rule['order'] == 'courses' else 'column by column, each bottom up'
    snake = ', every second line back the other way' if rule['alternate'] else ''
    src = f" (source: {rule['source']})" if rule.get('source') else ''
    return f"Install {what}, starting {rule['start_corner']}{snake}{src}"


def sequence_elevation_svg(stones: List[Dict[str, Any]], sequence: Dict[str, Any], wall_id: Any = None) -> str:
    """Front elevation of one wall: each stone with its install number (large) and mark (small),
    and a thin line through the stones in install order."""
    walls = sorted({s['wall_id'] for s in stones}, key=str)
    wall = wall_id if wall_id is not None else (walls[0] if walls else '')
    ws = [s for s in stones if s['wall_id'] == wall]
    if not ws:
        raise ValueError('No stones on wall %r' % (wall,))
    wall_w = max(s['x_mm'] + s['width_mm'] for s in ws)
    wall_h = max(s['y_mm'] + s['height_mm'] for s in ws)
    draw_w = 1000.0
    k = draw_w / wall_w
    margin, top = 40.0, 90.0
    width, height = draw_w + 2 * margin, wall_h * k + top + 50

    def X(x):
        return margin + x * k

    def Y(y):
        return top + (wall_h - y) * k
    numbered = any(s.get('sequence') for s in ws)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
           f'viewBox="0 0 {width:.0f} {height:.0f}" font-family="Helvetica, Arial, sans-serif">',
           f'<rect width="{width:.0f}" height="{height:.0f}" fill="#ffffff"/>',
           f'<text x="{margin}" y="34" font-size="24" font-weight="bold">Installation sequence - {_esc(wall)}</text>',
           f'<text x="{margin}" y="62" font-size="16" fill="{"#222" if numbered else "#c00000"}">'
           f'{_esc(_rule_text(sequence.get("rule")))}</text>']
    min_side = min(min(s['width_mm'], s['height_mm']) for s in ws) * k
    big = max(10.0, min(44.0, min_side * 0.42))
    small = max(8.0, min(16.0, min_side * 0.16))
    texts: List[str] = []
    for s in ws:
        x0, y0, sw, sh = X(s['x_mm']), Y(s['y_mm'] + s['height_mm']), s['width_mm'] * k, s['height_mm'] * k
        cx, cy = x0 + sw / 2, y0 + sh / 2
        out.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{sw:.1f}" height="{sh:.1f}" fill="#f3efe6" '
                   f'stroke="#333" stroke-width="1.5"/>')
        if s.get('sequence'):
            texts.append(f'<text x="{cx:.1f}" y="{cy + big * 0.25:.1f}" font-size="{big:.0f}" font-weight="bold" '
                       f'text-anchor="middle" fill="#0b4f9c">{s["sequence"]}</text>')
            texts.append(f'<text x="{cx:.1f}" y="{cy + big * 0.25 + small * 1.4:.1f}" font-size="{small:.0f}" '
                       f'text-anchor="middle" fill="#444">{_esc(s["mark"])} · {_esc(s["panel_id"])}</text>')
        else:
            texts.append(f'<text x="{cx:.1f}" y="{cy + small * 0.35:.1f}" font-size="{small * 1.3:.0f}" '
                       f'text-anchor="middle" fill="#444">{_esc(s["mark"])} · {_esc(s["panel_id"])}</text>')
    if numbered:
        path = sorted((s for s in ws if s.get('sequence')), key=lambda s: s['sequence'])
        pts = ' '.join(f'{X(s["x_mm"] + s["width_mm"] / 2):.1f},{Y(s["y_mm"] + s["height_mm"] * 0.78):.1f}'
                       for s in path)
        out.append(f'<polyline points="{pts}" fill="none" stroke="#0b4f9c" stroke-width="2" '
                   f'stroke-dasharray="6 4" opacity="0.45"/>')
        first = path[0]
        out.append(f'<circle cx="{X(first["x_mm"] + first["width_mm"] / 2):.1f}" '
                   f'cy="{Y(first["y_mm"] + first["height_mm"] * 0.78):.1f}" r="6" fill="#0b4f9c"/>')
    out += texts
    out.append(f'<text x="{margin}" y="{height - 18:.0f}" font-size="14" fill="#555">{PRELIMINARY} · '
               f'view from the front · {len(ws)} stones</text>')
    out.append('</svg>')
    return '\n'.join(out)
