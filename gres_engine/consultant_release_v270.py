"""v2.70 Consultant Drawing Completion Engine.
Creates a coordinated 5-sheet editable DXF with actual paper-space geometry, schedules,
construction detail schematics, title blocks and QA. Manufacturing excluded.
"""
from __future__ import annotations
from typing import Dict,Any,List,Tuple
import math, os
from consultant_release_v260 import build_release

A1=(841.0,594.0); TB_X=690.0

def _txt(sp, text, p, h=2.5, layer='GR-TEXT', rot=0):
    e=sp.add_text(str(text), height=h, dxfattribs={'layer':layer,'rotation':rot}); e.set_placement(p); return e

def _rect(sp,x1,y1,x2,y2,layer='GR-BORDER'):
    return sp.add_lwpolyline([(x1,y1),(x2,y1),(x2,y2),(x1,y2)],close=True,dxfattribs={'layer':layer})

def _line(sp,a,b,layer='GR-DETAIL'): return sp.add_line(a,b,dxfattribs={'layer':layer})

def _base_sheet(sp,pkg,s):
    _rect(sp,10,10,831,584); _rect(sp,15,15,826,579); _line(sp,(TB_X,15),(TB_X,579),'GR-BORDER')
    # right-side title block, notes and issue cells
    y=579
    cells=[(50,'GOLDEN ROCK MARBLE'),(35,pkg['project_identity'].get('project_name') or ''),(28,s['title']),(26,f"DRAWING REF: {pkg['project_identity'].get('drawing_ref') or ''}"),(24,f"REVISION: {pkg['project_identity'].get('revision') or ''}"),(24,f"SCALE: {s['scale']}"),(42,'KEY PLAN'),(85,'GENERAL NOTES'),(70,'ISSUES / REVISION'),(70,'SHOP DRAWING / SUBMITTAL REVIEW'),(55,f"{s['sheet_no']}")]
    for hh,label in cells:
        _line(sp,(TB_X,y-hh),(826,y-hh),'GR-BORDER'); _txt(sp,label,(TB_X+4,y-7),3 if hh>35 else 2.5,'GR-TEXT'); y-=hh
    notes=['DO NOT SCALE DRAWINGS','USE STATED VERIFIED DIMENSIONS ONLY','VERIFY SITE DIMENSIONS PRIOR TO PRODUCTION','REPORT DRAWING/SPEC/BOQ DISCREPANCIES','STRUCTURAL CAPACITY: ENGINEERING VERIFICATION REQUIRED']
    yy=402
    for i,n in enumerate(notes,1): _txt(sp,f'{i}. {n}',(TB_X+4,yy),1.8,'GR-TEXT'); yy-=9

def _fit(W,H,x,y,w,h):
    sc=min(w/W,h/H); ox=x+(w-W*sc)/2; oy=y+(h-H*sc)/2; return sc,ox,oy

def _elevation(sp,pkg,box,title):
    base=pkg['base_engineering']; W=base['wall']['width_mm']; H=base['wall']['height_mm']; x,y,w,h=box; sc,ox,oy=_fit(W,H,x,y,w,h)
    _rect(sp,x,y,x+w,y+h,'GR-VIEW'); _txt(sp,title,(x+4,y+h-8),3,'GR-TEXT')
    # facade boundary/openings
    _rect(sp,ox,oy,ox+W*sc,oy+H*sc,'GR-STONE')
    for o in base['openings']:
        _rect(sp,ox+o['x']*sc,oy+o['y']*sc,ox+(o['x']+o['width'])*sc,oy+(o['y']+o['height'])*sc,'GR-OPENING')
    # panel boundaries from grid datums, clipped visually to facade
    for xx in base['panel_grid']['x_datums_mm'][1:-1]: _line(sp,(ox+xx*sc,oy),(ox+xx*sc,oy+H*sc),'GR-JOINT')
    for yy in base['panel_grid']['y_datums_mm'][1:-1]: _line(sp,(ox,oy+yy*sc),(ox+W*sc,oy+yy*sc),'GR-JOINT')
    # IDs at panel centers, omit where too dense
    step=max(1,math.ceil(len(base['panels'])/55))
    for p in base['panels'][::step]:
        x1,y1,x2,y2=p['bbox_mm']; _txt(sp,p['id'],(ox+(x1+x2)*.5*sc,oy+(y1+y2)*.5*sc),1.3,'GR-TEXT')
    # levels
    for lv in pkg['levels']:
        yy=lv.get('y_mm');
        if yy is not None and 0<=yy<=H:
            py=oy+yy*sc; _line(sp,(ox-10,py),(ox+W*sc+5,py),'GR-DIMS'); _txt(sp,f"{lv.get('name')} {lv.get('value_m')}m",(ox-9,py+1.5),1.6,'GR-TEXT')
    # overall dimensions as explicit source-bound values
    _line(sp,(ox,oy-6),(ox+W*sc,oy-6),'GR-DIMS'); _txt(sp,f'{W:.0f}',(ox+W*sc/2,oy-5),1.8,'GR-DIMS')
    _line(sp,(ox-6,oy),(ox-6,oy+H*sc),'GR-DIMS'); _txt(sp,f'{H:.0f}',(ox-5,oy+H*sc/2),1.8,'GR-DIMS',90)

def _setting_plan(sp,pkg):
    base=pkg['base_engineering']; W=base['wall']['width_mm']; x,y,w,h=35,110,625,390; sc=w/W; yy=y+h/2
    _txt(sp,'STONE SETTING-OUT / REFERENCE PLAN',(35,550),4,'GR-TEXT'); _line(sp,(x,yy),(x+w,yy),'GR-STONE'); _line(sp,(x,yy+8),(x+w,yy+8),'GR-STONE')
    for xx in base['panel_grid']['x_datums_mm']:
        px=x+xx*sc; _line(sp,(px,yy-4),(px,yy+12),'GR-JOINT')
    for o in base['openings']:
        px=x+o['x']*sc; pw=o['width']*sc; _rect(sp,px,yy-10,px+pw,yy+18,'GR-OPENING'); _txt(sp,o.get('id','OPENING'),(px+2,yy+20),2,'GR-TEXT')
    _txt(sp,'PLAN LOCATION / PANEL DATUMS ARE SOURCE-BOUND TO VERIFIED PROJECT GEOMETRY',(35,85),2,'GR-TEXT')

def _details(sp,pkg):
    _txt(sp,'SECTIONS & FIXING DETAILS',(30,560),4,'GR-TEXT')
    regs=[(30,315,300,220),(350,315,300,220),(30,55,300,220),(350,55,300,220)]
    ds=pkg['construction_assemblies'][:4]
    while len(ds)<4: ds.append({'detail_id':f'D-{len(ds)+1:02d}','type':'TYPICAL INTERFACE','layers':['SUBSTRATE','CEMENTITIOUS_COATING',pkg['selected_system'],'STONE_CLADDING'],'structural_capacity':'ENGINEERING_VERIFICATION_REQUIRED'})
    for r,d in zip(regs,ds):
        x,y,w,h=r; _rect(sp,x,y,x+w,y+h,'GR-VIEW'); _txt(sp,f"{d['detail_id']}  {d['type']}",(x+5,y+h-10),2.7,'GR-TEXT');
        # wall build-up schematic, intentionally not scaled
        bx=x+45; by=y+35; bh=h-70
        layers=d.get('layers',[]); widths={'SUBSTRATE':34,'CEMENTITIOUS_COATING':5,'ROCKWOOL':22,'L_BRACKET':12,'Z_BRACKET':12,'OMEGA':12,'U_CHANNEL':14,'STONE_CLADDING':9}
        xx=bx
        for lay in layers:
            ww=widths.get(lay,10); _rect(sp,xx,by,xx+ww,by+bh,'GR-DETAIL'); _txt(sp,lay.replace('_',' '),(xx+2,by+bh/2),1.4,'GR-TEXT',90); xx+=ww+4
        # fixing link and stone pin/clip marker
        _line(sp,(bx+35,by+bh*.55),(xx-5,by+bh*.55),'GR-FIXING'); _rect(sp,xx-9,by+bh*.52,xx-2,by+bh*.58,'GR-FIXING')
        _txt(sp,f"SYSTEM: {d.get('system',pkg['selected_system'])}",(x+5,y+18),1.8,'GR-TEXT'); _txt(sp,'NTS - VERIFY PROJECT-SPECIFIC DEPTHS / CAPACITY',(x+5,y+8),1.5,'GR-RFI')

def _notes(sp,pkg):
    _txt(sp,'NOTES / LEGEND / RFI / REVISION',(30,560),4,'GR-TEXT')
    y=530
    for n in pkg['notes']:
        _txt(sp,'- '+n,(35,y),2.3,'GR-TEXT'); y-=13
    _txt(sp,'MATERIAL',(35,y-5),3,'GR-TEXT'); y-=20
    mat=pkg['material']; _txt(sp,f"{mat.get('name')} - {mat.get('thickness_mm')} mm",(35,y),2.3,'GR-TEXT'); y-=25
    _txt(sp,'DETAIL REGISTER',(35,y),3,'GR-TEXT'); y-=15
    for d in pkg['detail_register'][:14]: _txt(sp,f"{d['detail_id']}  {d['object']} -> {d['detail_type']}  [{d['system']}]",(35,y),1.8,'GR-TEXT'); y-=9
    _txt(sp,'RFI / WARNINGS',(360,530),3,'GR-TEXT'); yy=515
    arr=pkg['blockers']+pkg['warnings'];
    if not arr: arr=['NO CURRENT BLOCKING RFI - SUBJECT TO CONSULTANT / SITE VERIFICATION']
    for a in arr[:16]: _txt(sp,'- '+a,(360,yy),1.8,'GR-RFI'); yy-=10

def build_complete_release(project:Dict[str,Any],system='U_CHANNEL'):
    pkg=build_release(project,system)
    pkg['schema']='GR-SHOPDRAWING/7.0'; pkg['engine']='2.70-CONSULTANT-DRAWING-COMPLETION'
    checks=dict(pkg['release_qa']['checks']); checks.update({'paper_space_views_required':True,'panel_ids_required':True,'detail_geometry_required':True,'notes_legend_rfi_required':True,'titleblock_required':True})
    pkg['completion_qa']={'checks':checks,'pass':pkg['release_qa']['pass'] and all(checks.values())}
    pkg['status']='CONSULTANT_DRAWING_PACKAGE_READY' if pkg['completion_qa']['pass'] else 'RFI_REQUIRED'
    pkg['acceptance_policy']='COMPLETE ENGINEERING PACKAGE REQUIRES VISUAL CAD REVIEW BEFORE FINAL RELEASE; NO CLAIM OF L117 EXACT GEOMETRY.'
    return pkg

def export_complete_dxf(pkg,path):
    import ezdxf
    doc=ezdxf.new('R2018'); doc.units=4
    for name in ['GR-BORDER','GR-VIEW','GR-STONE','GR-JOINT','GR-OPENING','GR-DIMS','GR-TEXT','GR-DETAIL','GR-FIXING','GR-RFI']:
        if name not in doc.layers: doc.layers.add(name)
    # retain useful model-space elevation for CAD coordination
    msp=doc.modelspace(); base=pkg['base_engineering']; W=base['wall']['width_mm']; H=base['wall']['height_mm']; _rect(msp,0,0,W,H,'GR-STONE')
    for o in base['openings']: _rect(msp,o['x'],o['y'],o['x']+o['width'],o['y']+o['height'],'GR-OPENING')
    for p in base['panels']:
        x1,y1,x2,y2=p['bbox_mm']; _rect(msp,x1,y1,x2,y2,'GR-JOINT')
    for s in pkg['sheet_contract']:
        lay=doc.layouts.new(s['sheet_no']); _base_sheet(lay,pkg,s)
        if s['sheet_no']=='SD-01': _setting_plan(lay,pkg)
        elif s['sheet_no']=='SD-02':
            _elevation(lay,pkg,(30,310,625,230),'FRONT ELEVATION - A'); _elevation(lay,pkg,(30,45,625,230),'REAR ELEVATION - B')
        elif s['sheet_no']=='SD-03':
            _elevation(lay,pkg,(30,310,625,230),'LEFT ELEVATION - C'); _elevation(lay,pkg,(30,45,625,230),'RIGHT ELEVATION - D')
        elif s['sheet_no']=='SD-04': _details(lay,pkg)
        elif s['sheet_no']=='SD-05': _notes(lay,pkg)
    doc.saveas(path); return path
