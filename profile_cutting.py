"""Cut list for fixing profiles (U-channels, angles, rails) nested onto stock bar lengths.

PRELIMINARY - NOT FOR ORDERING. Inputs, never defaults:
  * pieces: every profile piece at its real length (for example each channel run);
  * stock: the bar lengths the supplier sells, per profile;
  * kerf_mm: the saw blade width.
A missing stock length or kerf is an RFI and no bars are planned for it. A piece longer than every
stock length is left unplaced with an RFI: joining two bars is an engineering decision (splice
detail, position over a bracket), not something this module picks.

Kerf model: one kerf between two cuts on the same bar; factory bar ends are taken as square. The
offcut is what is left after the last cut and its kerf. Waste = bar length bought - net length cut.

Method, per profile: first-fit decreasing (longest piece first) for each stock length the input
gives, then each bar is moved to the shortest stock length that still holds its cuts, and the plan
that buys the least total length wins. Heuristic, not a proof of optimum: bar_count_min is the
lower bound no plan can beat (net length / longest stock length, rounded up).
"""
from __future__ import annotations

import math
from typing import Annotated, Any, Dict, Iterable, List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

STATUS = 'PRELIMINARY - NOT FOR ORDERING'
Length = Annotated[float, Field(gt=0, le=20000)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class ProfilePiece(_Strict):
    id: str = Field(min_length=1, max_length=40)
    profile: str = Field(min_length=1, max_length=60)
    length_mm: Length


class ProfileStock(_Strict):
    profile: str = Field(min_length=1, max_length=60)
    lengths_mm: List[Length] = Field(min_length=1, max_length=10)


class ProfileCuttingRequest(_Strict):
    pieces: List[ProfilePiece] = Field(min_length=1, max_length=5000)
    stock: List[ProfileStock] = Field(default_factory=list, max_length=50)
    kerf_mm: Optional[float] = Field(default=None, ge=0, le=20)

    @model_validator(mode='after')
    def _unique(self):
        ids = [p.id for p in self.pieces]
        if len(ids) != len(set(ids)):
            raise ValueError('piece ids must be unique')
        profiles = [s.profile for s in self.stock]
        if len(profiles) != len(set(profiles)):
            raise ValueError('one stock entry per profile')
        return self


def pieces_from_channels(channels: Iterable[Dict[str, Any]], profile: str) -> List[ProfilePiece]:
    """Channel runs as the GRES fixing layout gives them ({x, y0, y1, ...}, mm) -> pieces at their
    real length. Shape taken from the fixing-layout branch, which is not in main yet."""
    return [ProfilePiece(id=f'CH-{i:03d}', profile=profile, length_mm=abs(c['y1'] - c['y0']))
            for i, c in enumerate(channels, 1)]


def _used(cuts: List[float], kerf: float) -> float:
    return sum(cuts) + max(len(cuts) - 1, 0) * kerf


def _ffd(pieces: List[ProfilePiece], length: float, kerf: float) -> List[List[ProfilePiece]]:
    bars: List[List[ProfilePiece]] = []
    for p in sorted(pieces, key=lambda p: (-p.length_mm, p.id)):
        for bar in bars:
            if _used([q.length_mm for q in bar], kerf) + kerf + p.length_mm <= length + 1e-9:
                bar.append(p)
                break
        else:
            bars.append([p])
    return bars


def _bar(n: int, cuts: List[ProfilePiece], stock: List[float], kerf: float) -> Dict[str, Any]:
    used = _used([c.length_mm for c in cuts], kerf)
    length = min(L for L in stock if L >= used - 1e-9)
    net = sum(c.length_mm for c in cuts)
    return dict(bar=n, stock_mm=length, cuts=[dict(id=c.id, length_mm=c.length_mm) for c in cuts],
                net_mm=round(net, 3), kerf_loss_mm=round(length - net - max(length - used - kerf, 0), 3),
                offcut_mm=round(max(length - used - kerf, 0), 3))


def _nest(pieces: List[ProfilePiece], stock: List[float], kerf: float) -> List[Dict[str, Any]]:
    best = None
    for L in sorted(set(stock)):
        if any(p.length_mm > L + 1e-9 for p in pieces):
            continue
        bars = [_bar(i, cuts, stock, kerf) for i, cuts in enumerate(_ffd(pieces, L, kerf), 1)]
        key = (sum(b['stock_mm'] for b in bars), len(bars), L)
        if best is None or key < best[0]:
            best = (key, bars)
    return best[1] if best else []


def plan_cuts(request: ProfileCuttingRequest) -> Dict[str, Any]:
    rfis: List[dict] = []

    def rfi(field: str, message: str) -> None:
        rfis.append({'id': f'PRF-{len(rfis) + 1:03d}', 'field': field, 'message': message})

    stock = {s.profile: list(s.lengths_mm) for s in request.stock}
    kerf = request.kerf_mm
    if kerf is None:
        rfi('kerf_mm', 'Give the saw kerf for cutting the profiles; no bars are planned without it.')
    profiles = []
    for name in sorted({p.profile for p in request.pieces}):
        pieces = [p for p in request.pieces if p.profile == name]
        net = sum(p.length_mm for p in pieces)
        out = dict(profile=name, pieces=len(pieces), net_mm=round(net, 3), stock_lengths_mm=stock.get(name),
                   bars=[], unplaced=[], bar_count=None, bar_count_min=None, purchased_mm=None, waste_mm=None,
                   waste_pct=None, status='RFI_REQUIRED')
        if name not in stock:
            rfi(f'stock_length:{name}', f'Give the stock bar length(s) the supplier sells for {name}.')
        if name not in stock or kerf is None:
            profiles.append(out)
            continue
        longest = max(stock[name])
        too_long = [p for p in pieces if p.length_mm > longest + 1e-9]
        for p in too_long:
            out['unplaced'].append(dict(id=p.id, length_mm=p.length_mm, reason='longer than every stock length'))
            rfi(f'splice:{p.id}', f'{name} piece {p.id} is {p.length_mm:g} mm, longer than every stock length '
                                  f'({longest:g} mm): give the splice detail and position.')
        placed = [p for p in pieces if p not in too_long]
        bars = _nest(placed, stock[name], kerf)
        bought = sum(b['stock_mm'] for b in bars)
        placed_net = sum(p.length_mm for p in placed)
        out.update(bars=bars, bar_count=len(bars), bar_count_min=math.ceil(placed_net / longest - 1e-9),
                   purchased_mm=round(bought, 3), net_mm=round(placed_net, 3),
                   waste_mm=round(bought - placed_net, 3),
                   waste_pct=round(100 * (bought - placed_net) / bought, 1) if bought else 0.0,
                   status='RFI_REQUIRED' if too_long else 'PLANNED')
        profiles.append(out)
    return dict(status=STATUS, kerf_mm=kerf, profiles=profiles, rfis=rfis)
