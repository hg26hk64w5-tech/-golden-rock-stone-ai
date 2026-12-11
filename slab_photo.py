"""Stones laid out on a photo of the real slab, around hand-marked defects, and a facade preview
cut from that photo (so the veining shown is the slab's own).

Like the slab-photo workflows described publicly for DDL, EasySTONE (DDXPhoto) and HS工具箱 (彩排
rehearsal layout). Own implementation from those public descriptions.

Scale: the photo must be cropped to the slab edges and taken straight on; its width and height
then map to the slab's width and height in mm. A photo whose shape does not match the slab is
refused rather than stretched. Lens distortion and colour are not corrected.

Coordinates: slab mm, origin at the slab's bottom-left corner, y up (same as the nesting tools).
Defects may be given in mm or in photo pixels (origin top-left, y down, as an image viewer shows).
"""
from __future__ import annotations

import io
from typing import Any, Dict, List, Literal, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.validation import explain_validity

from cladding import PlanRequest, plan
from irregular_nesting import MAX_INSTANCES, PRELIMINARY, Part, Slab, _rotations, _Sheet, _r
from stone_set import stones_from_plan

MAX_PHOTO_BYTES = 25 * 1024 * 1024
MAX_PHOTO_PIXELS = 40_000_000      # about a 50 MP phone photo is refused; a 12-24 MP one is fine
ASPECT_TOLERANCE = 0.03            # photo shape vs slab shape
PHOTO_FORMATS = {'JPEG', 'PNG'}


class PhotoError(ValueError):
    """Photo refused; status is the HTTP code to answer with."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


class Defect(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    label: str = Field(default='', max_length=60)
    outline: List[Tuple[float, float]] = Field(min_length=3, max_length=200)
    # No default: mm = slab coordinates (origin bottom-left); px = photo pixels (origin top-left).
    unit: Literal['mm', 'px']

    @field_validator('outline')
    @classmethod
    def _valid(cls, pts):
        poly = Polygon(pts)
        if not poly.is_valid:
            raise ValueError('defect outline is not a simple polygon: ' + explain_validity(poly))
        if poly.area <= 0:
            raise ValueError('defect outline has no area')
        return pts


class SlabPhotoRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    slab: Slab
    defects: List[Defect] = Field(default_factory=list, max_length=50)
    # Either the wall plan (stones keep their wall positions, so a facade preview can be made) ...
    plan: Optional[PlanRequest] = None
    # ... or loose parts (layout on the slab only).
    parts: Optional[List[Part]] = Field(default=None, min_length=1, max_length=200)
    # For plan stones only: True when this stone has no vein direction to keep (then they may turn).
    no_grain: bool = False
    rotation_step_deg: Literal[90, 45, 15] = 90

    @model_validator(mode='after')
    def _one_source(self):
        if (self.plan is None) == (self.parts is None):
            raise ValueError('give either plan or parts')
        if self.parts is not None and self.no_grain:
            raise ValueError('no_grain applies to plan stones; for parts set it on each part')
        return self


# ---------------------------------------------------------------- photo

def load_photo(data: bytes) -> Image.Image:
    if len(data) > MAX_PHOTO_BYTES:
        raise PhotoError(f'Photo is larger than {MAX_PHOTO_BYTES // (1024 * 1024)} MB.', 413)
    try:
        img = Image.open(io.BytesIO(data))
    except Exception:
        raise PhotoError('Not a JPEG or PNG photo.')
    if img.format not in PHOTO_FORMATS:
        raise PhotoError('Not a JPEG or PNG photo.')
    w, h = img.size  # read from the header, before any pixel is decoded
    if w * h > MAX_PHOTO_PIXELS:
        raise PhotoError(f'Photo has {w * h / 1e6:.0f} MP; the limit is {MAX_PHOTO_PIXELS / 1e6:.0f} MP. '
                         'Resize it first.', 413)
    try:
        img = ImageOps.exif_transpose(img)  # phone photos store their rotation in EXIF
        img = img.convert('RGB')
    except Exception:
        raise PhotoError('The photo could not be read.')
    return img


def check_scale(size: Tuple[int, int], slab: Slab) -> Tuple[float, float]:
    """mm per photo pixel along x and y. Refuses a photo whose shape is not the slab's."""
    w, h = size
    photo, real = w / h, slab.width_mm / slab.height_mm
    if abs(photo / real - 1) > ASPECT_TOLERANCE:
        raise PhotoError(f'The photo is {w} x {h} px (ratio {photo:.3f}) but the slab is '
                         f'{slab.width_mm:g} x {slab.height_mm:g} mm (ratio {real:.3f}). Crop the photo to the '
                         'slab edges, taken straight on, or check the slab size.')
    return slab.width_mm / w, slab.height_mm / h


def _defects_mm(req: SlabPhotoRequest, scale: Tuple[float, float]) -> List[Dict[str, Any]]:
    kx, ky = scale
    slab_box = box(0, 0, req.slab.width_mm, req.slab.height_mm)
    out = []
    for i, d in enumerate(req.defects, 1):
        pts = d.outline if d.unit == 'mm' else [(x * kx, req.slab.height_mm - y * ky) for x, y in d.outline]
        poly = Polygon(pts).intersection(slab_box)
        if poly.is_empty or poly.area <= 0:
            raise PhotoError(f'Defect D{i} lies outside the slab.')
        hull = poly if poly.geom_type == 'Polygon' else poly.convex_hull
        out.append(dict(id=f'D{i}', label=d.label, unit_given=d.unit, area_m2=round(hull.area / 1e6, 4),
                        outline_mm=[[_r(x), _r(y)] for x, y in list(hull.exterior.coords)[:-1]], poly=hull))
    return out


# ---------------------------------------------------------------- layout

def _instances(req: SlabPhotoRequest) -> List[Dict[str, Any]]:
    """Each stone / part with its outline as drawn (grain along +y) and its wall position if known."""
    if req.plan is not None:
        stones = stones_from_plan(req.plan, plan(req.plan))
        out = []
        for s in stones:
            w, h = s['width_mm'], s['height_mm']
            part = Part(id=s['panel_id'], outline_mm=[(0, 0), (w, 0), (w, h), (0, h)], no_grain=req.no_grain)
            out.append(dict(id=s['panel_id'], part=part, wall=(s['x_mm'], s['y_mm'], w, h)))
        return out
    return [dict(id=p.id if p.quantity == 1 else f'{p.id}#{n}', part=p, wall=None)
            for p in req.parts for n in range(1, p.quantity + 1)]


def slab_layout(req: SlabPhotoRequest, size: Tuple[int, int]) -> Dict[str, Any]:
    """Place every stone on the one slab in the photo, clear of the trim, the kerf and the defects."""
    s = req.slab
    scale = check_scale(size, s)
    defects = _defects_mm(req, scale)
    items = _instances(req)
    if len(items) > MAX_INSTANCES:
        raise PhotoError(f'{len(items)} stones in one request; the limit is {MAX_INSTANCES}.')
    usable = box(s.edge_trim_mm, s.edge_trim_mm, s.width_mm - s.edge_trim_mm, s.height_mm - s.edge_trim_mm)
    sheet = _Sheet(usable, s.kerf_mm)
    for d in defects:
        sheet.add_obstacle(d['poly'])
    rots = {}
    for it in items:
        key = id(it['part'])
        if key not in rots:
            rots[key] = _rotations(it['part'], req.rotation_step_deg)
        it['rots'] = rots[key]
    items.sort(key=lambda it: (-it['rots'][0][1].area, it['id']))

    placed, unplaced = [], []
    for it in items:
        best = None
        for angle, shape in it['rots']:
            if (it['part'].id, angle) in sheet.failed:
                continue
            pos = sheet.place(shape)
            if pos is None:
                sheet.failed.add((it['part'].id, angle))
            elif best is None or (pos[1], pos[0], angle) < (best[1][1], best[1][0], best[0]):
                best = (angle, pos, shape)
        if best is None:
            too_big = not any(usable.covers(affinity.translate(sh, s.edge_trim_mm, s.edge_trim_mm))
                              for _, sh in it['rots'])
            unplaced.append(dict(id=it['id'], reason='larger than the trimmed slab' if too_big else
                                 'no defect-free room left on this slab'))
            continue
        angle, (x, y), shape = best
        poly = affinity.translate(shape, x, y)
        info = dict(id=it['id'], rotation_deg=angle, no_grain=it['part'].no_grain, x_mm=_r(x), y_mm=_r(y),
                    area_m2=round(poly.area / 1e6, 4),
                    outline_mm=[[_r(a), _r(b)] for a, b in list(poly.exterior.coords)[:-1]],
                    source_outline_mm=[[_r(a), _r(b)] for a, b in
                                       list(it['rots'][0][1].exterior.coords)[:-1]])
        if it['wall']:
            wx, wy, ww, wh = it['wall']
            info['wall'] = dict(x_mm=_r(wx), y_mm=_r(wy), width_mm=_r(ww), height_mm=_r(wh))
        sheet.add(poly, info)
        placed.append(info)

    slab_m2 = s.width_mm * s.height_mm / 1e6
    used = sum(p['area_m2'] for p in placed)
    notes = []
    if unplaced:
        notes.append(f'{len(unplaced)} stone(s) do not fit on this slab; they need another slab.')
    if not defects:
        notes.append('No defect zones were marked; the whole slab was treated as usable.')
    return dict(
        status=PRELIMINARY,
        slab_size_mm=[s.width_mm, s.height_mm], kerf_mm=s.kerf_mm, edge_trim_mm=s.edge_trim_mm,
        photo_px=list(size), mm_per_px=[round(scale[0], 4), round(scale[1], 4)],
        defects=[{k: v for k, v in d.items() if k != 'poly'} for d in defects],
        placed=placed, unplaced=unplaced, stones_total=len(items),
        yield_pct=round(100 * used / slab_m2, 2),
        facade_preview=req.plan is not None,
        wall_size_mm=[req.plan.width_mm, req.plan.height_mm] if req.plan is not None else None,
        notes=notes,
        limitations=['Photo must be cropped to the slab edges and taken straight on; lens distortion is '
                     'not corrected.',
                     'Only the defects marked by hand are avoided; anything not marked is treated as good '
                     'stone.',
                     'Screen colours are not the stone colours; check the slab itself before cutting.'])


# ---------------------------------------------------------------- pictures

def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow without the scalable default font
        return ImageFont.load_default()


def _header(width: int, lines: List[Tuple[str, int, str]]) -> Image.Image:
    height = 20 + sum(sz + 12 for _, sz, _ in lines)
    band = Image.new('RGB', (width, height), 'white')
    d = ImageDraw.Draw(band)
    y = 14
    for text, sz, colour in lines:
        d.text((24, y), text, fill=colour, font=_font(sz))
        y += sz + 12
    return band


def _stack(*parts: Image.Image) -> Image.Image:
    w = max(p.width for p in parts)
    out = Image.new('RGB', (w, sum(p.height for p in parts)), 'white')
    y = 0
    for p in parts:
        out.paste(p, (0, y))
        y += p.height
    return out


def _footer(width: int, text: str) -> Image.Image:
    band = Image.new('RGB', (width, 40), 'white')
    ImageDraw.Draw(band).text((width - 24, 12), text, fill='#555555', font=_font(16), anchor='ra')
    return band


def layout_png(photo: Image.Image, result: Dict[str, Any], width: int = 1600) -> bytes:
    """The slab photo with the stones drawn on it (blue outlines) and the defects in red."""
    sw, sh = result['slab_size_mm']
    k = width / photo.width
    view = photo.resize((width, max(1, round(photo.height * k))), Image.LANCZOS)
    mx, my = view.width / sw, view.height / sh

    def P(x, y):
        return x * mx, (sh - y) * my
    over = Image.new('RGBA', view.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    t = result['edge_trim_mm']
    d.rectangle([P(t, sh - t), P(sw - t, t)], outline=(255, 255, 255, 200), width=2)
    for df in result['defects']:
        pts = [P(x, y) for x, y in df['outline_mm']]
        d.polygon(pts, fill=(220, 30, 30, 90), outline=(220, 30, 30, 255), width=3)
        c = Polygon(df['outline_mm']).centroid
        d.text(P(c.x, c.y), df['id'], fill=(255, 255, 255, 255), font=_font(22), anchor='mm',
               stroke_width=3, stroke_fill=(160, 0, 0, 255))
    for p in result['placed']:
        pts = [P(x, y) for x, y in p['outline_mm']]
        d.polygon(pts, fill=(40, 110, 220, 22), outline=(20, 80, 200, 255), width=3)
        c = Polygon(p['outline_mm']).representative_point()
        label = p['id'] + (f" {p['rotation_deg']}°" if p['rotation_deg'] else '')
        d.text(P(c.x, c.y), label, fill=(255, 255, 255, 255), font=_font(20), anchor='mm',
               stroke_width=3, stroke_fill=(10, 50, 140, 255))
    view = Image.alpha_composite(view.convert('RGBA'), over).convert('RGB')
    head = _header(width, [
        ('Stones on the slab photo', 30, 'black'),
        (f"{len(result['placed'])} of {result['stones_total']} stones placed · {len(result['defects'])} defect "
         f"zone{'' if len(result['defects']) == 1 else 's'} avoided (red) · yield {result['yield_pct']}% · "
         f"kerf {result['kerf_mm']:g} mm", 20, 'black'),
        (f"Slab {sw:g} x {sh:g} mm · 1 px = {result['mm_per_px'][0]:g} mm · white dashed line = edge trim"
         + (f" · not placed: {', '.join(u['id'] for u in result['unplaced'][:8])}"
            + (' ...' if len(result['unplaced']) > 8 else '') if result['unplaced'] else ''), 17, '#555555')])
    return _png(_stack(head, view, _footer(width, PRELIMINARY)))


def _affine_slab_from_source(p: Dict[str, Any]) -> np.ndarray:
    """3x3 matrix taking a point of the stone as drawn (source outline) to slab mm."""
    src = np.array(p['source_outline_mm'], dtype=float)
    dst = np.array(p['outline_mm'], dtype=float)
    idx = [0, 1, len(src) - 1]
    a = np.hstack([src[idx], np.ones((3, 1))])
    m = np.linalg.solve(a, dst[idx])  # 3x2
    out = np.eye(3)
    out[:2, :] = m.T
    return out


def facade_png(photo: Image.Image, result: Dict[str, Any], width: int = 1400) -> bytes:
    """The wall as it would look: each stone filled with its own piece of the slab photo."""
    if not result.get('facade_preview'):
        raise PhotoError('A facade preview needs the wall plan (send plan, not parts).')
    ww, wh = result['wall_size_mm']
    sw, sh = result['slab_size_mm']
    k = width / ww
    canvas = Image.new('RGB', (width, max(1, round(wh * k))), (205, 205, 205))
    d = ImageDraw.Draw(canvas)
    # photo px from slab mm: u = x / kx, v = (sh - y) / ky
    kx, ky = sw / photo.width, sh / photo.height
    photo_from_slab = np.array([[1 / kx, 0, 0], [0, -1 / ky, sh / ky], [0, 0, 1]])
    for p in result['placed']:
        wall = p['wall']
        x0, y_top = wall['x_mm'] * k, (wh - wall['y_mm'] - wall['height_mm']) * k
        bw, bh = max(1, round(wall['width_mm'] * k)), max(1, round(wall['height_mm'] * k))
        # output pixel (i, j) in this stone's box -> stone mm as drawn (x right, y up from its bottom)
        stone_from_box = np.array([[1 / k, 0, 0], [0, -1 / k, wall['height_mm']], [0, 0, 1]])
        m = photo_from_slab @ _affine_slab_from_source(p) @ stone_from_box
        tile = photo.transform((bw, bh), Image.AFFINE, tuple(m[:2, :].ravel()), resample=Image.BICUBIC)
        canvas.paste(tile, (round(x0), round(y_top)))
    joint = (245, 245, 245)
    for p in result['placed']:
        wall = p['wall']
        x0, y0 = wall['x_mm'] * k, (wh - wall['y_mm'] - wall['height_mm']) * k
        d.rectangle([x0, y0, x0 + wall['width_mm'] * k, y0 + wall['height_mm'] * k], outline=joint, width=2)
    head = _header(width, [
        ('Facade preview from the slab photo', 30, 'black'),
        (f"{len(result['placed'])} of {result['stones_total']} stones cut from this slab; grey = not on this slab"
         + (f" ({', '.join(u['id'] for u in result['unplaced'][:8])}"
            + (' ...' if len(result['unplaced']) > 8 else '') + ')' if result['unplaced'] else ''), 19, 'black'),
        (f"Wall {ww:g} x {wh:g} mm · each stone shows its own piece of the slab, turned as cut · "
         "colours are only as good as the photo", 17, '#555555')])
    return _png(_stack(head, canvas, _footer(width, PRELIMINARY)))


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, 'PNG', optimize=True)
    return buf.getvalue()
