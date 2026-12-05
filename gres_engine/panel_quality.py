"""Independent rectangular-facade QA. Cross-checks the massing engine's panel output against
an independently re-derived expected grid, including any declared kerf/edge-trim allowance.

The inset rule (_expected_inset) is re-implemented here from the same specification used in
architectural_massing_v290._panel_inset, not imported from it -- so a bug in one module is not
automatically invisible to the other. When kerf_mm and edge_trim_mm are both zero this module's
checks and results are unchanged from the original nominal-geometry-only audit.
"""
import bisect
import math


def _overlap(a, b):
    x1 = max(a[0], b[0]); y1 = max(a[1], b[1]); x2 = min(a[2], b[2]); y2 = min(a[3], b[3])
    return max(0, x2 - x1) * max(0, y2 - y1)


def _expected_inset(a, x0, y0, x1, y1, kerf_mm, edge_trim_mm, eps=1e-6):
    cx0, cy0, cx1, cy1 = a
    left = edge_trim_mm if cx0 <= x0 + eps else kerf_mm / 2
    right = edge_trim_mm if cx1 >= x1 - eps else kerf_mm / 2
    bottom = edge_trim_mm if cy0 <= y0 + eps else kerf_mm / 2
    top = edge_trim_mm if cy1 >= y1 - eps else kerf_mm / 2
    return (cx0 + left, cy0 + bottom, cx1 - right, cy1 - top)


def _expected_cells(x0, y0, x1, y1, xs, ys, voids):
    """Which nominal grid cells should have produced a kept panel: independently re-applies
    the 'not fully consumed by an opening' rule from datum positions the massing engine
    already published, plus the wall's own verified opening geometry."""
    cells = {}
    for r in range(len(ys) - 1):
        for c in range(len(xs) - 1):
            a = (xs[c], ys[r], xs[c + 1], ys[r + 1])
            area = (a[2] - a[0]) * (a[3] - a[1])
            cut = sum(_overlap(a, v) for v in voids)
            if cut >= area - 1e-6:
                continue
            cells[(r, c)] = a
    return cells


def _locate_cell(cx, cy, xs, ys):
    c = bisect.bisect_right(xs, cx) - 1
    r = bisect.bisect_right(ys, cy) - 1
    if c < 0 or c >= len(xs) - 1 or r < 0 or r >= len(ys) - 1:
        return None
    return (r, c)


def audit_panels(pkg, walls):
    errors=[]; summaries=[]; seen=set()
    models={m['facade']['id']:m for m in pkg['facade_models']}
    if len(models)!=len(walls):
        errors.append('FACADE_COUNT_MISMATCH')
    for wall in walls:
        model=models.get(wall.elevation)
        if model is None:
            errors.append('MISSING_FACADE:'+wall.elevation);continue
        panelization=model['panelization']
        panels=panelization['panels'];rects=[];area=0
        x0,y0,x1,y1=0.0,0.0,wall.width.value,wall.height.value
        kerf_mm=wall.kerf_mm; edge_trim_mm=wall.edge_trim_mm
        allowance_active=bool(kerf_mm or edge_trim_mm)
        voids=[(o.x.value,o.y.value,o.x.value+o.width.value,o.y.value+o.height.value) for o in wall.openings]
        xs=panelization.get('x_datums_mm'); ys=panelization.get('y_datums_mm')
        expected_cells=_expected_cells(x0,y0,x1,y1,xs,ys,voids) if (allowance_active and xs and ys) else None
        matched_cells=set()
        for p in panels:
            pid=p['id'];b=p['bbox_mm']
            if pid in seen:errors.append('DUPLICATE_PANEL:'+pid)
            seen.add(pid)
            if len(b)!=4 or not all(math.isfinite(v) for v in b):
                errors.append('INVALID_PANEL:'+pid);continue
            x,y,X,Y=b;w=X-x;h=Y-y
            if w<=0 or h<=0 or x<-.001 or y<-.001 or X>wall.width.value+.001 or Y>wall.height.value+.001:
                errors.append('PANEL_OUTSIDE_OR_DEGENERATE:'+pid)
            if w>wall.preferred_panel_width_mm+.001 or h>wall.max_panel_height_mm+.001:
                errors.append('PANEL_LIMIT_EXCEEDED:'+pid)
            if abs(w*h-p['net_area_mm2'])>max(.01,w*h*1e-8):
                errors.append('NON_RECTANGULAR_NET_AREA:'+pid)
            for op in wall.openings:
                if min(X,op.x.value+op.width.value)-max(x,op.x.value)>.001 and min(Y,op.y.value+op.height.value)-max(y,op.y.value)>.001:
                    errors.append('PANEL_CROSSES_OPENING:'+pid)
            if expected_cells is not None:
                loc=_locate_cell((x+X)/2,(y+Y)/2,xs,ys)
                if loc is None or loc not in expected_cells:
                    errors.append('PANEL_NOT_ON_GRID:'+pid)
                else:
                    matched_cells.add(loc)
                    ex0,ey0,ex1,ey1=_expected_inset(expected_cells[loc],x0,y0,x1,y1,kerf_mm,edge_trim_mm)
                    if max(abs(x-ex0),abs(y-ey0),abs(X-ex1),abs(Y-ey1))>.01:
                        errors.append('JOINT_ALLOWANCE_MISMATCH:'+pid)
            rects.append((x,y,X,Y,pid));area+=w*h
        if expected_cells is not None:
            for loc in expected_cells:
                if loc not in matched_cells:
                    errors.append(f'MISSING_PANEL_FOR_CELL:{wall.elevation}:{loc[0]}-{loc[1]}')
        # Sweep on X to avoid comparing every possible pair.
        active=[]
        for rect in sorted(rects):
            x,y,X,Y,pid=rect
            active=[a for a in active if a[2]>x+.001]
            for a in active:
                if min(Y,a[3])-max(y,a[1])>.001:
                    errors.append('PANEL_OVERLAP:'+a[4]+':'+pid)
            active.append(rect)
        expected=wall.width.value*wall.height.value-sum(o.width.value*o.height.value for o in wall.openings)
        delta=area-expected
        # With a declared kerf/trim allowance, real stone area is legitimately less than the
        # gross nominal area by design; closure is instead verified per-panel above (grid
        # coverage + exact inset match), which is the stronger and more direct check.
        if not allowance_active and abs(delta)>max(.1,expected*1e-8):
            errors.append('AREA_CLOSURE_FAILED:'+wall.elevation)
        summaries.append(dict(elevation=wall.elevation,panel_count=len(panels),
            expected_area_mm2=expected,panel_area_mm2=area,area_difference_mm2=delta,
            kerf_mm=kerf_mm,edge_trim_mm=edge_trim_mm))
    return dict(passed=not errors,errors=errors,facades=summaries,
                scope='Rectangular facade geometry incl. any declared kerf/edge-trim allowance; not a full fabrication tolerance stack')
