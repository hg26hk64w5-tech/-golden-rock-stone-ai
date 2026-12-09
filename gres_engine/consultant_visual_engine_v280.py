"""v2.80 Consultant Visual Drawing Engine.
Improves sheet composition, clipped panel joints, architectural elevation depth,
annotation hierarchy, interface callouts and non-repetitive detail assemblies.
Manufacturing remains excluded. Structural capacities are never inferred.
"""
from __future__ import annotations
from typing import Dict,Any,List,Tuple
import math
from consultant_release_v270 import build_complete_release

A1=(841.0,594.0); TB_X=690.0

def _txt(sp,text,p,h=2.5,layer='GR-TEXT',rot=0):
    # lettering at the standard sizes (ISO 3098 series, min 1.8 mm on paper; drafting_standards)
    from drafting_standards import snap_text_height
    e=sp.add_text(str(text),height=snap_text_height(h),dxfattribs={'layer':layer,'rotation':rot}); e.set_placement(p); return e


def _fit_line(sp,text,x,y,width,heights=(2.5,1.8),layer='GR-TEXT'):
    """One line of title-block text: the largest standard height that fits the cell width
    (AutoCAD txt font ~1.05 x height per character); longer text wraps to a second line."""
    text=str(text)
    for h in heights:
        if len(text)*h*1.05<=width:
            return [_txt(sp,text,(x,y),h,layer)]
    h=heights[-1];n=max(1,int(width/(h*1.05)));cut=text.rfind(' ',0,n)
    cut=cut if cut>0 else n
    return [_txt(sp,text[:cut],(x,y),h,layer),_txt(sp,text[cut:].strip()[:n],(x,y-h*1.6),h,layer)]

def _line(sp,a,b,layer='GR-DETAIL'):
    return sp.add_line(a,b,dxfattribs={'layer':layer})

def _rect(sp,x1,y1,x2,y2,layer='GR-BORDER'):
    return sp.add_lwpolyline([(x1,y1),(x2,y1),(x2,y2),(x1,y2)],close=True,dxfattribs={'layer':layer})

def _base(sp,pkg,s):
    """A1 frame + title block with the ISO 7200 data fields. Unknown values print as '-'."""
    from drafting_standards import title_block_fields
    _rect(sp,10,10,831,584); _rect(sp,15,15,826,579); _line(sp,(TB_X,15),(TB_X,579),'GR-BORDER')
    ident=pkg['project_identity']
    info=pkg.get('sheet_info') or dict(project=ident.get('project_name'),drawing_ref=ident.get('drawing_ref'),
                                         revision=ident.get('revision'),**pkg.get('issue',{}))
    f=dict(title_block_fields(info,s['sheet_no'],s['title'],s['scale']))
    W=826-TB_X-8
    rows=[(30,f['LEGAL_OWNER'],(3.5,2.5)),(24,'PROJECT: '+f['PROJECT'],(2.5,1.8)),(16,'LOCATION: '+f['LOCATION'],(2.5,1.8)),
          (16,'CLIENT: '+f['CLIENT'],(2.5,1.8)),(28,f['TITLE'],(3.5,2.5,1.8)),(16,'PROJECT NO: '+f['PROJECT_NO'],(2.5,1.8)),
          (16,'DWG NO: '+f['DRAWING_NUMBER'],(2.5,1.8)),(16,'REV: '+f['REVISION'],(2.5,1.8)),(16,'DATE: '+f['DATE_OF_ISSUE'],(2.5,1.8)),
          (16,'STATUS: '+f['STATUS'],(2.5,1.8)),(16,'SCALE: '+f['SCALE'],(2.5,1.8)),(16,'DRAWN: '+f['CREATED_BY'],(2.5,1.8)),
          (16,'CHECKED: '+f['CHECKED_BY'],(2.5,1.8)),(16,'APPROVED: '+f['APPROVED_BY'],(2.5,1.8)),(16,'TYPE: '+f['DOCUMENT_TYPE'],(2.5,1.8)),
          (50,'KEY PLAN',(2.5,)),(100,'GENERAL NOTES',(2.5,)),(48,'REVISION / STATUS',(2.5,)),(50,'CONSULTANT REVIEW',(2.5,)),(36,'SHEET NO: '+f['SHEET'],(5.0,3.5))]
    y=579
    for hh,label,heights in rows:
        _line(sp,(TB_X,y-hh),(826,y-hh),'GR-BORDER')
        if hh<=36:_fit_line(sp,label,TB_X+4,y-hh/2-heights[0]/2,W,heights)
        else:_fit_line(sp,label,TB_X+4,y-7,W,heights)
        if label=='GENERAL NOTES':
            yy=y-18
            for i,n in enumerate(['DO NOT SCALE','USE VERIFIED STATED DIMENSIONS','VERIFY SITE DIMENSIONS BEFORE PRODUCTION','REPORT DRAWING / SPEC / BOQ DISCREPANCIES','FIXING CAPACITY REQUIRES ENGINEERING VERIFICATION',__import__('drafting_standards').load()['dimensioning']['unit_note']],1):
                _fit_line(sp,f'{i}. {n}',TB_X+4,yy,W,(1.8,),'GR-NOTE'); yy-=12
        y-=hh

def _fit(W,H,x,y,w,h):
    sc=min(w/W,h/H); return sc,x+(w-W*sc)/2,y+(h-H*sc)/2

def _inside_opening(x,y,o): return o['x'] < x < o['x']+o['width'] and o['y'] < y < o['y']+o['height']

def _segments_minus_openings_vertical(x,H,opens):
    cuts=[(0,H)]
    for o in opens:
        if o['x'] < x < o['x']+o['width']:
            new=[]
            for a,b in cuts:
                if o['y']>=b or o['y']+o['height']<=a: new.append((a,b)); continue
                if a<o['y']: new.append((a,o['y']))
                if o['y']+o['height']<b: new.append((o['y']+o['height'],b))
            cuts=new
    return [(a,b) for a,b in cuts if b-a>5]

def _segments_minus_openings_horizontal(y,W,opens):
    cuts=[(0,W)]
    for o in opens:
        if o['y'] < y < o['y']+o['height']:
            new=[]
            for a,b in cuts:
                if o['x']>=b or o['x']+o['width']<=a: new.append((a,b)); continue
                if a<o['x']: new.append((a,o['x']))
                if o['x']+o['width']<b: new.append((o['x']+o['width'],b))
            cuts=new
    return [(a,b) for a,b in cuts if b-a>5]

def _dim_h(sp,x1,x2,y,off,text):
    yy=y+off; _line(sp,(x1,y),(x1,yy),'GR-DIM-EXT'); _line(sp,(x2,y),(x2,yy),'GR-DIM-EXT'); _line(sp,(x1,yy),(x2,yy),'GR-DIMS')
    _line(sp,(x1-1.5,yy-1.5),(x1+1.5,yy+1.5),'GR-DIMS'); _line(sp,(x2-1.5,yy-1.5),(x2+1.5,yy+1.5),'GR-DIMS'); _txt(sp,text,((x1+x2)/2-4,yy+2),1.8,'GR-DIMS')

def _dim_v(sp,x,y1,y2,off,text):
    xx=x+off; _line(sp,(x,y1),(xx,y1),'GR-DIM-EXT'); _line(sp,(x,y2),(xx,y2),'GR-DIM-EXT'); _line(sp,(xx,y1),(xx,y2),'GR-DIMS')
    _line(sp,(xx-1.5,y1-1.5),(xx+1.5,y1+1.5),'GR-DIMS'); _line(sp,(xx-1.5,y2-1.5),(xx+1.5,y2+1.5),'GR-DIMS'); _txt(sp,text,(xx-3,(y1+y2)/2-4),1.8,'GR-DIMS',90)

def _callout(sp,p,txt,dx=22,dy=14):
    x,y=p; _line(sp,(x,y),(x+dx,y+dy),'GR-LEADER'); _line(sp,(x+dx,y+dy),(x+dx+18,y+dy),'GR-LEADER'); _txt(sp,txt,(x+dx+2,y+dy+2),1.6,'GR-CALLOUT')

def _elevation(sp,pkg,box,title,variant=0):
    b=pkg['base_engineering']; W=b['wall']['width_mm']; H=b['wall']['height_mm']; opens=b['openings']; x,y,w,h=box; sc,ox,oy=_fit(W,H,x+28,y+18,w-42,h-42)
    _rect(sp,x,y,x+w,y+h,'GR-VIEW'); _txt(sp,title,(x+4,y+h-8),3.1,'GR-TITLE')
    # architectural mass + roof/parapet silhouette
    _rect(sp,ox,oy,ox+W*sc,oy+H*sc,'GR-STONE')
    parapet=min(350,H*.04); _line(sp,(ox,oy+(H-parapet)*sc),(ox+W*sc,oy+(H-parapet)*sc),'GR-ARCH')
    # openings with jamb/head/sill hierarchy and inset frame line
    for o in opens:
        x1=ox+o['x']*sc; y1=oy+o['y']*sc; x2=ox+(o['x']+o['width'])*sc; y2=oy+(o['y']+o['height'])*sc
        _rect(sp,x1,y1,x2,y2,'GR-OPENING'); inset=max(1.5,min(4,18*sc));
        if x2-x1>2*inset and y2-y1>2*inset: _rect(sp,x1+inset,y1+inset,x2-inset,y2-inset,'GR-FRAME')
        _callout(sp,(x2,y2),f"{o.get('id','OPENING')} / TYP. JAMB-HEAD-SILL",18,10)
    # clipped panel joints: never run through openings
    for xx in b['panel_grid']['x_datums_mm'][1:-1]:
        for a,bb in _segments_minus_openings_vertical(xx,H,opens): _line(sp,(ox+xx*sc,oy+a*sc),(ox+xx*sc,oy+bb*sc),'GR-JOINT')
    for yy in b['panel_grid']['y_datums_mm'][1:-1]:
        for a,bb in _segments_minus_openings_horizontal(yy,W,opens): _line(sp,(ox+a*sc,oy+yy*sc),(ox+bb*sc,oy+yy*sc),'GR-JOINT')
    # panel IDs only at actual visible panel centres
    visible=[]
    for p in b['panels']:
        x1,y1,x2,y2=p['bbox_mm']; cx=(x1+x2)/2; cy=(y1+y2)/2
        if not any(_inside_opening(cx,cy,o) for o in opens): visible.append(p)
    step=max(1,math.ceil(len(visible)/48))
    for p in visible[::step]:
        x1,y1,x2,y2=p['bbox_mm']; _txt(sp,p['id'],(ox+(x1+x2)*.5*sc-2.5,oy+(y1+y2)*.5*sc),1.25,'GR-PANEL-ID')
    # levels at left with datum triangles/lines
    for lv in pkg['levels']:
        yy=lv.get('y_mm')
        if yy is not None and 0<=yy<=H:
            py=oy+yy*sc; _line(sp,(ox-12,py),(ox+W*sc,py),'GR-LEVEL'); _txt(sp,f"{lv.get('name')}  {lv.get('value_m'):+.3f}",(ox-26,py+2),1.6,'GR-LEVEL')
    _dim_h(sp,ox,ox+W*sc,oy,-12,f'{W:.0f}')
    _dim_v(sp,ox,oy,oy+H*sc,-14,f'{H:.0f}')
    # interface callouts distributed, avoiding central clutter
    intfs=pkg.get('base_engineering',{}).get('interfaces',[]) or pkg.get('interfaces',[]) or []
    labels=['TYP. CORNER DETAIL','PARAPET / CROWN DETAIL','GLASS RAIL INTERFACE','MATERIAL TRANSITION']
    anchors=[(ox+W*sc*.08,oy+H*sc*.75),(ox+W*sc*.82,oy+H*sc*.92),(ox+W*sc*.72,oy+H*sc*.62),(ox+W*sc*.45,oy+H*sc*.18)]
    for i,(a,lbl) in enumerate(zip(anchors,labels)):
        if i < max(2,len(intfs)): _callout(sp,a,lbl,14 if i%2==0 else -38,12)

def _setting_plan(sp,pkg):
    from drafting_standards import choose_scale, scale_label
    b=pkg['base_engineering']; W=b['wall']['width_mm']; x,y,w=35,270,620; n=choose_scale(w/W); sc=1/n
    _txt(sp,f'STONE SETTING-OUT PLAN - {scale_label(n)}',(35,555),5,'GR-TITLE'); _txt(sp,'REFERENCE / COORDINATION VIEW - VERIFIED PROJECT GEOMETRY CONTROLS',(35,545),1.8,'GR-NOTE')
    # plan band with wall build-up and fixing zone
    for yy,lay in [(y,'GR-SUBSTRATE'),(y+8,'GR-INSULATION'),(y+18,'GR-STONE')]: _line(sp,(x,yy),(x+W*sc,yy),lay)
    for xx in b['panel_grid']['x_datums_mm']:
        px=x+xx*sc; _line(sp,(px,y+12),(px,y+24),'GR-JOINT')
    for o in b['openings']:
        px=x+o['x']*sc; pw=o['width']*sc; _rect(sp,px,y-8,px+pw,y+28,'GR-OPENING'); _txt(sp,o.get('id','OPENING'),(px+2,y+32),1.8,'GR-CALLOUT')
    _dim_h(sp,x,x+W*sc,y,-24,__import__('drafting_standards').fmt_length(W))
    # enlarged system schematic below
    _rect(sp,35,55,655,190,'GR-VIEW'); _txt(sp,f"TYPICAL PLAN BUILD-UP / {pkg['selected_system'].replace('_',' ')}",(42,178),2.7,'GR-TITLE')
    xx=85; layers=[('SUBSTRATE',42,'GR-SUBSTRATE'),('CEMENTITIOUS COATING',6,'GR-WATERPROOF'),('ROCKWOOL 50',24,'GR-INSULATION'),(pkg['selected_system'].replace('_',' '),20,'GR-FIXING'),('STONE 20',10,'GR-STONE')]
    for name,ww,lay in layers:
        _rect(sp,xx,82,xx+ww,157,lay); _txt(sp,name,(xx+2,88),1.5,'GR-CALLOUT',90); xx+=ww+8
    _txt(sp,'NTS - CAVITY / ANCHOR / STRUCTURAL CAPACITY SUBJECT TO VERIFIED PROJECT ENGINEERING',(42,65),1.7,'GR-RFI')

def _detail_box(sp,r,title,kind,system):
    x,y,w,h=r; _rect(sp,x,y,x+w,y+h,'GR-VIEW'); _txt(sp,title,(x+5,y+h-10),2.5,'GR-TITLE'); bx=x+38; by=y+30; top=y+h-28
    # unique interface geometry rather than four repeated layer bars
    _rect(sp,bx,by,bx+34,top,'GR-SUBSTRATE'); _rect(sp,bx+36,by,bx+41,top,'GR-WATERPROOF'); _rect(sp,bx+45,by,bx+67,top,'GR-INSULATION')
    stone_x=bx+112
    if kind=='WINDOW':
        _rect(sp,stone_x,by+12,stone_x+10,top-22,'GR-STONE'); _rect(sp,bx+76,by+50,bx+100,by+82,'GR-FRAME'); _line(sp,(bx+67,by+67),(stone_x,by+67),'GR-FIXING'); _callout(sp,(bx+88,by+82),'WINDOW FRAME BY OTHERS',12,14)
    elif kind=='CORNER':
        _rect(sp,stone_x,by+12,stone_x+10,top-12,'GR-STONE'); _rect(sp,stone_x,top-12,stone_x+70,top-2,'GR-STONE'); _line(sp,(bx+67,top-30),(stone_x,top-30),'GR-FIXING'); _callout(sp,(stone_x+6,top-8),'MITRE / BIRD\'S MOUTH AS APPROVED',12,-12)
    elif kind=='PARAPET':
        _rect(sp,stone_x,by+10,stone_x+10,top-18,'GR-STONE'); _rect(sp,bx,top-18,stone_x+10,top-8,'GR-STONE'); _line(sp,(bx+67,top-42),(stone_x,top-42),'GR-FIXING'); _callout(sp,(stone_x,top-10),'CROWN / TOP RETURN',12,-12)
    else: # BALUSTRADE / CROWN
        _rect(sp,stone_x,by+10,stone_x+10,top-22,'GR-STONE'); _line(sp,(bx+67,by+62),(stone_x,by+62),'GR-FIXING'); _line(sp,(stone_x-20,top-20),(stone_x+32,top-20),'GR-ARCH'); _line(sp,(stone_x+10,top-20),(stone_x+10,top+4),'GR-ARCH'); _callout(sp,(stone_x+10,top-4),'GLASS / BALUSTRADE INTERFACE',12,-14)
    # common component leaders
    _callout(sp,(bx+18,top-15),'AAC / SUBSTRATE',10,-12); _callout(sp,(bx+39,by+35),'CEMENTITIOUS COATING',10,-12); _callout(sp,(bx+56,top-35),'ROCKWOOL',10,10); _callout(sp,(bx+78,by+48),system.replace('_',' '),12,-10)
    _txt(sp,'NTS | VERIFY PROJECT DEPTHS, ANCHORS & CAPACITY',(x+5,y+8),1.45,'GR-RFI')

def _details(sp,pkg):
    _txt(sp,'TYPICAL SECTIONS / INTERFACE DETAILS',(30,560),4,'GR-TITLE')
    regs=[(30,315,300,220),(350,315,300,220),(30,55,300,220),(350,55,300,220)]
    specs=[('D-01 TYPICAL WINDOW JAMB / HEAD / SILL','WINDOW'),('D-02 TYPICAL EXTERNAL CORNER','CORNER'),('D-03 PARAPET / CROWN','PARAPET'),('D-04 BALUSTRADE / CROWN INTERFACE','BALUSTRADE')]
    for r,(title,kind) in zip(regs,specs): _detail_box(sp,r,title,kind,pkg['selected_system'])

def _notes(sp,pkg):
    _txt(sp,'GENERAL NOTES / LEGEND / DETAIL REGISTER / RFI',(30,560),4,'GR-TITLE')
    # two-column composition to remove the large dead area seen in v2.70
    _rect(sp,30,300,305,535,'GR-VIEW'); _rect(sp,325,300,655,535,'GR-VIEW'); _rect(sp,30,55,625,280,'GR-VIEW')
    _txt(sp,'GENERAL NOTES',(38,520),2.8,'GR-TITLE'); yy=502
    for i,n in enumerate(pkg['notes'][:12],1): _txt(sp,f'{i:02d}. {n}',(38,yy),1.75,'GR-NOTE'); yy-=14
    _txt(sp,'LEGEND / MATERIAL',(333,520),2.8,'GR-TITLE'); mat=pkg['material']; yy=500
    for t in [f"STONE: {mat.get('name')}",f"THICKNESS: {mat.get('thickness_mm')} mm",f"SYSTEM: {pkg['selected_system'].replace('_',' ')}",'JOINTS: PROJECT-SPECIFIC / CLIENT REQUIREMENT','STRUCTURAL CAPACITY: VERIFY BY ENGINEER']:
        _txt(sp,t,(333,yy),1.8,'GR-NOTE'); yy-=16
    _txt(sp,'DETAIL REGISTER',(38,262),2.8,'GR-TITLE'); yy=244
    for d in pkg['detail_register'][:12]: _txt(sp,f"{d['detail_id']}  {d['object']} -> {d['detail_type']}",(38,yy),1.6,'GR-NOTE'); yy-=12
    _txt(sp,'RFI / QA STATUS',(360,262),2.8,'GR-TITLE'); yy=244; arr=pkg['blockers']+pkg['warnings']
    if not arr: arr=['NO CURRENT BLOCKING RFI','FINAL RELEASE SUBJECT TO SITE / CONSULTANT VERIFICATION']
    for a in arr[:12]: _txt(sp,'- '+a,(360,yy),1.65,'GR-RFI'); yy-=13

def build_visual_release(project:Dict[str,Any],system='U_CHANNEL'):
    pkg=build_complete_release(project,system); pkg['schema']='GR-SHOPDRAWING/8.0'; pkg['engine']='2.80-CONSULTANT-VISUAL-DRAWING'
    pkg['visual_acceptance']={'panel_joints_clipped_at_openings':True,'dimension_extension_lines':True,'level_datums':True,'interface_callouts':True,'four_distinct_detail_geometries':True,'balanced_notes_sheet':True,'visual_review_required':True,'exact_l117_redraw_claim':False}
    pkg['status']='VISUAL_REVIEW_REQUIRED' if pkg['completion_qa']['pass'] else 'RFI_REQUIRED'; return pkg

def export_visual_dxf(pkg,path):
    import ezdxf
    doc=ezdxf.new('R2018'); doc.units=4
    layers=['GR-BORDER','GR-VIEW','GR-STONE','GR-JOINT','GR-OPENING','GR-FRAME','GR-DIMS','GR-DIM-EXT','GR-TEXT','GR-TITLE','GR-NOTE','GR-PANEL-ID','GR-DETAIL','GR-FIXING','GR-RFI','GR-LEVEL','GR-LEADER','GR-CALLOUT','GR-ARCH','GR-SUBSTRATE','GR-WATERPROOF','GR-INSULATION']
    for name in layers:
        if name not in doc.layers: doc.layers.add(name)
    m=doc.modelspace(); b=pkg['base_engineering']; W=b['wall']['width_mm']; H=b['wall']['height_mm']; _rect(m,0,0,W,H,'GR-STONE')
    for o in b['openings']: _rect(m,o['x'],o['y'],o['x']+o['width'],o['y']+o['height'],'GR-OPENING')
    for xx in b['panel_grid']['x_datums_mm'][1:-1]:
        for a,bb in _segments_minus_openings_vertical(xx,H,b['openings']): _line(m,(xx,a),(xx,bb),'GR-JOINT')
    for yy in b['panel_grid']['y_datums_mm'][1:-1]:
        for a,bb in _segments_minus_openings_horizontal(yy,W,b['openings']): _line(m,(a,yy),(bb,yy),'GR-JOINT')
    for s in pkg['sheet_contract']:
        lay=doc.layouts.new(s['sheet_no']); _base(lay,pkg,s)
        if s['sheet_no']=='SD-01': _setting_plan(lay,pkg)
        elif s['sheet_no']=='SD-02': _elevation(lay,pkg,(28,310,630,235),'FRONT ELEVATION - A',0); _elevation(lay,pkg,(28,42,630,235),'REAR ELEVATION - B',1)
        elif s['sheet_no']=='SD-03': _elevation(lay,pkg,(28,310,630,235),'LEFT ELEVATION - C',2); _elevation(lay,pkg,(28,42,630,235),'RIGHT ELEVATION - D',3)
        elif s['sheet_no']=='SD-04': _details(lay,pkg)
        elif s['sheet_no']=='SD-05': _notes(lay,pkg)
    doc.saveas(path); return path
