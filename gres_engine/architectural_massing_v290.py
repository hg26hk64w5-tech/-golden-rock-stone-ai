"""v2.90 Architectural Massing + Architecture-Driven Panelization.
Verified project facade geometry controls. Reference benchmark patterns never become controlling geometry.
"""
from __future__ import annotations
from typing import Dict,Any,List,Tuple
import math
from consultant_visual_engine_v280 import A1, build_visual_release, _rect, _line, _txt, _base, _dim_h, _dim_v, _callout, _details, _notes, _setting_plan


def _poly_bbox(poly):
    xs=[p[0] for p in poly]; ys=[p[1] for p in poly]; return min(xs),min(ys),max(xs),max(ys)

def _pt_in_poly(x,y,poly):
    inside=False; j=len(poly)-1
    for i in range(len(poly)):
        xi,yi=poly[i]; xj,yj=poly[j]
        if ((yi>y)!=(yj>y)) and x < (xj-xi)*(y-yi)/((yj-yi) or 1e-12)+xi: inside=not inside
        j=i
    return inside

def _rect_overlap(a,b):
    x1=max(a[0],b[0]); y1=max(a[1],b[1]); x2=min(a[2],b[2]); y2=min(a[3],b[3]); return max(0,x2-x1)*max(0,y2-y1)

def _balanced(total,max_span):
    n=max(1,math.ceil(total/max_span)); q=total/n; return [q]*n

def _panel_inset(a,x0,y0,x1,y1,kerf_mm,edge_trim_mm,eps=1e-6):
    """Shrink a nominal grid cell to the physical stone piece. edge_trim_mm is removed at a
    cell edge that sits on the true facade boundary; half the kerf is removed at every other
    (internal / joint) edge, so two neighbouring panels end up separated by exactly kerf_mm.
    kerf_mm=0 and edge_trim_mm=0 always returns the cell unchanged (identical geometry to the
    original nominal-only panelizer)."""
    cx0,cy0,cx1,cy1=a
    left=edge_trim_mm if cx0<=x0+eps else kerf_mm/2
    right=edge_trim_mm if cx1>=x1-eps else kerf_mm/2
    bottom=edge_trim_mm if cy0<=y0+eps else kerf_mm/2
    top=edge_trim_mm if cy1>=y1-eps else kerf_mm/2
    return (cx0+left,cy0+bottom,cx1-right,cy1-top)

def _normalize_facades(project):
    facades=project.get('facades')
    if facades: return facades
    W=float(project['wall_width_mm']); H=float(project['wall_height_mm'])
    return [{'id':x,'name':n,'verified':bool(project.get('geometry_verified')),'outline':[(0,0),(W,0),(W,H),(0,H)],'openings':project.get('openings',[]),'features':[]} for x,n in [('A','FRONT'),('B','REAR'),('C','LEFT'),('D','RIGHT')]]

def _validate_facade(f):
    errs=[]
    if not f.get('verified'): errs.append(f"FACADE_{f.get('id')}_NOT_VERIFIED")
    poly=f.get('outline') or []
    if len(poly)<4: errs.append(f"FACADE_{f.get('id')}_OUTLINE_INVALID")
    for o in f.get('openings',[]):
        if not o.get('verified'): errs.append(f"{f.get('id')}_{o.get('id','OPENING')}_NOT_VERIFIED")
    for ft in f.get('features',[]):
        if not ft.get('verified'): errs.append(f"{f.get('id')}_{ft.get('id',ft.get('type','FEATURE'))}_NOT_VERIFIED")
    return errs

def _feature_edges(f):
    xs=[]; ys=[]
    for o in f.get('openings',[]): xs += [o['x'],o['x']+o['width']]; ys += [o['y'],o['y']+o['height']]
    for ft in f.get('features',[]):
        b=ft.get('bbox')
        if b: xs += [b[0],b[2]]; ys += [b[1],b[3]]
    for d in f.get('architectural_datums',[]):
        if d.get('axis')=='X': xs.append(d['value_mm'])
        if d.get('axis')=='Y': ys.append(d['value_mm'])
    return xs,ys

def _fill_datums(lo,hi,mandatory,max_span):
    vals=sorted(set([lo,hi]+[v for v in mandatory if lo<v<hi])); out=[vals[0]]
    for a,b in zip(vals,vals[1:]):
        for s in _balanced(b-a,max_span): out.append(out[-1]+s)
    return [round(x,6) for x in out]

def _panelize(f,max_w,max_h,kerf_mm=0.0,edge_trim_mm=0.0):
    poly=f['outline']; x0,y0,x1,y1=_poly_bbox(poly); ex,ey=_feature_edges(f)
    # Rectangular cells are exact only for axis-aligned silhouettes.
    for a,b in zip(poly,poly[1:]+poly[:1]):
        if a[0]!=b[0] and a[1]!=b[1]:
            raise ValueError('NON_ORTHOGONAL_OUTLINE_REQUIRES_POLYGON_CLIPPING')
    if not (math.isfinite(kerf_mm) and kerf_mm>=0 and math.isfinite(edge_trim_mm) and edge_trim_mm>=0):
        raise ValueError('INVALID_JOINT_ALLOWANCE')
    ex += [p[0] for p in poly]
    ey += [p[1] for p in poly]
    xs=_fill_datums(x0,x1,ex,max_w); ys=_fill_datums(y0,y1,ey,max_h); panels=[]; pid=0
    voids=[]
    for o in f.get('openings',[]): voids.append((o['x'],o['y'],o['x']+o['width'],o['y']+o['height']))
    for ft in f.get('features',[]):
        if ft.get('type') in ('VOID','RECESS_VOID') and ft.get('bbox'): voids.append(tuple(ft['bbox']))
    for r in range(len(ys)-1):
        for c in range(len(xs)-1):
            a=(xs[c],ys[r],xs[c+1],ys[r+1]); cx=(a[0]+a[2])/2; cy=(a[1]+a[3])/2
            if not _pt_in_poly(cx,cy,poly): continue
            # Physical stone piece: the nominal cell shrunk by the real joint/trim allowance.
            # Zero/zero reproduces the pre-existing nominal cell exactly (see _panel_inset).
            stone=_panel_inset(a,x0,y0,x1,y1,kerf_mm,edge_trim_mm)
            sx0,sy0,sx1,sy1=stone
            if sx1<=sx0+1e-9 or sy1<=sy0+1e-9:
                raise ValueError('PANEL_TOO_SMALL_FOR_JOINT_ALLOWANCE')
            area=(sx1-sx0)*(sy1-sy0); cut=sum(_rect_overlap(stone,v) for v in voids)
            if cut>=area-1e-6: continue
            pid+=1; panels.append({'id':f"{f['id']}-P{pid:03d}",'bbox_mm':stone,'net_area_mm2':area-cut,'authority':'VERIFIED_PROJECT_GEOMETRY'})
    return {'x_datums_mm':xs,'y_datums_mm':ys,'panels':panels}

def build_architectural_release(project:Dict[str,Any],system='U_CHANNEL',require_abcd=True):
    pkg=build_visual_release(project,system); facades=_normalize_facades(project); blockers=list(pkg.get('blockers',[])); models=[]
    max_h=float(project.get('panel_max_height_mm',700)); max_w=float(project.get('available_slab_width_mm',1600))
    kerf_mm=float(project.get('kerf_mm',0.0)); edge_trim_mm=float(project.get('edge_trim_mm',0.0))
    if not all(math.isfinite(v) and v>0 for v in (max_w,max_h)):
        raise ValueError('INVALID_PANEL_LIMITS')
    if not (math.isfinite(kerf_mm) and kerf_mm>=0 and math.isfinite(edge_trim_mm) and edge_trim_mm>=0):
        raise ValueError('INVALID_JOINT_ALLOWANCE')
    for f in facades:
        blockers += _validate_facade(f); model=_panelize(f,max_w,max_h,kerf_mm,edge_trim_mm); models.append({'facade':f,'panelization':model})
    required={'A','B','C','D'}; ids={str(x['facade'].get('id')) for x in models}
    if require_abcd and ids!=required: blockers.append('FOUR_VERIFIED_FACADES_A_B_C_D_REQUIRED')
    pkg['schema']='GR-SHOPDRAWING/9.1'; pkg['engine']='2.91-GUARDED-MODELSPACE'; pkg['facade_models']=models; pkg['blockers']=sorted(set(blockers))
    pkg['joint_allowances']={'kerf_mm':kerf_mm,'edge_trim_mm':edge_trim_mm}
    pkg['architectural_qa']={'four_facades':ids==required or not require_abcd,'all_facades_verified':all(m['facade'].get('verified') for m in models),'architecture_edges_drive_panel_datums':True,'openings_drive_panel_datums':True,'massing_not_copied_from_l117':True,'no_pdf_scaling':True,'manufacturing_excluded':True,'exact_l117_redraw_claim':False}
    qa_ok=all(v for k,v in pkg['architectural_qa'].items() if k!='exact_l117_redraw_claim')
    pkg['status']='VISUAL_REVIEW_REQUIRED' if not pkg['blockers'] and qa_ok else 'RFI_REQUIRED'
    return pkg

def _fit_poly(poly,x,y,w,h):
    x0,y0,x1,y1=_poly_bbox(poly); W=x1-x0; H=y1-y0; sc=min(w/W,h/H); ox=x+(w-W*sc)/2-x0*sc; oy=y+(h-H*sc)/2-y0*sc; return sc,ox,oy

def _poly(sp,poly,sc,ox,oy,layer):
    return sp.add_lwpolyline([(ox+x*sc,oy+y*sc) for x,y in poly],close=True,dxfattribs={'layer':layer})

def _standard_fit(poly,x,y,w,h):
    """Largest standard scale (ISO 5455) at which the view fits its box, centred in the box."""
    from drafting_standards import choose_scale
    fit,_,_=_fit_poly(poly,x,y,w,h); n=choose_scale(fit); sc=1/n
    x0,y0,x1,y1=_poly_bbox(poly); return n,sc,x+(w-(x1-x0)*sc)/2-x0*sc,y+(h-(y1-y0)*sc)/2-y0*sc

def _datums(edges,lo,hi,tol=25.0):
    """Joint centre lines: panel edges closer than tol (a joint) merge into one datum; the
    facade edges are datums too. Model mm."""
    pts=sorted([lo,hi]+[e for e in edges if lo-1e-6<=e<=hi+1e-6]);groups=[[pts[0]]]
    for v in pts[1:]:
        if v-groups[-1][-1]<=tol:groups[-1].append(v)
        else:groups.append([v])
    out=[]
    for g in groups:
        out.append(lo if lo in g else hi if hi in g else sum(g)/len(g))
    return out


def _chain(sp,datums,sc,origin,fixed,off,vertical=False,h=1.8,texts=None):
    """Chain dimension through every datum (sheet mm). Values in the drawing unit (mm; DQ style: cm). A value
    that does not fit its segment goes up one text row, alternating, so values never collide."""
    from drafting_standards import fmt_length
    from ezdxf.enums import TextEntityAlignment
    P=lambda v:origin+v*sc;line=fixed+off;bump=0
    a,b=P(datums[0]),P(datums[-1])
    if vertical:_line(sp,(line,a),(line,b),'GR-DIMS')
    else:_line(sp,(a,line),(b,line),'GR-DIMS')
    for v in datums:
        q=P(v)
        if vertical:_line(sp,(fixed,q),(line,q),'GR-DIM-EXT');_line(sp,(line-1.2,q-1.2),(line+1.2,q+1.2),'GR-DIMS')
        else:_line(sp,(q,fixed),(q,line),'GR-DIM-EXT');_line(sp,(q-1.2,line-1.2),(q+1.2,line+1.2),'GR-DIMS')
    for u,v in zip(datums,datums[1:]):
        txt=texts[datums.index(u)] if texts else fmt_length(v-u);seg=(v-u)*sc;w=len(txt)*h*1.05
        bump=0 if w<=seg-1 else (1 if bump!=1 else 2)
        mid=P((u+v)/2);gap=.8+bump*(h+1)
        sign=-1 if (vertical and off<0) else 1
        t=sp.add_text(txt,height=h,dxfattribs={'layer':'GR-DIMS','rotation':90 if vertical else 0})
        if vertical:t.set_placement((line-gap if off<0 else line+gap+h,mid),align=TextEntityAlignment.BOTTOM_CENTER)
        else:t.set_placement((mid,line+gap if off>0 else line-gap-h),align=TextEntityAlignment.BOTTOM_CENTER)


def _legend(sp,pkg,x=28,top=576):
    """Material legend on the elevation sheets (code + description, per project)."""
    items=pkg.get('materials_legend') or []
    if not items:return
    rows=['LEGEND']+[f"{m.get('code','-')}  -  {m.get('description') or '-'}" for m in items[:4]]
    w=max(len(r) for r in rows)*2.5*1.05+6;hh=6
    _rect(sp,x,top-hh*len(rows),x+w,top,'GR-VIEW')
    for i,r in enumerate(rows):
        _txt(sp,r,(x+3,top-hh*(i+1)+1.8),2.5,'GR-TITLE' if i==0 else 'GR-TEXT')
        if i:_line(sp,(x,top-hh*i),(x+w,top-hh*i),'GR-VIEW')


def _elevation_arch(sp,pkg,model,box,title):
    from drafting_standards import scale_label, format_level
    f=model['facade']; pan=model['panelization']; poly=f['outline']; x,y,w,h=box; n,sc,ox,oy=_standard_fit(poly,x+28,y+18,w-42,h-42)
    face=sum((p['bbox_mm'][2]-p['bbox_mm'][0])*(p['bbox_mm'][3]-p['bbox_mm'][1]) for p in pan['panels'])/1e6
    code=pkg.get('material',{}).get('name') or '-'
    _rect(sp,x,y,x+w,y+h,'GR-VIEW'); _txt(sp,f'{title} - {scale_label(n)} - {code} - STONE FACE {face:.2f} SQM',(x+4,y+h-8),3.5,'GR-TITLE'); _poly(sp,poly,sc,ox,oy,'GR-STONE')
    # where this elevation sits on its sheet, so detail callouts can be placed on it later
    pkg.setdefault('view_transforms',{})[f['id']]=dict(sheet=sp.name,scale_n=n,sc=sc,ox=ox,oy=oy)
    # architectural features first
    for ft in f.get('features',[]):
        b=ft.get('bbox'); typ=ft.get('type','FEATURE')
        if b:
            lay='GR-ARCH' if typ not in ('MATERIAL_TRANSITION','STONE_BAND') else 'GR-MATERIAL'
            _rect(sp,ox+b[0]*sc,oy+b[1]*sc,ox+b[2]*sc,oy+b[3]*sc,lay)
            _callout(sp,(ox+b[2]*sc,oy+b[3]*sc),typ.replace('_',' '),12,8)
    for o in f.get('openings',[]):
        x1=ox+o['x']*sc; y1=oy+o['y']*sc; x2=ox+(o['x']+o['width'])*sc; y2=oy+(o['y']+o['height'])*sc
        _rect(sp,x1,y1,x2,y2,'GR-OPENING')
        # opening label inside the (empty) opening, so it never sits on panel IDs
        lbl=f"{o.get('id','OPENING')} / JAMB-HEAD-SILL"; tw=len(lbl)*1.8*1.05
        if tw<=(x2-x1)*.95: _txt(sp,lbl,((x1+x2)/2-tw/2,(y1+y2)/2),1.8,'GR-CALLOUT')
        else: _txt(sp,o.get('id','OPENING'),(x1+1,(y1+y2)/2),1.8,'GR-CALLOUT')
    # panel cells clipped by centroid-to-outline; datums align to architecture/openings
    visible=pan['panels']; step=max(1,math.ceil(len(visible)/52))
    for p in visible:
        a=p['bbox_mm']; _rect(sp,ox+a[0]*sc,oy+a[1]*sc,ox+a[2]*sc,oy+a[3]*sc,'GR-JOINT')
    # panel IDs at 1.8 mm only where they fit inside the panel on paper; else refer to the schedule
    fits=lambda a,t:len(t)*1.8*1.05<=(a[2]-a[0])*sc*.9 and 1.8*1.5<=(a[3]-a[1])*sc
    shown=[p for p in visible[::step] if fits(p['bbox_mm'],p['id'])]
    for p in shown:
        a=p['bbox_mm']; _txt(sp,p['id'],(ox+(a[0]+a[2])*.5*sc-len(p['id'])*1.8*1.05/2,oy+(a[1]+a[3])*.5*sc-.9),1.8,'GR-PANEL-ID')
    if len(shown)<len(visible[::step]):_txt(sp,'PANEL IDS: SEE MODEL SPACE AND STONE NUMBERING SHEETS (SN)',(x+4,y+6),1.8,'GR-NOTE')
    from drafting_standards import fmt_length
    x0,y0,x1,y1=_poly_bbox(poly); _dim_h(sp,ox+x0*sc,ox+x1*sc,oy+y0*sc,-12,fmt_length(x1-x0)); _dim_v(sp,ox+x0*sc,oy+y0*sc,oy+y1*sc,-14,fmt_length(y1-y0))
    # every panel joint dimensioned (in the drawing unit), as the fabrication / parts layout needs it
    pp=[p['bbox_mm'] for p in pan['panels']]
    _chain(sp,_datums([e for a in pp for e in (a[0],a[2])],x0,x1),sc,ox,oy+y1*sc,7)
    _chain(sp,_datums([e for a in pp for e in (a[1],a[3])],y0,y1),sc,oy,ox+x0*sc,-7,vertical=True)
    for lv in pkg['levels']:
        yy=lv.get('y_mm')
        if yy is not None and y0<=yy<=y1:
            # label left of the dimension column (chain values and the overall height end about 20 mm
            # left of the facade), so longer values (mm) never print on it
            lbl=f"{lv.get('name')} {format_level(lv.get('value_m'))}";lx=ox+x0*sc-22-len(lbl)*1.8*1.05
            py=oy+yy*sc; _line(sp,(lx,py),(ox+x1*sc,py),'GR-LEVEL'); _txt(sp,lbl,(lx,py+2),1.8,'GR-LEVEL')

def export_architectural_dxf(pkg,path):
    import ezdxf
    doc=ezdxf.new('R2018'); doc.units=4
    for name in ['GR-BORDER','GR-VIEW','GR-STONE','GR-JOINT','GR-OPENING','GR-FRAME','GR-DIMS','GR-DIM-EXT','GR-TEXT','GR-TITLE','GR-NOTE','GR-PANEL-ID','GR-DETAIL','GR-FIXING','GR-RFI','GR-LEVEL','GR-LEADER','GR-CALLOUT','GR-ARCH','GR-MATERIAL','GR-SUBSTRATE','GR-WATERPROOF','GR-INSULATION']:
        if name not in doc.layers: doc.layers.add(name)
    m=doc.modelspace(); cursor=0
    for fm in pkg['facade_models']:
        f=fm['facade']; poly=f['outline']; x0,y0,x1,y1=_poly_bbox(poly); shifted=[(x+cursor,y) for x,y in poly]; m.add_lwpolyline(shifted,close=True,dxfattribs={'layer':'GR-STONE'})
        for o in f.get('openings',[]): _rect(m,cursor+o['x'],o['y'],cursor+o['x']+o['width'],o['y']+o['height'],'GR-OPENING')
        for ft in f.get('features',[]):
            if ft.get('bbox'):
                b=ft['bbox']; _rect(m,cursor+b[0],b[1],cursor+b[2],b[3],'GR-ARCH')
        # Full-size model-space geometry; paper-space remains a draft presentation.
        for panel in fm['panelization']['panels']:
            a=panel['bbox_mm']
            _rect(m,cursor+a[0],a[1],cursor+a[2],a[3],'GR-JOINT')
            _txt(m,panel['id'],(cursor+(a[0]+a[2])/2,(a[1]+a[3])/2),
                 max(.01,min(25,(a[2]-a[0])/12,(a[3]-a[1])/4)),'GR-PANEL-ID')
        cursor += (x1-x0)+2000
    models={x['facade']['id']:x for x in pkg['facade_models']}
    for s in pkg['sheet_contract']:
        lay=doc.layouts.new(s['sheet_no']); lay.page_setup(size=A1,margins=(0,0,0,0)); _base(lay,pkg,s)
        if s['sheet_no']=='SD-01': _setting_plan(lay,pkg)
        elif s['sheet_no']=='SD-02': _legend(lay,pkg); [_elevation_arch(lay,pkg,models[k],b,t) for k,b,t in (('A',(28,310,630,235),'FRONT ELEVATION - A'),('B',(28,42,630,235),'REAR ELEVATION - B')) if k in models]
        elif s['sheet_no']=='SD-03': _legend(lay,pkg); [_elevation_arch(lay,pkg,models[k],b,t) for k,b,t in (('C',(28,310,630,235),'LEFT ELEVATION - C'),('D',(28,42,630,235),'RIGHT ELEVATION - D')) if k in models]
        elif s['sheet_no']=='SD-04': _details(lay,pkg)
        elif s['sheet_no']=='SD-05': _notes(lay,pkg)
    doc.saveas(path); return path
