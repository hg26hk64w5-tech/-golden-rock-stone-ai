"""Source-bound U-channel coordination sections and panel schedule (draft only).

Full-size blocks contain only verified section geometry. Display extents are graphic,
not manufacturing dimensions. Anchors, pins and load design remain explicit holds.
"""
import hashlib
import math
from coordination import _usable, _plain

GEOMETRY_FIELDS=('joint_mm','frame_offset_mm','frame_depth_mm','frame_width_mm','return_depth_mm')
FIXING_FIELDS=('cavity_mm','channel_width_mm','channel_depth_mm','channel_gauge_mm','channel_clearance_mm')
# Optional, drawn only when confirmed: rockwool between the channels, against the substrate.
OPTIONAL_FIXING_FIELDS=('insulation_mm',)


def compile_package(raw, pkg):
    details=[];rows=[];cursor=0
    models={m['facade']['id']:m for m in pkg['facade_models']}
    for wall in sorted(raw['walls'],key=lambda w:w['elevation']):
        panels=models[wall['elevation']]['panelization']['panels']
        fix=wall.get('installation',{})
        if not isinstance(fix,dict):raise ValueError('installation must be an object')
        if 'secondary_frame' in fix and fix['secondary_frame'] is not False:raise ValueError('Secondary frame is excluded by this U-channel detail contract')
        for op in wall.get('openings',[]):
            base_data=op.get('termination',{});kind=op.get('kind','OPENING').upper()
            sections=base_data.get('sections',{})
            if not isinstance(sections,dict):raise ValueError('termination.sections must be an object')
            allowed={'JAMB_LEFT','JAMB_RIGHT','HEAD','SILL','THRESHOLD','BASE'}
            if set(sections)-allowed:raise ValueError('Unknown termination section name')
            if any(not isinstance(v,dict) for v in sections.values()):raise ValueError('Each termination section must be an object')
            bottom={'WINDOW':'SILL','DOOR':'THRESHOLD','GLASS':'BASE'}.get(kind,'BASE')
            for side in ('JAMB_LEFT','JAMB_RIGHT','HEAD',bottom):
                data={**base_data,**sections.get(side,{})}
                needed=list(GEOMETRY_FIELDS)
                if side in ('SILL','THRESHOLD'):needed+=['sill_fall_mm']
                if side=='THRESHOLD':needed+=['threshold_level_mm']
                missing=['termination.'+f for f in needed if not _usable(f,data.get(f))]
                missing+=['installation.'+f for f in FIXING_FIELDS if not _usable(f,fix.get(f))]
                if not _usable('sealant',data.get('sealant')):missing+=['termination.sealant']
                if not _usable('waterproofing',data.get('waterproofing')):missing+=['termination.waterproofing']
                if kind not in ('WINDOW','DOOR','GLASS'):missing+=['SUPPORTED_INTERFACE_TYPE']
                if side=='BASE':missing+=['GLASS_BASE_DETAIL_REQUIRED']
                if wall['fixing_system']!='U_CHANNEL':missing+=['SYSTEM_DETAIL_NOT_IMPLEMENTED']
                values={f:d['value'] for f in needed if _usable(f,(d:=data.get(f)))}
                values.update({f:d['value'] for f in FIXING_FIELDS if _usable(f,(d:=fix.get(f)))})
                positive=[f for f in (*GEOMETRY_FIELDS,*FIXING_FIELDS) if f not in ('frame_offset_mm','channel_clearance_mm')]
                for f in positive:
                    if f in values and values[f]<=0:missing+=['POSITIVE_'+f]
                if all(f in values for f in FIXING_FIELDS):
                    if 2*values['channel_gauge_mm']>=min(values['channel_width_mm'],values['channel_depth_mm']):missing+=['CHANNEL_GAUGE_CONFLICT']
                    if values['channel_clearance_mm']+values['channel_depth_mm']>values['cavity_mm']:missing+=['CHANNEL_CAVITY_CONFLICT']
                for f in OPTIONAL_FIXING_FIELDS:
                    if f in fix:
                        if _usable(f,fix[f]):values[f]=fix[f]['value']
                        else:missing+=['installation.'+f]
                if 'insulation_mm' in values and all(f in values for f in ('cavity_mm','channel_clearance_mm')):
                    # rockwool must leave the stone-side clearance open
                    if values['insulation_mm']<=0 or values['insulation_mm']>=values['cavity_mm']-values['channel_clearance_mm']:missing+=['INSULATION_CAVITY_CONFLICT']
                if 'return_depth_mm' in values and values['return_depth_mm']<=wall['stone_thickness_mm']:missing+=['RETURN_DEPTH_CONFLICT']
                if all(f in values for f in ('frame_offset_mm','frame_depth_mm','return_depth_mm')):
                    if values['frame_offset_mm']<0 or values['frame_offset_mm']+values['frame_depth_mm']>values['return_depth_mm']:missing+=['FRAME_RETURN_CONFLICT']
                if 'sill_fall_mm' in values and 'return_depth_mm' in values:
                    if values['sill_fall_mm'] > values['return_depth_mm']:
                        missing.append('SILL_FALL_CONFLICT')
                if side in ('SILL','THRESHOLD') and all(f in values for f in ('sill_fall_mm','joint_mm','frame_depth_mm','return_depth_mm')) and values['return_depth_mm']>0:
                    if values['joint_mm']<=values['sill_fall_mm']*values['frame_depth_mm']/values['return_depth_mm']:
                        missing+=['FRAME_SILL_CLEARANCE_CONFLICT']
                token=hashlib.sha256((raw['id']+'\0'+wall['id']+'\0'+op['id']+'\0'+side).encode()).hexdigest()[:12].upper()
                x,y,w,h=op['x'],op['y'],op['width'],op['height'];tol=wall.get('kerf_mm',0)/2+.01
                adjacent=[]
                for panel in panels:
                    a,b,A,B=panel['bbox_mm']
                    touches=(abs(A-x)<=tol and min(B,y+h)>max(b,y)) if side=='JAMB_LEFT' else ((abs(a-x-w)<=tol and min(B,y+h)>max(b,y)) if side=='JAMB_RIGHT' else ((abs(b-y-h)<=tol and min(A,x+w)>max(a,x)) if side=='HEAD' else (abs(B-y)<=tol and min(A,x+w)>max(a,x))))
                    if touches:adjacent.append(panel['id'])
                pt={'JAMB_LEFT':(cursor+x,y+h/2),'JAMB_RIGHT':(cursor+x+w,y+h/2),'HEAD':(cursor+x+w/2,y+h)}.get(side,(cursor+x+w/2,y))
                details.append(dict(id='D-'+token,wall_id=wall['id'],opening_id=op['id'],side=side,
                    missing=sorted(set(missing)),status='RFI_REQUIRED' if missing else 'COORDINATION_DRAFT',
                    values=values,stone_thickness_mm=wall['stone_thickness_mm'],point_mm=pt,panel_ids=adjacent,
                    opening_kind=kind,substrate=wall.get('substrate'),
                    specs={f:data[f]['value'] for f in ('sealant','waterproofing') if _usable(f,data.get(f))},
                    sources={**{('termination.sections.'+side+'.' if f in sections.get(side,{}) else 'termination.')+f:data[f]['source'] for f in needed+['sealant','waterproofing'] if _usable(f,data.get(f))},
                             **{'installation.'+f:fix[f]['source'] for f in (*FIXING_FIELDS,*OPTIONAL_FIXING_FIELDS) if _usable(f,fix.get(f))}},
                    holds=['FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING','EDGE_AND_GROOVE_DESIGN_PENDING']))
        details+=_corner_details(raw,wall,panels,fix,cursor)
        details+=_base_details(raw,wall,panels,fix,cursor)
        details+=_crown_details(raw,wall,panels,fix,cursor)
        details+=_typical_details(raw,wall,panels,fix,cursor)
        details+=_movement_joint_details(raw,wall,panels,fix,cursor)
        details+=_fire_stop_details(raw,wall,panels,fix,cursor)
        details+=_junction_details(raw,wall,panels,fix,cursor)
        for p in panels:
            x,y,X,Y=p['bbox_mm']
            rows.append(dict(panel_id=p['id'],wall_id=wall['id'],material=wall['material_code'],
                width_mm=X-x,height_mm=Y-y,thickness_mm=wall['stone_thickness_mm'],quantity=1,
                area_m2=(X-x)*(Y-y)/1e6,
                detail_ids=[d['id'] for d in details if p['id'] in d['panel_ids'] and d['wall_id']==wall['id']],
                status='DRAFT_NOT_FOR_CUTTING'))
        cursor+=wall['width']+2000
    side_of={d['id']:d['side'] for d in details}
    for r in rows:r['edge_work']=sorted({side_of[i] for i in r['detail_ids']})
    stone_types=_stone_types(rows)
    return dict(details=details,panels=rows,panel_count=len(rows),stone_types=stone_types,
        face_area_m2=sum(r['area_m2'] for r in rows),
        ready_detail_count=sum(d['status']=='COORDINATION_DRAFT' for d in details),
        material_policy='HOT_DIP_GALVANIZED_STEEL; NO SECONDARY FRAME',
        schedule_scope='Facade face panels only; returns, copings, grooves and fabrication waste excluded.',
        allowance_note='Legacy kerf_mm is a panel joint inset, not saw-blade compensation. Separate horizontal/vertical joints pending.',
        fabrication_ready=False)


def _stone_types(rows):
    """Numbering: one mark per distinct (material, thickness, size, edge work); most frequent
    first. Sizes rounded to 0.1 mm so float noise never splits a type."""
    groups={}
    for r in rows:
        key=(r['material'],r['thickness_mm'],round(r['width_mm'],1),round(r['height_mm'],1),tuple(r['edge_work']))
        groups.setdefault(key,[]).append(r)
    order=sorted(groups.items(),key=lambda kv:(-len(kv[1]),kv[0][0],-kv[0][2]*kv[0][3],kv[0][2],kv[0][3],kv[0][4]))
    digits=max(2,len(str(len(order))))
    types=[]
    for i,(key,members) in enumerate(order,1):
        mark=f"ST-{i:0{digits}d}"
        for r in members:r['mark']=mark
        types.append(dict(mark=mark,material=key[0],thickness_mm=key[1],width_mm=key[2],height_mm=key[3],
            edge_work=list(key[4]),quantity=len(members),area_m2=sum(r['area_m2'] for r in members),
            panel_ids=[r['panel_id'] for r in members],status='DRAFT_NOT_FOR_ORDERING'))
    return types


def annotate_numbering(doc,package):
    """Stone mark under every panel id on the elevations + paginated stone schedule (SN-xx)."""
    if 'GR-PANEL-MARK' not in doc.layers:doc.layers.add('GR-PANEL-MARK',color=3)
    m=doc.modelspace();mark={r['panel_id']:r['mark'] for r in package['panels']}
    for t in list(m.query('TEXT[layer=="GR-PANEL-ID"]')):
        if t.dxf.text in mark:
            p=t.dxf.insert;h=t.dxf.height
            m.add_text(mark[t.dxf.text],height=h*.9,dxfattribs={'layer':'GR-PANEL-MARK','insert':(p.x,p.y-h*1.6)})
    rows=package['stone_types'];per=22
    weights=all(r.get('panel_weight_kg') is not None for r in rows) and bool(rows)
    cols=[('MARK',0),('MATERIAL',28),('T mm',58),('W x H mm',78),('EDGE WORK',125),('QTY',255),('AREA m2',275)]
    cols+=[('WT kg',305),('STATUS',335)] if weights else [('STATUS',305)]
    for page,start in enumerate(range(0,max(len(rows),1),per),1):
        lay=doc.layouts.new(f'SN-{page:02d}');lay.page_setup(size=(420,297),margins=(10,10,10,10))
        lay.add_text('STONE NUMBERING SCHEDULE',height=5,dxfattribs={'insert':(0,268),'layer':'GR-SECTION-NOTE'})
        lay.add_text('NOT FOR ORDERING - SITE SURVEY AND APPROVAL PENDING',height=3,dxfattribs={'insert':(0,260),'layer':'GR-SECTION-RFI'})
        lay.add_text('One mark per distinct material, thickness, size and edge work. Marks shown under each panel ID on the elevations.',height=2.2,dxfattribs={'insert':(0,254)})
        y=244
        for name,x in cols:lay.add_text(name,height=2.6,dxfattribs={'insert':(x+1,y)})
        lay.add_line((0,y-2),(400,y-2));y-=9
        for r in rows[start:start+per]:
            vals=[r['mark'],r['material'],f"{r['thickness_mm']:g}",f"{r['width_mm']:g} x {r['height_mm']:g}",
                  ', '.join(r['edge_work']) or 'FACE ONLY',str(r['quantity']),f"{r['area_m2']:.2f}"]
            vals+=[f"{r['panel_weight_kg']:.1f}",'DRAFT'] if weights else ['DRAFT']
            for (name,x),val in zip(cols,vals):lay.add_text(val,height=2.4,dxfattribs={'insert':(x+1,y)})
            lay.add_line((0,y-2.5),(400,y-2.5),dxfattribs={'color':8});y-=9
        if start+per>=len(rows):
            wt=f", {sum(r['panel_weight_kg']*r['quantity'] for r in rows):.0f} kg" if weights else ''
            lay.add_text(f"TOTAL: {sum(r['quantity'] for r in rows)} panels, {sum(r['area_m2'] for r in rows):.2f} m2 face area{wt} (no waste, returns or copings)",height=2.6,dxfattribs={'insert':(0,y-4)})


def _fixing_values(fix):
    """Verified installation values + RFIs for them (shared by wall-level details)."""
    missing=['installation.'+f for f in FIXING_FIELDS if not _usable(f,fix.get(f))]
    values={f:d['value'] for f in FIXING_FIELDS if _usable(f,(d:=fix.get(f)))}
    for f in OPTIONAL_FIXING_FIELDS:
        if f in fix:
            if _usable(f,fix[f]):values[f]=fix[f]['value']
            else:missing+=['installation.'+f]
    for f in FIXING_FIELDS:
        if f!='channel_clearance_mm' and f in values and values[f]<=0:missing+=['POSITIVE_'+f]
    if all(f in values for f in FIXING_FIELDS):
        if 2*values['channel_gauge_mm']>=min(values['channel_width_mm'],values['channel_depth_mm']):missing+=['CHANNEL_GAUGE_CONFLICT']
        if values['channel_clearance_mm']+values['channel_depth_mm']>values['cavity_mm']:missing+=['CHANNEL_CAVITY_CONFLICT']
        if 'insulation_mm' in values and (values['insulation_mm']<=0 or values['insulation_mm']>=values['cavity_mm']-values['channel_clearance_mm']):missing+=['INSULATION_CAVITY_CONFLICT']
    return values,missing


BASE_REQUIRED=('ground_clearance_mm','start_angle_leg_mm','start_angle_thickness_mm')
BASE_OPTIONAL=('mortar_backfill_mm','insulation_termination_mm')


def _base_details(raw,wall,panels,fix,cursor):
    """Wall base / first course. Clearance, start angle and optional mortar/insulation levels come
    from verified wall.base data; stone, cavity, channel from the wall's installation data."""
    b=wall.get('base')
    if b is None:return []
    if not isinstance(b,dict):raise ValueError('base must be an object')
    values,missing=_fixing_values(fix)
    for f in BASE_REQUIRED:
        if _usable(f,b.get(f)):values[f]=b[f]['value']
        else:missing.append('base.'+f)
    for f in BASE_OPTIONAL:
        if f in b:
            if _usable(f,b[f]):values[f]=b[f]['value']
            else:missing.append('base.'+f)
    if not _usable('waterproofing',b.get('waterproofing')):missing.append('base.waterproofing')
    if wall['fixing_system']!='U_CHANNEL':missing.append('SYSTEM_DETAIL_NOT_IMPLEMENTED')
    t=wall['stone_thickness_mm']
    if all(f in values for f in ('start_angle_leg_mm','start_angle_thickness_mm')):
        bearing=values['start_angle_leg_mm']-values['start_angle_thickness_mm']
        if values['start_angle_thickness_mm']<=0 or bearing<t/2:missing.append('START_ANGLE_TOO_SHORT')
        elif bearing>t:missing.append('START_ANGLE_VISIBLE_BEYOND_FACE')
    if 'mortar_backfill_mm' in values and 'insulation_termination_mm' in values and values['insulation_termination_mm']<values['mortar_backfill_mm']:
        missing.append('INSULATION_TERMINATION_CONFLICT')
    if 'insulation_termination_mm' in values and 'insulation_mm' not in values:missing.append('installation.insulation_mm')
    token=hashlib.sha256((raw['id']+'\0'+wall['id']+'\0WALL_BASE').encode()).hexdigest()[:12].upper()
    tol=wall.get('kerf_mm',0)/2+.01
    first=[p['id'] for p in panels if p['bbox_mm'][1]<=tol]
    srcs={'base.'+f:b[f]['source'] for f in (*BASE_REQUIRED,*BASE_OPTIONAL,'waterproofing') if f in b and _usable(f,b[f])}
    srcs.update({'installation.'+f:fix[f]['source'] for f in (*FIXING_FIELDS,*OPTIONAL_FIXING_FIELDS) if _usable(f,fix.get(f))})
    return [dict(id='D-'+token,wall_id=wall['id'],opening_id='BASE',side='WALL_BASE',
        missing=sorted(set(missing)),status='RFI_REQUIRED' if missing else 'COORDINATION_DRAFT',
        values=values,stone_thickness_mm=t,point_mm=(cursor+wall['width']/2,0),panel_ids=first,
        opening_kind='WALL',substrate=wall.get('substrate'),
        specs={'waterproofing':b['waterproofing']['value']} if _usable('waterproofing',b.get('waterproofing')) else {},
        sources=srcs,holds=['FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING','EDGE_AND_GROOVE_DESIGN_PENDING'])]


CROWN_REQUIRED=('crown_height_mm','top_projection_mm','bottom_projection_mm')
CROWN_GROUPS=(('face_split_mm','face_joint_mm'),('groove_width_mm','groove_depth_mm','groove_offset_mm'))
CROWN_KINDS=('TYPICAL','BALUSTRADE')


def crown_geometry(v,t):
    """Shared crown geometry (block coords): finished wall stone face on x=0, outwards is -x,
    crown bottom on y=0. Projections are measured from the finished wall stone face to the
    outer edge of each return. The sloped face runs between the two returns."""
    H=v['crown_height_mm'];Pt=v['top_projection_mm'];Pb=v['bottom_projection_mm']
    hy=H-2*t;dx=Pt-Pb
    s=t*math.hypot(dx,hy)/hy if hy>0 else float('inf')  # horizontal thickness of the sloped face
    return dict(H=H,Pt=Pt,Pb=Pb,hy=hy,dx=dx,s=s,L=math.hypot(dx,hy) if hy>0 else 0,
                x_out=lambda y:-Pb-(y-t)*dx/hy if hy>0 else -Pb)


def _crown_details(raw,wall,panels,fix,cursor):
    """Typical crown / roof-at-balustrade crown at the top of the wall (reference p.8).
    Height, projections, joint, LED and groove from verified wall.crown data; stone, cavity and
    channel from the wall's installation data. Nothing is drawn from a guess."""
    c=wall.get('crown')
    if c is None:return []
    if not isinstance(c,dict):raise ValueError('crown must be an object')
    kind=c.get('kind')
    if kind not in CROWN_KINDS:raise ValueError('crown.kind must be TYPICAL or BALUSTRADE')
    values,missing=_fixing_values(fix)
    for f in CROWN_REQUIRED:
        if _usable(f,c.get(f)) and c[f]['value']>0:values[f]=c[f]['value']
        else:missing.append('crown.'+f)
    for group in CROWN_GROUPS:
        if any(f in c for f in group):
            for f in group:
                if _usable(f,c.get(f)) and c[f]['value']>0:values[f]=c[f]['value']
                else:missing.append('crown.'+f)
    specs={}
    for f in ('waterproofing','balustrade','led'):
        if f in c or f=='waterproofing' or (f=='balustrade' and kind=='BALUSTRADE'):
            if _usable(f,c.get(f)):specs[f]=c[f]['value']
            else:missing.append('crown.'+f)
    if 'led' in c and 'face_split_mm' not in c:missing.append('CROWN_LED_NEEDS_FACE_JOINT')
    if wall['fixing_system']!='U_CHANNEL':missing.append('SYSTEM_DETAIL_NOT_IMPLEMENTED')
    t=wall['stone_thickness_mm']
    if all(f in values for f in CROWN_REQUIRED):
        g=crown_geometry(values,t)
        if g['hy']<=0:missing.append('CROWN_HEIGHT_CONFLICT')
        else:
            if min(g['Pt'],g['Pb'])<=g['s']:missing.append('CROWN_PROJECTION_CONFLICT')
            if all(f in values for f in ('face_split_mm','face_joint_mm')) and values['face_split_mm']+values['face_joint_mm']>=g['L']:
                missing.append('CROWN_FACE_SPLIT_CONFLICT')
            if all(f in values for f in CROWN_GROUPS[1]):
                upper=g['L']-(values['face_split_mm']+values['face_joint_mm'] if 'face_split_mm' in values and 'face_joint_mm' in values else 0)
                if values['groove_depth_mm']>=t/2 or values['groove_offset_mm']+values['groove_width_mm']>=upper:
                    missing.append('CROWN_GROOVE_CONFLICT')
            if all(f in values for f in ('cavity_mm','channel_clearance_mm','channel_depth_mm')):
                clr=values['channel_clearance_mm'];cd=values['channel_depth_mm'];sx=t+values['cavity_mm']
                frame_h=g['hy']-2*clr
                frame_w=(sx-1)-(max(g['x_out'](t+clr),g['x_out'](g['H']-t-clr))+g['s']+clr)
                if frame_h<=2*cd or frame_w<=2*cd:missing.append('CROWN_FRAME_CONFLICT')
    token=hashlib.sha256((raw['id']+'\0'+wall['id']+'\0WALL_CROWN').encode()).hexdigest()[:12].upper()
    tol=wall.get('kerf_mm',0)/2+.01
    top=[p['id'] for p in panels if p['bbox_mm'][3]>=wall['height']-tol]
    srcs={'crown.'+f:c[f]['source'] for f in c if f!='kind' and _usable(f,c.get(f))}
    srcs.update({'installation.'+f:fix[f]['source'] for f in (*FIXING_FIELDS,*OPTIONAL_FIXING_FIELDS) if _usable(f,fix.get(f))})
    return [dict(id='D-'+token,wall_id=wall['id'],opening_id='CROWN',side='WALL_CROWN',crown_kind=kind,
        missing=sorted(set(missing)),status='RFI_REQUIRED' if missing else 'COORDINATION_DRAFT',
        values=values,stone_thickness_mm=t,point_mm=(cursor+wall['width']/2,wall['height']),panel_ids=top,
        opening_kind='WALL',substrate=wall.get('substrate'),specs=specs,sources=srcs,
        holds=['FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING','EDGE_AND_GROOVE_DESIGN_PENDING'])]


EDGE_FIELDS=('groove_width_mm','groove_depth_mm','anchor_thickness_mm','anchor_engagement_mm')


def _edge_fixing(wall,values,missing):
    """Verified stone groove + anchor blade (wall.edge_fixing). Returns specs and the holds."""
    ef=wall.get('edge_fixing')
    holds=['FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING','EDGE_AND_GROOVE_DESIGN_PENDING']
    if ef is None:return {},holds
    if not isinstance(ef,dict):raise ValueError('edge_fixing must be an object')
    for f in EDGE_FIELDS:
        if _usable(f,ef.get(f)) and ef[f]['value']>0:values[f]=ef[f]['value']
        else:missing.append('edge_fixing.'+f)
    specs={}
    if _usable('adhesive',ef.get('adhesive')):specs['adhesive']=ef['adhesive']['value']
    else:missing.append('edge_fixing.adhesive')
    t=wall['stone_thickness_mm']
    if all(f in values for f in EDGE_FIELDS):
        if values['anchor_thickness_mm']>=values['groove_width_mm'] or values['anchor_engagement_mm']>values['groove_depth_mm']:
            missing.append('ANCHOR_GROOVE_CONFLICT')
        if values['groove_width_mm']>=t/2:missing.append('GROOVE_STONE_CONFLICT')   # leave stone each side
        if 'horizontal_joint_mm' in values and values['anchor_thickness_mm']>=values['horizontal_joint_mm']:
            missing.append('ANCHOR_JOINT_CONFLICT')                                    # blade passes the joint
    return specs,['FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING','ANCHOR_CAPACITY_PENDING']


TYPICAL_REQUIRED={'TYPICAL_VERTICAL':('horizontal_joint_mm',),'TYPICAL_HORIZONTAL':('vertical_joint_mm','channel_edge_offset_mm')}
# Bracket systems drawn in the typical sections (Omega: no approved profile yet -> RFI).
BRACKET_SYSTEMS={'L_BRACKET':'L','Z_BRACKET':'Z'}
BRACKET_FIELDS=('cavity_mm','bracket_leg_mm','bracket_thickness_mm','bracket_width_mm')


def _bracket_values(fix,system):
    """Verified bracket data (installation.*): leg = each flange length, thickness, width along
    the wall; Z also the clearance of its outer flange from the stone back. No defaults."""
    need=BRACKET_FIELDS+(('bracket_clearance_mm',) if system=='Z_BRACKET' else ())
    values={};missing=[]
    for f in need:
        if _usable(f,fix.get(f)) and fix[f]['value']>0:values[f]=fix[f]['value']
        else:missing.append('installation.'+f)
    for f in OPTIONAL_FIXING_FIELDS:
        if f in fix:
            if _usable(f,fix[f]):values[f]=fix[f]['value']
            else:missing.append('installation.'+f)
    if all(f in values for f in need):
        if 2*values['bracket_thickness_mm']>=values['bracket_leg_mm']:missing.append('BRACKET_THICKNESS_CONFLICT')
        if system=='Z_BRACKET' and values['bracket_clearance_mm']+values['bracket_thickness_mm']>=values['cavity_mm']:
            missing.append('BRACKET_CAVITY_CONFLICT')
        if 'insulation_mm' in values and (values['insulation_mm']<=0 or values['insulation_mm']>=values['cavity_mm']):
            missing.append('INSULATION_CAVITY_CONFLICT')
    return values,missing


def _typical_details(raw,wall,panels,fix,cursor):
    """Typical vertical and horizontal section of the plain wall. Panel module = the wall's most
    common engine panel; joints and channel edge offset from verified wall.typical_sections.
    With kerf_mm > 0 the engine already insets panels by the joint, so the kerf must equal the
    joint; with kerf 0 the stone is the module less the joint."""
    ts=wall.get('typical_sections')
    if ts is None:return []
    if not isinstance(ts,dict):raise ValueError('typical_sections must be an object')
    from collections import Counter
    sizes=Counter((round(p['bbox_mm'][2]-p['bbox_mm'][0],1),round(p['bbox_mm'][3]-p['bbox_mm'][1],1)) for p in panels)
    (mw,mh),_=sizes.most_common(1)[0]
    kerf=wall.get('kerf_mm',0) or 0
    out=[];bk=BRACKET_SYSTEMS.get(wall['fixing_system'])
    for side,needed in TYPICAL_REQUIRED.items():
        if bk:needed=tuple('bracket_edge_offset_mm' if f=='channel_edge_offset_mm' else f for f in needed)
        values,missing=_bracket_values(fix,wall['fixing_system']) if bk else _fixing_values(fix)
        for f in needed:
            if _usable(f,ts.get(f)) and ts[f]['value']>0:values[f]=ts[f]['value']
            else:missing.append('typical_sections.'+f)
        if not _usable('waterproofing',ts.get('waterproofing')):missing.append('typical_sections.waterproofing')
        if wall['fixing_system']!='U_CHANNEL' and not bk:missing.append('SYSTEM_DETAIL_NOT_IMPLEMENTED')
        jf=needed[0];module=mh if side=='TYPICAL_VERTICAL' else mw
        if jf in values:
            if kerf>0 and abs(kerf-values[jf])>1e-6:missing.append('JOINT_KERF_CONFLICT')
            stone=module if kerf>0 else module-values[jf]
            if stone<=0:missing.append('JOINT_PANEL_CONFLICT')
            values['module_mm']=module;values['stone_size_mm']=stone
            for of,wf,code in (('channel_edge_offset_mm','channel_width_mm','CHANNEL_OFFSET_CONFLICT'),
                               ('bracket_edge_offset_mm','bracket_width_mm','BRACKET_OFFSET_CONFLICT')):
                if of in values and wf in values:
                    off=values[of]
                    if off<=values[wf]/2 or off>=stone/2:missing.append(code)
        specs={'waterproofing':ts['waterproofing']['value']} if _usable('waterproofing',ts.get('waterproofing')) else {}
        holds=['FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING','EDGE_AND_GROOVE_DESIGN_PENDING']
        if side=='TYPICAL_VERTICAL':
            extra,holds=_edge_fixing(wall,values,missing);specs.update(extra)
        token=hashlib.sha256((raw['id']+'\0'+wall['id']+'\0'+side).encode()).hexdigest()[:12].upper()
        ids=[p['id'] for p in panels if (round(p['bbox_mm'][2]-p['bbox_mm'][0],1),round(p['bbox_mm'][3]-p['bbox_mm'][1],1))==(mw,mh)]
        srcs={'typical_sections.'+f:ts[f]['source'] for f in ts if _usable(f,ts.get(f))}
        srcs.update({'installation.'+f:fix[f]['source'] for f in (*FIXING_FIELDS,*BRACKET_FIELDS,'bracket_clearance_mm',*OPTIONAL_FIXING_FIELDS) if _usable(f,fix.get(f))})
        srcs['panel module']='GRES panelization (most common panel of the wall)'
        ef=wall.get('edge_fixing') if side=='TYPICAL_VERTICAL' else None
        if isinstance(ef,dict):srcs.update({'edge_fixing.'+f:ef[f]['source'] for f in ef if _usable(f,ef.get(f))})
        out.append(dict(id='D-'+token,wall_id=wall['id'],opening_id='TYPICAL',side=side,
            missing=sorted(set(missing)),status='RFI_REQUIRED' if missing else 'COORDINATION_DRAFT',
            values=values,stone_thickness_mm=wall['stone_thickness_mm'],
            point_mm=(cursor+wall['width']*(.35 if side=='TYPICAL_VERTICAL' else .65),wall['height']/2),panel_ids=ids,
            opening_kind='WALL',substrate=wall.get('substrate'),bracket=bk,
            specs=specs,sources=srcs,holds=holds))
        if side=='TYPICAL_VERTICAL' and 'edge_fixing' in wall:
            # enlarged joint detail: the groove and anchor are too small to read at panel scale
            e=dict(out[-1]);e['side']='EDGE_FIXING';e['opening_id']='TYPICAL'
            e['id']='D-'+hashlib.sha256((raw['id']+'\0'+wall['id']+'\0EDGE_FIXING').encode()).hexdigest()[:12].upper()
            e['point_mm']=(out[-1]['point_mm'][0]+300,out[-1]['point_mm'][1])
            out.append(e)
    return out


JN_REQUIRED=('position_mm','joint_mm','backer_rod_mm','sealant_depth_mm','adjacent_thickness_mm','adjacent_face_offset_mm')


def _junction_bond(v,t):
    """Depth range (from the stone face) where both faces exist for the sealant to bond to."""
    T=v['cavity_mm']+t;of=v['adjacent_face_offset_mm']
    start=-T+max(of,0);end=min(-v['cavity_mm'],-T+of+v['adjacent_thickness_mm'])
    return start,end


def _junction_details(raw,wall,panels,fix,cursor):
    """Stone to glass/metal junction at the edge of the stone field: sealant joint, each side
    supported by its own system, either panel replaceable without removing the other."""
    jns=wall.get('junctions',[])
    if not isinstance(jns,list):raise ValueError('junctions must be a list')
    out=[];tol=wall.get('kerf_mm',0)/2+.01;t=wall['stone_thickness_mm']
    for jn in jns:
        if (not isinstance(jn,dict) or not jn.get('id') or jn.get('orientation') not in ('VERTICAL','HORIZONTAL')
                or jn.get('adjacent_kind') not in ('GLASS','METAL')):
            raise ValueError('Each junction needs id, orientation VERTICAL|HORIZONTAL and adjacent_kind GLASS|METAL')
        vert=jn['orientation']=='VERTICAL'
        values,missing=_fixing_values(fix)
        for f in JN_REQUIRED:
            if _usable(f,jn.get(f)) and (jn[f]['value']>0 or f in ('position_mm','adjacent_face_offset_mm')):values[f]=jn[f]['value']
            else:missing.append('junction.'+f)
        specs={}
        for f in ('adjacent','sealant','waterproofing'):
            if _usable(f,jn.get(f)):specs[f]=jn[f]['value']
            else:missing.append('junction.'+f)
        if wall['fixing_system']!='U_CHANNEL':missing.append('SYSTEM_DETAIL_NOT_IMPLEMENTED')
        side=None;ids=[]
        if 'position_mm' in values:
            pos=values['position_mm'];lo,hi=(0,2) if vert else (1,3)
            before=[p['id'] for p in panels if abs(p['bbox_mm'][hi]-pos)<=tol]
            after=[p['id'] for p in panels if abs(p['bbox_mm'][lo]-pos)<=tol]
            if before and after:missing.append('JUNCTION_INSIDE_STONE_FIELD')
            elif not before and not after:missing.append('JUNCTION_NOT_AT_STONE_EDGE')
            else:side='BEFORE' if before else 'AFTER';ids=before or after
        if all(f in values for f in ('joint_mm','backer_rod_mm')) and values['backer_rod_mm']<=values['joint_mm']:
            missing.append('BACKER_ROD_TOO_SMALL')
        if all(f in values for f in JN_REQUIRED) and 'cavity_mm' in values:
            a,b=_junction_bond(values,t)
            if a+values['sealant_depth_mm']>b:missing.append('JUNCTION_FACE_OFFSET_CONFLICT')
            elif a+values['sealant_depth_mm']+values['backer_rod_mm']>b:missing.append('BACKER_ROD_DEPTH_CONFLICT')
        token=hashlib.sha256((raw['id']+'\0'+wall['id']+'\0'+jn['id']+'\0SYSTEM_JUNCTION').encode()).hexdigest()[:12].upper()
        pos=values.get('position_mm',0)
        pt=(cursor+pos,wall['height']/2) if vert else (cursor+wall['width']/2,pos)
        srcs={'junction.'+f:jn[f]['source'] for f in jn if f not in ('id','orientation','adjacent_kind') and _usable(f,jn.get(f))}
        srcs.update({'installation.'+f:fix[f]['source'] for f in (*FIXING_FIELDS,*OPTIONAL_FIXING_FIELDS) if _usable(f,fix.get(f))})
        out.append(dict(id='D-'+token,wall_id=wall['id'],opening_id=jn['id'],side='SYSTEM_JUNCTION',
            joint_orientation=jn['orientation'],adjacent_kind=jn['adjacent_kind'],stone_side=side,
            missing=sorted(set(missing)),status='RFI_REQUIRED' if missing else 'COORDINATION_DRAFT',
            values=values,stone_thickness_mm=t,point_mm=pt,panel_ids=ids,opening_kind='WALL',
            substrate=wall.get('substrate'),specs=specs,sources=srcs,
            holds=['ADJACENT_SYSTEM_COORDINATION_PENDING','FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING']))
    return out


FS_REQUIRED=('level_mm','slab_depth_mm','firestop_depth_mm','closure_thickness_mm')
FS_SPECS=('firestop','closure','sealant','waterproofing')


def _fire_stop_details(raw,wall,panels,fix,cursor):
    """Fire and smoke stop closing the cavity at a slab edge (rockwool on a closure, sealed)."""
    fss=wall.get('fire_stops',[])
    if not isinstance(fss,list):raise ValueError('fire_stops must be a list')
    out=[]
    for fs in fss:
        if not isinstance(fs,dict) or not fs.get('id'):raise ValueError('Each fire stop needs an id')
        values,missing=_fixing_values(fix)
        for f in FS_REQUIRED:
            if _usable(f,fs.get(f)) and fs[f]['value']>0:values[f]=fs[f]['value']
            else:missing.append('fire_stop.'+f)
        specs={}
        for f in FS_SPECS:
            if _usable(f,fs.get(f)):specs[f]=fs[f]['value']
            else:missing.append('fire_stop.'+f)
        if wall['fixing_system']!='U_CHANNEL':missing.append('SYSTEM_DETAIL_NOT_IMPLEMENTED')
        if 'level_mm' in values and not 0<values['level_mm']<=wall['height']:missing.append('FIRE_STOP_LEVEL_OUTSIDE_WALL')
        if 'closure_thickness_mm' in values and 'firestop_depth_mm' in values and values['closure_thickness_mm']>=values['firestop_depth_mm']:
            missing.append('CLOSURE_FIRESTOP_CONFLICT')
        token=hashlib.sha256((raw['id']+'\0'+wall['id']+'\0'+fs['id']+'\0FIRE_STOP').encode()).hexdigest()[:12].upper()
        lv=values.get('level_mm',0);tol=wall.get('kerf_mm',0)/2+.01
        ids=[p['id'] for p in panels if p['bbox_mm'][1]-tol<=lv<=p['bbox_mm'][3]+tol]
        srcs={'fire_stop.'+f:fs[f]['source'] for f in fs if f!='id' and _usable(f,fs.get(f))}
        srcs.update({'installation.'+f:fix[f]['source'] for f in (*FIXING_FIELDS,*OPTIONAL_FIXING_FIELDS) if _usable(f,fix.get(f))})
        out.append(dict(id='D-'+token,wall_id=wall['id'],opening_id=fs['id'],side='FIRE_STOP',
            missing=sorted(set(missing)),status='RFI_REQUIRED' if missing else 'COORDINATION_DRAFT',
            values=values,stone_thickness_mm=wall['stone_thickness_mm'],point_mm=(cursor+wall['width']*.2,lv),
            panel_ids=ids,opening_kind='WALL',substrate=wall.get('substrate'),specs=specs,sources=srcs,
            holds=['FIRE_ENGINEER_REVIEW_PENDING','FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING']))
    return out


MJ_REQUIRED=('position_mm','joint_mm','backer_rod_mm','sealant_depth_mm')


def _movement_joint_details(raw,wall,panels,fix,cursor):
    """Movement joints on panel joint lines: sealant + backer rod, nothing bridges the joint."""
    mjs=wall.get('movement_joints',[])
    if not isinstance(mjs,list):raise ValueError('movement_joints must be a list')
    out=[];tol=wall.get('kerf_mm',0)/2+.01;t=wall['stone_thickness_mm']
    for mj in mjs:
        if not isinstance(mj,dict) or not mj.get('id') or mj.get('orientation') not in ('VERTICAL','HORIZONTAL'):
            raise ValueError('Each movement joint needs id and orientation VERTICAL|HORIZONTAL')
        vert=mj['orientation']=='VERTICAL'
        values,missing=_fixing_values(fix)
        for f in MJ_REQUIRED:
            if _usable(f,mj.get(f)) and (mj[f]['value']>0 or f=='position_mm'):values[f]=mj[f]['value']
            else:missing.append('movement_joint.'+f)
        specs={}
        for f in ('sealant','waterproofing'):
            if _usable(f,mj.get(f)):specs[f]=mj[f]['value']
            else:missing.append('movement_joint.'+f)
        if wall['fixing_system']!='U_CHANNEL':missing.append('SYSTEM_DETAIL_NOT_IMPLEMENTED')
        ids=[]
        if 'position_mm' in values:
            pos=values['position_mm'];lo,hi=(0,2) if vert else (1,3)
            before=[p['id'] for p in panels if abs(p['bbox_mm'][hi]-pos)<=tol]
            after=[p['id'] for p in panels if abs(p['bbox_mm'][lo]-pos)<=tol]
            if not before or not after:missing.append('MOVEMENT_JOINT_NOT_ON_PANEL_JOINT')
            ids=before+after
        if all(f in values for f in ('joint_mm','backer_rod_mm')) and values['backer_rod_mm']<=values['joint_mm']:
            missing.append('BACKER_ROD_TOO_SMALL')
        if all(f in values for f in ('sealant_depth_mm','backer_rod_mm')) and values['sealant_depth_mm']+values['backer_rod_mm']>t:
            missing.append('BACKER_ROD_DEPTH_CONFLICT')
        token=hashlib.sha256((raw['id']+'\0'+wall['id']+'\0'+mj['id']+'\0MOVEMENT_JOINT').encode()).hexdigest()[:12].upper()
        pos=values.get('position_mm',0)
        pt=(cursor+pos,wall['height']/2) if vert else (cursor+wall['width']/2,pos)
        srcs={'movement_joint.'+f:mj[f]['source'] for f in mj if f not in ('id','orientation') and _usable(f,mj.get(f))}
        srcs.update({'installation.'+f:fix[f]['source'] for f in (*FIXING_FIELDS,*OPTIONAL_FIXING_FIELDS) if _usable(f,fix.get(f))})
        out.append(dict(id='D-'+token,wall_id=wall['id'],opening_id=mj['id'],side='MOVEMENT_JOINT',joint_orientation=mj['orientation'],
            missing=sorted(set(missing)),status='RFI_REQUIRED' if missing else 'COORDINATION_DRAFT',
            values=values,stone_thickness_mm=t,point_mm=pt,panel_ids=ids,opening_kind='WALL',
            substrate=wall.get('substrate'),specs=specs,sources=srcs,
            holds=['FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING','MOVEMENT_JOINT_DESIGN_PENDING']))
    return out


CORNER_JOINTS={'45_DEGREE_MITRE':'45 DEGREE MITRE','5MM_THEN_45_BIRDS_MOUTH':"5 MM THEN 45 DEGREE BIRD'S MOUTH"}
INTERNAL_JOINTS={'45_DEGREE_MITRE':'45 DEGREE MITRE','BUTT_JOINT':'BUTT JOINT'}
BIRDS_MOUTH_NOSE_MM=5


def corner_joint_text(d):
    if d['corner_joint']=='BUTT_JOINT':
        return f"BUTT JOINT {d['values']['joint_mm']:g} MM, {d['running_leg'].replace('_',' ')} RUNS THROUGH"
    return {**CORNER_JOINTS,**INTERNAL_JOINTS}[d['corner_joint']]  # defined by the approved option name itself (knowledge.corner_options)


def _corner_details(raw,wall,panels,fix,cursor):
    """Wall corner details. Corner type comes from the approved options; stone, cavity, channel and
    rockwool from the wall's verified installation data. Nothing is drawn from a guess."""
    out=[];corners=wall.get('corners',[])
    if not isinstance(corners,list):raise ValueError('corners must be a list')
    for c in corners:
        if not isinstance(c,dict) or c.get('position') not in ('LEFT','RIGHT') or c.get('kind') not in ('EXTERNAL','INTERNAL') or not c.get('id'):
            raise ValueError('Each corner needs id, position LEFT|RIGHT and kind EXTERNAL|INTERNAL')
        missing=[]
        allowed_joints=CORNER_JOINTS if c['kind']=='EXTERNAL' else INTERNAL_JOINTS
        if not _usable('corner_joint',c.get('corner_joint')):missing+=['corner.corner_joint']
        elif c['corner_joint']['value'] not in allowed_joints:missing+=['CORNER_JOINT_UNSUPPORTED']
        if not _usable('waterproofing',c.get('waterproofing')):missing+=['corner.waterproofing']
        missing+=['installation.'+f for f in FIXING_FIELDS if not _usable(f,fix.get(f))]
        if wall['fixing_system']!='U_CHANNEL':missing+=['SYSTEM_DETAIL_NOT_IMPLEMENTED']
        values={f:d['value'] for f in FIXING_FIELDS if _usable(f,(d:=fix.get(f)))}
        for f in OPTIONAL_FIXING_FIELDS:
            if f in fix:
                if _usable(f,fix[f]):values[f]=fix[f]['value']
                else:missing+=['installation.'+f]
        for f in FIXING_FIELDS:
            if f!='channel_clearance_mm' and f in values and values[f]<=0:missing+=['POSITIVE_'+f]
        if all(f in values for f in FIXING_FIELDS):
            if 2*values['channel_gauge_mm']>=min(values['channel_width_mm'],values['channel_depth_mm']):missing+=['CHANNEL_GAUGE_CONFLICT']
            if values['channel_clearance_mm']+values['channel_depth_mm']>values['cavity_mm']:missing+=['CHANNEL_CAVITY_CONFLICT']
            if 'insulation_mm' in values and (values['insulation_mm']<=0 or values['insulation_mm']>=values['cavity_mm']-values['channel_clearance_mm']):missing+=['INSULATION_CAVITY_CONFLICT']
        joint=c['corner_joint']['value'] if _usable('corner_joint',c.get('corner_joint')) else None
        specs={'waterproofing':c['waterproofing']['value']} if _usable('waterproofing',c.get('waterproofing')) else {}
        running=None
        if c['kind']=='INTERNAL' and joint=='BUTT_JOINT':
            # which leg runs through has no safe default: it is stated, never assumed
            if c.get('running_leg') in ('THIS_WALL','ADJACENT_WALL'):running=c['running_leg']
            else:missing+=['corner.running_leg']
            if _usable('joint_mm',c.get('joint_mm')) and c['joint_mm']['value']>0:values['joint_mm']=c['joint_mm']['value']
            else:missing+=['corner.joint_mm']
            if _usable('sealant',c.get('sealant')):specs['sealant']=c['sealant']['value']
            else:missing+=['corner.sealant']
        if joint=='5MM_THEN_45_BIRDS_MOUTH' and wall['stone_thickness_mm']<=BIRDS_MOUTH_NOSE_MM:missing+=['BIRDS_MOUTH_STONE_TOO_THIN']
        token=hashlib.sha256((raw['id']+'\0'+wall['id']+'\0'+c['id']+'\0WALL_CORNER').encode()).hexdigest()[:12].upper()
        edge=0 if c['position']=='LEFT' else wall['width'];tol=wall.get('kerf_mm',0)/2+.01
        adjacent=[p['id'] for p in panels if abs((p['bbox_mm'][0] if c['position']=='LEFT' else p['bbox_mm'][2])-edge)<=tol]
        out.append(dict(id='D-'+token,wall_id=wall['id'],opening_id=c['id'],side='WALL_CORNER',
            corner_kind=c['kind'],corner_position=c['position'],corner_joint=joint,running_leg=running,
            missing=sorted(set(missing)),status='RFI_REQUIRED' if missing else 'COORDINATION_DRAFT',
            values=values,stone_thickness_mm=wall['stone_thickness_mm'],point_mm=(cursor+edge,wall['height']/2),
            panel_ids=adjacent,opening_kind='WALL',substrate=wall.get('substrate'),
            specs=specs,
            sources={**{'corner.'+f:c[f]['source'] for f in ('corner_joint','waterproofing','joint_mm','sealant') if _usable(f,c.get(f))},
                     **{'installation.'+f:fix[f]['source'] for f in (*FIXING_FIELDS,*OPTIONAL_FIXING_FIELDS) if _usable(f,fix.get(f))}},
            holds=['FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING','EDGE_AND_GROOVE_DESIGN_PENDING']))
    return out


def _rect(space,x,y,w,h,layer):
    space.add_lwpolyline([(x,y),(x+w,y),(x+w,y+h),(x,y+h)],close=True,dxfattribs={'layer':layer})


def _dim_text(m):
    """Dimension text written explicitly: ezdxf's own rounding turned 1.5 into 2 in these files."""
    return f"{round(m,1):g}"


def _dim(space,p1,p2,base,angle=0,k=1.0):
    a=math.radians(angle);m=abs((p2[0]-p1[0])*math.cos(a)+(p2[1]-p1[1])*math.sin(a))
    space.add_linear_dim(base=base,p1=p1,p2=p2,angle=angle,text=_dim_text(m),
        override={'dimtxt':11*k,'dimasz':3*k,'dimexo':1,'dimexe':2,'dimdec':2,'dimtad':1},
        dxfattribs={'layer':'GR-SECTION-DIM'}).render()


def _fill(block,pts,layer,color=None,pattern=None,scale=1.0):
    attribs={'layer':layer}
    h=block.add_hatch(color=color if color is not None else 256,dxfattribs=attribs)
    if pattern:h.set_pattern_fill(pattern,scale=scale,color=color if color is not None else 256)
    h.paths.add_polyline_path(pts,is_closed=True)
    return h


LABEL_H=12   # block units; plots >= 1.8 mm at the DT sheet scale (see SheetLegibility)
TITLE_H=18


def _label(block,target,text,anchor,height=LABEL_H,right=False):
    """Leader from the target point to a label anchor; text sits after the elbow.
    right=True: labels on the left of the drawing, text right-aligned to the elbow."""
    from ezdxf.enums import TextEntityAlignment
    tx,ty=anchor;k=-1 if right else 1
    block.add_lwpolyline([target,(tx-12*k,ty),(tx,ty)],dxfattribs={'layer':'GR-SECTION-LEADER'})
    block.add_circle(target,1.2,dxfattribs={'layer':'GR-SECTION-LEADER'})
    t=block.add_text(text,height=height,dxfattribs={'layer':'GR-SECTION-LABEL'})
    t.set_placement((tx+3*k,ty-height/2),align=TextEntityAlignment.RIGHT if right else TextEntityAlignment.LEFT)


def _uncrossed(targets,slots):
    """Assign label slots to leader targets so that no two leaders cross: start from the given
    order and swap any crossing pair. A swap uncrosses that pair and shortens the total leader
    length, so the loop ends. targets/slots are paired by index; returns the reordered slots."""
    def orient(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    def cross(p1,p2,q1,q2):
        return orient(q1,q2,p1)*orient(q1,q2,p2)<-1e-9 and orient(p1,p2,q1)*orient(p1,p2,q2)<-1e-9
    slots=list(slots)
    for _ in range(len(slots)**2+1):
        hit=next(((i,j) for i in range(len(slots)) for j in range(i+1,len(slots))
                  if cross(targets[i],slots[i],targets[j],slots[j])),None)
        if not hit:break
        i,j=hit;slots[i],slots[j]=slots[j],slots[i]
    return slots


def _stack(block,ordered,lx,top,step,height=LABEL_H,right=False):
    """Labels in a column at lx, from top down, leaders uncrossed (see _uncrossed)."""
    k=-1 if right else 1
    targets=[t for t,_ in ordered];elbows=[(lx-12*k,top-n*step) for n in range(len(ordered))]
    for (target,text),(ex,ey) in zip(ordered,_uncrossed(targets,elbows)):
        _label(block,target,text,(lx,ey),height=height,right=right)


TITLES={'JAMB_LEFT':'SECTION: TYPICAL {k} JAMB DETAIL (LEFT)','JAMB_RIGHT':'SECTION: TYPICAL {k} JAMB DETAIL (RIGHT)',
        'HEAD':'SECTION: TYPICAL {k} HEAD DETAIL','SILL':'SECTION: TYPICAL WINDOW SILL DETAIL',
        'THRESHOLD':'SECTION: TYPICAL DOOR THRESHOLD DETAIL','BASE':'SECTION: TYPICAL BASE DETAIL',
        'WALL_CORNER':'SECTION: TYPICAL WALL CORNER DETAIL','WALL_BASE':'SECTION: TYPICAL WALL BASE DETAIL',
        'WALL_CROWN':'SECTION: TYPICAL CROWN DETAIL','TYPICAL_VERTICAL':'SECTION: TYPICAL VERTICAL SECTION',
        'TYPICAL_HORIZONTAL':'SECTION: TYPICAL HORIZONTAL SECTION','EDGE_FIXING':'SECTION: TYPICAL STONE EDGE GROOVE AND ANCHOR (ENLARGED)',
        'FIRE_STOP':'SECTION: TYPICAL FIRE STOP AT SLAB EDGE'}


def section_title(d):
    if d['side']=='WALL_CROWN' and d.get('crown_kind')=='BALUSTRADE':return 'SECTION: ROOF AT BALUSTRADE CROWN DETAIL'
    if d['side']=='SYSTEM_JUNCTION':return f"SECTION: TYPICAL STONE TO {d['adjacent_kind']} JUNCTION ({d['joint_orientation']})"
    if d['side']=='MOVEMENT_JOINT':return f"SECTION: TYPICAL {d['joint_orientation']} MOVEMENT JOINT"
    if d['side']=='WALL_CORNER' and d.get('corner_kind')=='INTERNAL':return 'SECTION: TYPICAL INTERNAL WALL CORNER DETAIL'
    return TITLES[d['side']].format(k=d.get('opening_kind','OPENING'))


def _title_bubble(block,d,k=1.0):
    """Reference style: circle with cross, 'SECTION: ...' and NTS, below the drawing."""
    from ezdxf import bbox
    ext=bbox.extents(block);ty=ext.extmin.y-50*k;r=16*k
    block.add_circle((ext.extmin.x+r+2,ty),r,dxfattribs={'layer':'GR-SECTION-TITLE'})
    block.add_line((ext.extmin.x+2,ty),(ext.extmin.x+2*r+2,ty),dxfattribs={'layer':'GR-SECTION-TITLE'})
    block.add_line((ext.extmin.x+r+2,ty-r),(ext.extmin.x+r+2,ty+r),dxfattribs={'layer':'GR-SECTION-TITLE'})
    block.add_text(section_title(d),height=TITLE_H*k,dxfattribs={'layer':'GR-SECTION-TITLE','insert':(ext.extmin.x+2*r+10,ty+2*k)})
    block.add_text('NTS - DIMENSIONS FROM VERIFIED PROJECT DATA ONLY',height=LABEL_H*k,dxfattribs={'layer':'GR-SECTION-TITLE','insert':(ext.extmin.x+2*r+10,ty-14*k)})


def _channel(block,cx,y_open,y_web,v,bolt_to=-60):
    """U-channel across a horizontal leg: open towards the stone (y_open), web on the substrate side,
    with a spring nut inside and a bolt line into the substrate. Returns label targets."""
    cw=v['channel_width_mm'];g=v['channel_gauge_mm']
    a,b=cx-cw/2,cx+cw/2
    pts=[(a,y_open),(a,y_web),(b,y_web),(b,y_open),(b-g,y_open),(b-g,y_web+g),(a+g,y_web+g),(a+g,y_open)]
    block.add_lwpolyline(pts,close=True,dxfattribs={'layer':'GR-SECTION-CHANNEL'});_fill(block,pts,'GR-SECTION-CHANNEL',1)
    depth=y_open-y_web;ny=y_web+g+1
    nut=[(cx-cw/4,ny),(cx+cw/4,ny),(cx+cw/4,ny+depth/5),(cx-cw/4,ny+depth/5)]
    block.add_lwpolyline(nut,close=True,dxfattribs={'layer':'GR-SECTION-FIXING'})
    block.add_line((cx,ny),(cx,bolt_to),dxfattribs={'layer':'GR-SECTION-FIXING'})
    return (b,(y_open+y_web)/2),(cx,ny+depth/10)


def draw_corner(block,d):
    if d.get('corner_kind')=='INTERNAL':return draw_internal_corner(block,d)
    """Plan section of an EXTERNAL wall corner (reference p.8 'TYPICAL WALL CORNER DETAIL').
    Substrate faces on y=0 (leg A) and x=0 (leg B); the leg B geometry is leg A swapped about
    y=x. Stone, cavity, channel, rockwool from verified data; extents are graphic only."""
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];clr=v['channel_clearance_mm']
    cw=v['channel_width_mm'];cd=v['channel_depth_mm'];ins=v.get('insulation_mm')
    L=max(400,cw*8);K=1.5  # K: larger annotation, this drawing is shrunk more on the sheet
    sw=lambda pts:[(y,x) for x,y in pts]
    # substrate: L-shaped crop of the wall corner (graphic extent, never dimensioned)
    sub=[(-L,0),(0,0),(0,-L),(-200,-L),(-200,-200),(-L,-200)]
    block.add_lwpolyline(sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'})
    _fill(block,sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',4)
    # waterproofing on both substrate faces, continuous round the corner
    block.add_lwpolyline([(-L,1),(1,1),(1,-L)],dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    # stone legs meeting at the approved corner joint
    T=cav+t
    if d['corner_joint']=='5MM_THEN_45_BIRDS_MOUTH':
        n=BIRDS_MOUTH_NOSE_MM
        A=[(-L,cav),(cav,cav),(T-n,T-n),(T-n,T),(-L,T)]
        B=[(cav,-L),(T,-L),(T,T),(T-n,T),(T-n,T-n),(cav,cav)]
    else:
        A=[(-L,cav),(cav,cav),(T,T),(-L,T)];B=sw(A)
    for leg in (A,B):
        block.add_lwpolyline(leg,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,leg,'GR-SECTION-STONE',30)
    block.add_line((-L,cav-10),(-L,T+10),dxfattribs={'layer':'GR-SECTION-BREAK'})
    block.add_line((cav-10,-L),(T+10,-L),dxfattribs={'layer':'GR-SECTION-BREAK'})
    # U-channels, one per leg, and rockwool between them against the substrate
    cx=-L*.55;y_open=cav-clr;y_web=y_open-cd
    ch_target,nut_target=_channel(block,cx,y_open,y_web,v)
    ents=list(block)
    _channel(block,cx,y_open,y_web,v)
    from ezdxf.math import Matrix44
    swap=Matrix44([0,1,0,0, 1,0,0,0, 0,0,1,0, 0,0,0,1])  # reflection about y=x
    for e in list(block)[len(ents):]:
        pat=(e.dxf.pattern_name,e.dxf.pattern_scale,e.dxf.color) if e.dxftype()=='HATCH' and e.pattern else None
        e.transform(swap)
        if pat:e.set_pattern_fill(pat[0],color=pat[2],scale=pat[1])
    if ins:
        for a,b in ((-L,cx-cw/2-4),(cx+cw/2+4,ins)):
            band=[(a,1),(b,1),(b,1+ins),(a,1+ins)]
            block.add_lwpolyline(band,close=True,dxfattribs={'layer':'GR-SECTION-INSULATION'});_fill(block,band,'GR-SECTION-INSULATION',51)
        for a,b in ((-L,cx-cw/2-4),(cx+cw/2+4,1)):
            band=sw([(a,1),(b,1),(b,1+ins),(a,1+ins)])
            block.add_lwpolyline(band,close=True,dxfattribs={'layer':'GR-SECTION-INSULATION'});_fill(block,band,'GR-SECTION-INSULATION',51)
    # verified dimensions only
    _dim(block,(-L+30,cav),(-L+30,T),(-L-25,0),90,k=K)
    _dim(block,(-L+30,0),(-L+30,cav),(-L-25,0),90,k=K)
    _dim(block,(cav,-L+30),(T,-L+30),(0,-L-25),k=K)
    _dim(block,(cx-cw/2,y_web),(cx+cw/2,y_web),(0,T+30),k=K)
    if d['corner_joint']=='5MM_THEN_45_BIRDS_MOUTH':
        _dim(block,(T-BIRDS_MOUTH_NOSE_MM,T),(T,T),(0,T+30),k=K)
    # labels: leg A items on the left (right-aligned), the corner joint on the right
    labels=[((-L*.6,-120),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT')),
            ((-L*.85,1),'WATERPROOFING: '+d.get('specs',{}).get('waterproofing','RFI')),
            (ch_target,f"U-CHANNEL {cw:g} x {cd:g} x {v['channel_gauge_mm']:g}"),
            (nut_target,'SPRING NUT + BOLT - DESIGN PENDING'),
            ((-L*.3,cav+t/2),f"STONE CLADDING {t:g} MM")]
    if ins:labels.append(((-L*.9,1+ins/2),f"ROCKWOOL {ins:g} MM"))
    ys=[p[1] for p,_ in labels];top,bottom=max(ys)+60,min(ys)-20
    step=(top-bottom)/max(len(labels)-1,1);lx=-L-90
    _stack(block,list(sorted(labels,key=lambda l:(-l[0][1],l[0][0]))),lx,top,step,height=LABEL_H*K,right=True)
    _label(block,((cav+T)/2,(cav+T)/2),'CORNER JOINT: '+corner_joint_text(d),(T+10,T+110),height=LABEL_H*K,right=True)
    _title_bubble(block,d,K)


def _transform_new(block,start,matrix):
    """Apply a transform to the entities added since index start, keeping hatch patterns."""
    for e in list(block)[start:]:
        pat=(e.dxf.pattern_name,e.dxf.pattern_scale,e.dxf.color) if e.dxftype()=='HATCH' and e.pattern else None
        e.transform(matrix)
        if pat:e.set_pattern_fill(pat[0],color=pat[2],scale=pat[1])


def draw_internal_corner(block,d):
    """Plan section of an INTERNAL wall corner. Substrate faces on y=0 (leg A = this wall, stone
    below) and x=0 (leg B = adjacent wall, stone to the left). Mitre, or butt joint with the
    stated running leg. Stone, cavity, channel, rockwool, joint from verified data."""
    from ezdxf.math import Matrix44
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];clr=v['channel_clearance_mm']
    cw=v['channel_width_mm'];cd=v['channel_depth_mm'];ins=v.get('insulation_mm')
    L=max(400,cw*8);K=1.5;T=cav+t
    sw=lambda pts:[(y,x) for x,y in pts]
    swap=Matrix44([0,1,0,0, 1,0,0,0, 0,0,1,0, 0,0,0,1])
    sub=[(-L,0),(0,0),(0,-L),(200,-L),(200,200),(-L,200)]
    block.add_lwpolyline(sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'})
    _fill(block,sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',4)
    block.add_lwpolyline([(-L,-1),(-1,-1),(-1,-L)],dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    # stone legs: A along y in [-T,-cav], B along x in [-T,-cav]
    if d['corner_joint']=='BUTT_JOINT':
        j=v['joint_mm']
        run=[(-L,-T),(-cav,-T),(-cav,-cav),(-L,-cav)]          # runs through to the other leg's back
        stop=[(-T,-L),(-cav,-L),(-cav,-T-j),(-T,-T-j)]         # stops against its face with the joint
        A,B=(run,stop) if d['running_leg']=='THIS_WALL' else (sw(stop),sw(run))
    else:
        A=[(-L,-T),(-T,-T),(-cav,-cav),(-L,-cav)];B=sw(A)
    for leg in (A,B):
        block.add_lwpolyline(leg,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,leg,'GR-SECTION-STONE',30)
    block.add_line((-L,-T-10),(-L,-cav+10),dxfattribs={'layer':'GR-SECTION-BREAK'})
    block.add_line((-T-10,-L),(-cav+10,-L),dxfattribs={'layer':'GR-SECTION-BREAK'})
    # channels: drawn opening upwards, then mirrored so they open towards the stone (down)
    cx=-L*.55;mirror=Matrix44.scale(1,-1,1)
    n0=len(block);ch_t,nut_t=_channel(block,cx,cav-clr,cav-clr-cd,v,bolt_to=-60);_transform_new(block,n0,mirror)
    ch_t=(ch_t[0],-ch_t[1]);nut_t=(nut_t[0],-nut_t[1])
    n0=len(block);_channel(block,cx,cav-clr,cav-clr-cd,v,bolt_to=-60);_transform_new(block,n0,mirror @ swap if hasattr(mirror,'__matmul__') else Matrix44.chain(mirror,swap))
    if ins:
        for a,b in ((-L,cx-cw/2-4),(cx+cw/2+4,-1)):
            for band in ([(a,-1),(b,-1),(b,-1-ins),(a,-1-ins)],sw([(a,-1),(b,-1),(b,-1-ins),(a,-1-ins)])):
                block.add_lwpolyline(band,close=True,dxfattribs={'layer':'GR-SECTION-INSULATION'});_fill(block,band,'GR-SECTION-INSULATION',51)
    # verified dimensions
    _dim(block,(-L+30,-T),(-L+30,-cav),(-L-25,0),90,k=K)
    _dim(block,(-L+30,-cav),(-L+30,0),(-L-25,0),90,k=K)
    _dim(block,(-T,-L+30),(-cav,-L+30),(0,-L-25),k=K)
    _dim(block,(cx-cw/2,-(cav-clr-cd)),(cx+cw/2,-(cav-clr-cd)),(0,60),k=K)
    labels=[((-L*.6,120),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT')),
            ((-L*.85,-1),'WATERPROOFING: '+d.get('specs',{}).get('waterproofing','RFI')),
            (ch_t,f"U-CHANNEL {cw:g} x {cd:g} x {v['channel_gauge_mm']:g}"),
            (nut_t,'SPRING NUT + BOLT - DESIGN PENDING'),
            ((-L*.3,-cav-t/2),f"STONE CLADDING {t:g} MM")]
    if ins:labels.append(((-L*.9,-1-ins/2),f"ROCKWOOL {ins:g} MM"))
    corner=(-(cav+3*T)/4,-(cav+3*T)/4)   # on the mitre near the stone face, clear of the channel leader
    if d['corner_joint']=='BUTT_JOINT':
        j=v['joint_mm']
        gap=((-(T+cav)/2,-T-j/2) if d['running_leg']=='THIS_WALL' else (-T-j/2,-(T+cav)/2))
        a,b=((-T,-T-j),(-T,-T)) if d['running_leg']=='THIS_WALL' else ((-T-j,-T),(-T,-T))
        _dim(block,a,b,(-T-60,0),90,k=K) if d['running_leg']=='THIS_WALL' else _dim(block,a,b,(0,-T-60),k=K)
        corner=gap
        labels.append((gap,'SEALANT: '+d['specs']['sealant']))
    ys=[p[1] for p,_ in labels];top,bottom=max(ys)+60,min(ys)-20
    step=(top-bottom)/max(len(labels)-1,1);lx=-L-90
    _stack(block,list(sorted(labels,key=lambda l:(-l[0][1],l[0][0]))),lx,top,step,height=LABEL_H*K,right=True)
    _label(block,corner,'CORNER JOINT: '+corner_joint_text(d),(-T-40,-L-140),height=LABEL_H*K,right=True)
    _title_bubble(block,d,K)


def draw_typical(block,d):
    """Typical plain-wall section. Drawn as a plan (horizontal section): substrate face y=0,
    stone in front (y<0), panels along x. The vertical section is the same build-up turned
    upright, with the fixing at each panel bottom (support) and top (restraint)."""
    from ezdxf.math import Matrix44
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];ins=v.get('insulation_mm');bk=d.get('bracket')
    if not bk:clr=v['channel_clearance_mm'];cw=v['channel_width_mm'];cd=v['channel_depth_mm']
    vert=d['side']=='TYPICAL_VERTICAL';T=cav+t
    j=v['horizontal_joint_mm'] if vert else v['vertical_joint_mm']
    S=v['stone_size_mm'];nb=max(120,S*.3,1.6*v.get('bracket_leg_mm',0)+20);K=2.0 if vert else 1.6;k=2.2 if vert else 1.8   # nb: neighbour panels shown cropped
    x0,x1=-j-nb,S+j+nb
    n_start=len(block)
    sub=[(x0-40,0),(x1+40,0),(x1+40,150),(x0-40,150)]
    block.add_lwpolyline(sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'});_fill(block,sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',4)
    block.add_line((x0-40,-1),(x1+40,-1),dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    for a,b in ((x0,-j),(0,S),(S+j,x1)):
        st=[(a,-T),(b,-T),(b,-cav),(a,-cav)]
        block.add_lwpolyline(st,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,st,'GR-SECTION-STONE',30)
    for x in (x0,x1):block.add_line((x,-T-10),(x,-cav+10),dxfattribs={'layer':'GR-SECTION-BREAK'})
    targets={};cuts=[]
    if bk:
        th,leg=v['bracket_thickness_mm'],v['bracket_leg_mm']
        yo=-cav if bk=='L' else -(cav-v['bracket_clearance_mm'])   # where the stone fixing leaves the bracket
    if bk and vert:
        # one bracket at each horizontal joint: support below the stone, restraint above it,
        # substrate flange bolted to the wall; the stone fixing runs from the bracket into the joint
        for name,xc,sgn in (('support',-j/2,-1),('restraint',S+j/2,1)):
            pts,arm,bolt,fl=_bracket_profile(bk,xc,sgn,v,yo)
            block.add_lwpolyline(pts,close=True,dxfattribs={'layer':'GR-SECTION-BRACKET'});_fill(block,pts,'GR-SECTION-BRACKET',1)
            block.add_line((bolt,-th),(bolt,60),dxfattribs={'layer':'GR-SECTION-FIXING'})
            xs=[p[0] for p in pts];cuts.append((min(xs)-4,max(xs)+4))
            targets[name+'_br']=arm
            if name=='support':targets['bolt']=(bolt,30);targets['leg']=fl
            if name=='restraint':targets['flange']=xc
        edge='groove_width_mm' in v
        if edge:
            gw,gd,at,eng=v['groove_width_mm'],v['groove_depth_mm'],v['anchor_thickness_mm'],v['anchor_engagement_mm']
            yc=-cav-t/2;edge_t={}
            for name,(xl,xr) in (('support',(-j,0)),('restraint',(S,S+j))):
                for a,b in ((xl-gd,xl),(xr,xr+gd)):
                    g=[(a,yc-gw/2),(b,yc-gw/2),(b,yc+gw/2),(a,yc+gw/2)]
                    block.add_lwpolyline(g,close=True,dxfattribs={'layer':'GR-SECTION-ADHESIVE'});_fill(block,g,'GR-SECTION-ADHESIVE',2)
                xm=(xl+xr)/2
                blade=[(xl-eng,yc-at/2),(xr+eng,yc-at/2),(xr+eng,yc+at/2),(xm+at/2,yc+at/2),
                       (xm+at/2,yo),(xm-at/2,yo),(xm-at/2,yc+at/2),(xl-eng,yc+at/2)]
                block.add_lwpolyline(blade,close=True,dxfattribs={'layer':'GR-SECTION-ANCHOR'});_fill(block,blade,'GR-SECTION-ANCHOR',1)
                edge_t[name]=(xr+eng*.6,yc)
            targets['groove']=(S+j+gd*.5,yc+gw/2);targets.update(edge_t)
        else:
            for xc in (-j/2,S+j/2):block.add_line((xc,yo),(xc,-cav-t*.5),dxfattribs={'layer':'GR-SECTION-FIXING'})
            targets['stone_fix']=(S+j/2,-cav-t*.3)
    elif bk:
        # plan at a horizontal joint: the brackets at the verified offset from each panel edge
        off=v['bracket_edge_offset_mm'];bw=v['bracket_width_mm']
        for n,cx in enumerate((off,S-off)):
            pts=[(cx-bw/2,0),(cx+bw/2,0),(cx+bw/2,yo),(cx-bw/2,yo)]
            block.add_lwpolyline(pts,close=True,dxfattribs={'layer':'GR-SECTION-BRACKET'});_fill(block,pts,'GR-SECTION-BRACKET',1)
            block.add_line((cx,0),(cx,80),dxfattribs={'layer':'GR-SECTION-FIXING'})
            cuts.append((cx-bw/2-4,cx+bw/2+4))
            if n==0:targets['bracket']=(cx+bw/2,yo/2);targets['bolt']=(cx,40)
    elif vert:
        # channel seen from the side: continuous along the height, open towards the stone
        yo,yw=-(cav-clr),-(cav-clr-cd)
        for y in (yo,yw):block.add_line((x0,y),(x1,y),dxfattribs={'layer':'GR-SECTION-CHANNEL'})
        block.add_line((x0,yw+v['channel_gauge_mm']),(x1,yw+v['channel_gauge_mm']),dxfattribs={'layer':'GR-SECTION-CHANNEL'})
        targets['channel']=(S*.5,(yo+yw)/2)
        edge='groove_width_mm' in v
        if edge:
            # groove in each stone edge at both joints, filled with adhesive; one anchor blade per
            # joint holds the stone below and the stone above (positions = the joints themselves)
            gw,gd,at,eng=v['groove_width_mm'],v['groove_depth_mm'],v['anchor_thickness_mm'],v['anchor_engagement_mm']
            yc=-cav-t/2;edge_t={}
            for name,(xl,xr) in (('support',(-j,0)),('restraint',(S,S+j))):
                for a,b in ((xl-gd,xl),(xr,xr+gd)):
                    g=[(a,yc-gw/2),(b,yc-gw/2),(b,yc+gw/2),(a,yc+gw/2)]
                    block.add_lwpolyline(g,close=True,dxfattribs={'layer':'GR-SECTION-ADHESIVE'});_fill(block,g,'GR-SECTION-ADHESIVE',2)
                blade=[(xl-eng,yc-at/2),(xr+eng,yc-at/2),(xr+eng,yc+at/2),((xl+xr)/2+at/2,yc+at/2),
                       ((xl+xr)/2+at/2,yo),((xl+xr)/2-at/2,yo),((xl+xr)/2-at/2,yc+at/2),(xl-eng,yc+at/2)]
                block.add_lwpolyline(blade,close=True,dxfattribs={'layer':'GR-SECTION-ANCHOR'});_fill(block,blade,'GR-SECTION-ANCHOR',1)
                edge_t[name]=(xr+eng*.6,yc)
            targets['groove']=(S+j+gd*.5,yc+gw/2)
        for name,xf in (((('support',-j/2),('restraint',S+j/2))) if edge else (('support',S*.12),('restraint',S*.88))):   # symbolic positions, not dimensioned
            nut=[(xf-cw/4,yo),(xf+cw/4,yo),(xf+cw/4,yo-12),(xf-cw/4,yo-12)]
            block.add_lwpolyline(nut,close=True,dxfattribs={'layer':'GR-SECTION-FIXING'})
            if not edge:block.add_line((xf,yo-12),(xf,-cav-t*.5),dxfattribs={'layer':'GR-SECTION-FIXING'})
            block.add_line((xf,yw),(xf,60),dxfattribs={'layer':'GR-SECTION-FIXING'})
            targets[name]=edge_t[name] if edge else (xf,yo-6)
    else:
        mirror=Matrix44.scale(1,-1,1);off=v['channel_edge_offset_mm']
        for n,cx in enumerate((off,S-off)):
            n0=len(block);ch,nut=_channel(block,cx,cav-clr,cav-clr-cd,v,bolt_to=-60);_transform_new(block,n0,mirror)
            if n==0:targets['channel']=(ch[0],-ch[1]);targets['nut']=(nut[0],-nut[1])
    if ins:
        if not vert and not bk:cuts=[(off-cw/2-4,off+cw/2+4),(S-off-cw/2-4,S-off+cw/2+4)]
        cuts=sorted(cuts)
        pts=[x0];[pts.extend(c) for c in cuts];pts.append(x1)
        for a,b in zip(pts[::2],pts[1::2]):
            band=[(a,-1),(b,-1),(b,-1-ins),(a,-1-ins)]
            block.add_lwpolyline(band,close=True,dxfattribs={'layer':'GR-SECTION-INSULATION'});_fill(block,band,'GR-SECTION-INSULATION',51)
    dims=[((0,-T),(S,-T),(0,-T-90)),((-j,-T),(0,-T),(0,-T-50)),
          ((x1-30,-T),(x1-30,-cav),(x1+130,0),90),((x1-30,-cav),(x1-30,0),(x1+70,0),90)]
    if not vert:dims.append(((0,-T),(v['bracket_edge_offset_mm' if bk else 'channel_edge_offset_mm'],-T),(0,-T-50)))
    if vert and bk:
        a,b=targets['leg']
        dims+=[((a,0),(b,0),(0,190)),((a,0),(a,-th),(a-30,0),90)]
        if bk=='Z':xf=targets['flange'];dims.append(((xf,-cav),(xf,yo),(S-60,0),90))
    if vert and 'groove_width_mm' in v:
        yc=-cav-t/2;gw=v['groove_width_mm']
        dims+=[((v['groove_depth_mm'],yc-gw/2),(v['groove_depth_mm'],yc+gw/2),(S*.25,0),90),
               ((0,yc+gw/2),(v['groove_depth_mm'],yc+gw/2),(0,-cav+40)),
               ((S+j,yc-v['anchor_thickness_mm']/2),(S+j+v['anchor_engagement_mm'],yc-v['anchor_thickness_mm']/2),(0,-T-40))]
    labels=[((S*.3,75),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT')),
            ((S*.42,-1),'WATERPROOFING: '+d.get('specs',{}).get('waterproofing','RFI')),
            ((S*.65,-cav-t/2),f"STONE CLADDING {t:g} MM"),
            ((-j/2,-cav-t/2),f"{'HORIZONTAL' if vert else 'VERTICAL'} JOINT {j:g} MM")]
    if bk:
        name=f"{bk} BRACKET {leg:g} x {th:g}"
        if vert:
            labels+=[(targets['support_br'],name+' - SUPPORT - DESIGN PENDING'),(targets['restraint_br'],name+' - RESTRAINT - DESIGN PENDING'),
                     (targets['bolt'],'ANCHOR BOLT TO SUBSTRATE - DESIGN PENDING')]
            if 'groove_width_mm' in v:
                at,eng=v['anchor_thickness_mm'],v['anchor_engagement_mm']
                labels+=[(targets['support'],f"ANCHOR {at:g} MM, {eng:g} MM INTO EACH STONE - SUPPORT"),
                         (targets['restraint'],f"ANCHOR {at:g} MM, {eng:g} MM INTO EACH STONE - RESTRAINT"),
                         (targets['groove'],f"GROOVE {v['groove_width_mm']:g} x {v['groove_depth_mm']:g} MM, FILLED: {d['specs']['adhesive']}")]
            else:labels.append((targets['stone_fix'],'STONE FIXING AT JOINT - EDGE AND GROOVE DESIGN PENDING'))
        else:
            labels+=[(targets['bracket'],f"{name}, {v['bracket_width_mm']:g} WIDE - DESIGN PENDING"),
                     (targets['bolt'],'ANCHOR BOLT TO SUBSTRATE - DESIGN PENDING')]
    elif vert:
        labels+=[(targets['channel'],f"U-CHANNEL {cw:g} x {cd:g} x {v['channel_gauge_mm']:g} (CONTINUOUS)"),
                 (targets['support'],'FIXING AT PANEL BOTTOM: SUPPORT - DESIGN PENDING'),
                 (targets['restraint'],'FIXING AT PANEL TOP: RESTRAINT - DESIGN PENDING')]
        if 'groove_width_mm' in v:
            at,eng=v['anchor_thickness_mm'],v['anchor_engagement_mm']
            labels[-2]=(targets['support'],f"ANCHOR {at:g} MM, {eng:g} MM INTO EACH STONE - SUPPORT - DESIGN PENDING")
            labels[-1]=(targets['restraint'],f"ANCHOR {at:g} MM, {eng:g} MM INTO EACH STONE - RESTRAINT - DESIGN PENDING")
            labels.append((targets['groove'],f"GROOVE {v['groove_width_mm']:g} x {v['groove_depth_mm']:g} MM, FILLED: {d['specs']['adhesive']}"))
    else:
        labels+=[(targets['channel'],f"U-CHANNEL {cw:g} x {cd:g} x {v['channel_gauge_mm']:g}"),
                 (targets['nut'],'SPRING NUT + BOLT - DESIGN PENDING')]
    if ins:labels.append(((S*.2,-1-ins/2),f"ROCKWOOL {ins:g} MM"))
    if vert:
        # turn the plan upright: x (along the wall) becomes height, y (depth) becomes x
        rot=Matrix44.z_rotate(math.pi/2)
        _transform_new(block,n_start,rot)
        R=lambda p:(-p[1],p[0])
        for p1,p2,base,*ang in dims:
            if ang:_dim(block,R(p1),R(p2),R(base),0,k=k)
            else:_dim(block,R(p1),R(p2),R(base),90,k=k)
        labels=[(R(p),txt) for p,txt in labels]
        ys=[p[1] for p,_ in labels];top,bottom=max(ys)+40,min(ys)-40
        step=(top-bottom)/max(len(labels)-1,1);lx=T+260
        _stack(block,list(sorted(labels,key=lambda l:(-l[0][1],-l[0][0]))),lx,top,step,height=LABEL_H*K)
    else:
        for p1,p2,base,*ang in dims:_dim(block,p1,p2,base,*ang,k=k)
        # labels stacked on the right, ordered by target height then x, so leaders do not cross
        labels.sort(key=lambda l:(-l[0][1],-l[0][0]))
        top,bottom=150,-T-160;step=(top-bottom)/max(len(labels)-1,1);lx=x1+260
        _stack(block,list(labels),lx,top,step,height=LABEL_H*K)
        if bk:block.add_text('SECTION AT A HORIZONTAL JOINT (BRACKET LEVEL)',height=LABEL_H*K,
                             dxfattribs={'layer':'GR-SECTION-LABEL','insert':(x0-40,-T-160-LABEL_H*K*2)})
    _title_bubble(block,d,K)


def _bracket_profile(bk,xc,sgn,v,yo):
    """Bracket outline in plan coords (x along the wall, y=0 substrate face, y<0 towards the stone).
    The arm crossing the cavity sits at the joint centre xc; the substrate flange runs to sgn*x.
    L: arm to the stone back. Z: web, then an outer flange at yo centred on the joint.
    Returns the outline, a label target on the arm, the substrate bolt x and the flange x range."""
    th,leg=v['bracket_thickness_mm'],v['bracket_leg_mm']
    if bk=='L':
        pts=[(xc-th/2,0),(xc-th/2+leg,0),(xc-th/2+leg,-th),(xc+th/2,-th),(xc+th/2,yo),(xc-th/2,yo)]
        arm=(xc,yo*.55);bolt=xc-th/2+leg*.6;fl=(xc-th/2,xc-th/2+leg)
    else:
        a=xc+leg/2
        pts=[(a-th,0),(a-th+leg,0),(a-th+leg,-th),(a,-th),(a,yo),(xc-leg/2,yo),(xc-leg/2,yo+th),(a-th,yo+th)]
        arm=(a-th/2,yo*.55);bolt=a-th+leg*.5;fl=(a-th,a-th+leg)
    f=lambda x:xc+sgn*(x-xc)
    return [(f(x),y) for x,y in pts],(f(arm[0]),arm[1]),f(bolt),tuple(sorted(map(f,fl)))


def draw_movement_joint(block,d):
    """Plan through a vertical movement joint (a horizontal joint is the same, turned upright):
    substrate face y=0, stones in front with the joint centred on x=0, sealant at the face,
    backer rod behind it, one channel each side and none across the joint."""
    from ezdxf.math import Matrix44
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];clr=v['channel_clearance_mm']
    cw=v['channel_width_mm'];cd=v['channel_depth_mm'];ins=v.get('insulation_mm')
    j=v['joint_mm'];rod=v['backer_rod_mm'];sd=v['sealant_depth_mm'];T=cav+t
    vert=d['joint_orientation']=='VERTICAL';W=max(170,cw*4.2);K=1.6 if vert else 2.0;k=1.6
    n_start=len(block)
    sub=[(-W-40,0),(W+40,0),(W+40,150),(-W-40,150)]
    block.add_lwpolyline(sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'});_fill(block,sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',4)
    block.add_line((-W-40,-1),(W+40,-1),dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    for a,b in ((-W,-j/2),(j/2,W)):
        st=[(a,-T),(b,-T),(b,-cav),(a,-cav)]
        block.add_lwpolyline(st,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,st,'GR-SECTION-STONE',30)
    for x in (-W,W):block.add_line((x,-T-10),(x,-cav+10),dxfattribs={'layer':'GR-SECTION-BREAK'})
    seal=[(-j/2,-T),(j/2,-T),(j/2,-T+sd),(-j/2,-T+sd)]
    block.add_lwpolyline(seal,close=True,dxfattribs={'layer':'GR-SECTION-SEALANT'});_fill(block,seal,'GR-SECTION-SEALANT',6)
    rc=(0,-T+sd+rod/2)
    block.add_circle(rc,rod/2,dxfattribs={'layer':'GR-SECTION-SEALANT'})   # compressed into the joint
    mirror=Matrix44.scale(1,-1,1);targets=[]
    for cx in (-W*.6,W*.6):
        n0=len(block);ch,nut=_channel(block,cx,cav-clr,cav-clr-cd,v,bolt_to=-60);_transform_new(block,n0,mirror)
        targets.append(((ch[0],-ch[1]),(nut[0],-nut[1])))
    if ins:
        pts=[-W-40,-W*.6-cw/2-4,-W*.6+cw/2+4,W*.6-cw/2-4,W*.6+cw/2+4,W+40]
        for a,b in zip(pts[::2],pts[1::2]):
            band=[(a,-1),(b,-1),(b,-1-ins),(a,-1-ins)]
            block.add_lwpolyline(band,close=True,dxfattribs={'layer':'GR-SECTION-INSULATION'});_fill(block,band,'GR-SECTION-INSULATION',51)
    dims=[((-j/2,-T),(j/2,-T),(0,-T-60)),((j/2+2,-T),(j/2+2,-T+sd),(W*.25,0),90),
          ((W-30,-T),(W-30,-cav),(W+130,0),90),((W-30,-cav),(W-30,0),(W+70,0),90)]
    labels=[((-W*.3,75),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT')),
            ((-W*.85,-1),'WATERPROOFING: '+d['specs']['waterproofing']),
            (targets[1][0],f"U-CHANNEL {cw:g} x {cd:g} x {v['channel_gauge_mm']:g}"),
            (targets[1][1],'SPRING NUT + BOLT - DESIGN PENDING'),
            ((0,-cav+5),'NO CHANNEL OR FIXING BRIDGES THE JOINT'),
            (rc,f"BACKER ROD {rod:g} MM"),
            ((0,-T+sd/2),'SEALANT: '+d['specs']['sealant']),
            ((W*.5,-cav-t/2),f"STONE CLADDING {t:g} MM")]
    if ins:labels.append(((-W*.2,-1-ins/2),f"ROCKWOOL {ins:g} MM"))
    if not vert:
        _transform_new(block,n_start,Matrix44.z_rotate(math.pi/2))
        R=lambda p:(-p[1],p[0])
        for p1,p2,base,*ang in dims:_dim(block,R(p1),R(p2),R(base),0 if ang else 90,k=k)
        labels=[(R(p),txt) for p,txt in labels];lx=T+260
    else:
        for p1,p2,base,*ang in dims:_dim(block,p1,p2,base,*ang,k=k)
        lx=W+260
    labels.sort(key=lambda l:(-l[0][1],-l[0][0]))
    ys=[p[1] for p,_ in labels];top,bottom=max(ys)+40,min(ys)-60
    step=(top-bottom)/max(len(labels)-1,1)
    _stack(block,list(labels),lx,top,step,height=LABEL_H*K)
    _title_bubble(block,d,K)


def draw_edge_fixing(block,d):
    """Enlarged vertical section through one horizontal joint: lower and upper stone with their
    grooves filled with adhesive, the anchor blade engaging both, its arm across the cavity to
    the channel. Drawn as a plan (x = height) and turned upright, like the typical section."""
    from ezdxf.math import Matrix44
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];j=v['horizontal_joint_mm'];T=cav+t;bk=d.get('bracket')
    gw,gd,at,eng=v['groove_width_mm'],v['groove_depth_mm'],v['anchor_thickness_mm'],v['anchor_engagement_mm']
    E=max(4*gd,70);K=1.0;k=0.9;yc=-cav-t/2
    if bk:th=v['bracket_thickness_mm'];yo=-cav if bk=='L' else -(cav-v['bracket_clearance_mm'])
    else:clr=v['channel_clearance_mm'];cd=v['channel_depth_mm'];g=v['channel_gauge_mm'];yo,yw=-(cav-clr),-(cav-clr-cd)
    n0=len(block)
    sub=[(-j-E,0),(E,0),(E,60),(-j-E,60)]
    block.add_lwpolyline(sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'});_fill(block,sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',2)
    block.add_line((-j-E,-1),(E,-1),dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    for a,b in ((-j-E,-j),(0,E)):
        st=[(a,-T),(b,-T),(b,-cav),(a,-cav)]
        block.add_lwpolyline(st,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,st,'GR-SECTION-STONE',30)
    for x in (-j-E,E):block.add_line((x,-T-5),(x,-cav+5),dxfattribs={'layer':'GR-SECTION-BREAK'})
    for a,b in ((-j-gd,-j),(0,gd)):
        gr=[(a,yc-gw/2),(b,yc-gw/2),(b,yc+gw/2),(a,yc+gw/2)]
        block.add_lwpolyline(gr,close=True,dxfattribs={'layer':'GR-SECTION-ADHESIVE'});_fill(block,gr,'GR-SECTION-ADHESIVE',2)
    xm=-j/2
    blade=[(-j-eng,yc-at/2),(eng,yc-at/2),(eng,yc+at/2),(xm+at/2,yc+at/2),(xm+at/2,yo),(xm-at/2,yo),(xm-at/2,yc+at/2),(-j-eng,yc+at/2)]
    block.add_lwpolyline(blade,close=True,dxfattribs={'layer':'GR-SECTION-ANCHOR'});_fill(block,blade,'GR-SECTION-ANCHOR',1)
    if bk=='L':
        br=[(xm-th/2,0),(xm+th/2,0),(xm+th/2,yo),(xm-th/2,yo)]          # arm ends at the stone back
    elif bk=='Z':
        h=min(v['bracket_leg_mm']/2,E)
        br=[(xm-h,yo),(xm+h,yo),(xm+h,yo+th),(xm-h,yo+th)]                # outer flange, centred on the joint
    if bk:
        block.add_lwpolyline(br,close=True,dxfattribs={'layer':'GR-SECTION-BRACKET'});_fill(block,br,'GR-SECTION-BRACKET',1)
    else:
        for y in (yo,yw,yw+g):block.add_line((-j-E,y),(E,y),dxfattribs={'layer':'GR-SECTION-CHANNEL'})
        nut=[(xm-6,yo),(xm+6,yo),(xm+6,yo+4),(xm-6,yo+4)]
        block.add_lwpolyline(nut,close=True,dxfattribs={'layer':'GR-SECTION-FIXING'})
    _transform_new(block,n0,Matrix44.z_rotate(math.pi/2))
    R=lambda p:(-p[1],p[0])
    dims=[((gd,yc-gw/2),(gd,yc+gw/2),(E*.6,0),90),((0,yc+gw/2),(gd,yc+gw/2),(0,-cav+12)),
          ((0,yc-at/2),(eng,yc-at/2),(0,-T-14)),((-j,-T),(0,-T),(0,-T-26)),
          ((E-6,yc-at/2),(E-6,yc+at/2),(E+10,0),90),((-j-E+4,-T),(-j-E+4,-cav),(-j-E-20,0),90)]
    for p1,p2,base,*ang in dims:_dim(block,R(p1),R(p2),R(base),0 if ang else 90,k=k)
    spec=d['specs']
    labels=[((E*.5,-cav-t*.3),f"STONE CLADDING {t:g} MM (UPPER)"),
            ((gd*.5,yc+gw/2),f"GROOVE {gw:g} x {gd:g} MM - GROOVE CUTTER, NOT ANGLE GRINDER"),
            ((gd*.7,yc),'FILLED: '+spec['adhesive']),
            ((eng*.5,yc+at/4),f"ANCHOR {at:g} MM, {eng:g} MM INTO EACH STONE - DESIGN PENDING"),
            ((xm,(yc+yo)/2),'ANCHOR ARM ACROSS THE JOINT TO THE '+('BRACKET' if bk else 'CHANNEL')),
            ((xm,yo*.5),f"{bk} BRACKET {v['bracket_leg_mm']:g} x {th:g} - DESIGN PENDING") if bk=='L' else
            ((xm+min(v['bracket_leg_mm']/2,E)*.6,yo+th/2),f"{bk} BRACKET OUTER FLANGE - DESIGN PENDING") if bk else
            ((-E*.3,yo-1),'SPRING NUT + BOLT IN U-CHANNEL - DESIGN PENDING'),
            ((-j/2,-T+2),f"HORIZONTAL JOINT {j:g} MM"),
            ((-j-E*.5,-cav-t*.3),'STONE CLADDING (LOWER)')]
    labels=[(R(p),txt) for p,txt in labels]
    labels.sort(key=lambda l:(-l[0][1],-l[0][0]))   # ties: the target nearer the text takes the upper slot
    ys=[p[1] for p,_ in labels];top,bottom=max(ys)+15,min(ys)-15
    step=(top-bottom)/max(len(labels)-1,1);lx=T+60
    _stack(block,list(labels),lx,top,step,height=LABEL_H*K*0.45)
    _title_bubble(block,d,0.45)


def draw_fire_stop(block,d):
    """Vertical section at a slab edge, drawn as a plan (x = height, slab top on x=0) and turned
    upright: slab edge and substrate, waterproofing, rockwool fire stop across the cavity on its
    closure sheet, fire sealant at the stone back, continuous channel passing through."""
    from ezdxf.math import Matrix44
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];clr=v['channel_clearance_mm']
    cd=v['channel_depth_mm'];g=v['channel_gauge_mm'];T=cav+t
    D=v['slab_depth_mm'];fd=v['firestop_depth_mm'];ct=v['closure_thickness_mm'];sp=d['specs']
    lo,hi=-D-220,220;K=1.8;k=1.6;yo,yw=-(cav-clr),-(cav-clr-cd)
    n0=len(block)
    for a,b in ((lo,-D),(0,hi)):   # wall above and below the slab edge
        wall_sub=[(a,0),(b,0),(b,150),(a,150)]
        block.add_lwpolyline(wall_sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'});_fill(block,wall_sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',4)
    slab=[(-D,0),(0,0),(0,420),(-D,420)]
    block.add_lwpolyline(slab,close=True,dxfattribs={'layer':'GR-SECTION-SLAB'});_fill(block,slab,'GR-SECTION-SLAB',8,'AR-CONC',.3)
    block.add_line((lo,-1),(hi,-1),dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    st=[(lo,-T),(hi,-T),(hi,-cav),(lo,-cav)]
    block.add_lwpolyline(st,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,st,'GR-SECTION-STONE',30)
    for x in (lo,hi):block.add_line((x,-T-10),(x,-cav+10),dxfattribs={'layer':'GR-SECTION-BREAK'})
    fire=[(-fd,-cav),(0,-cav),(0,-1),(-fd,-1)]
    block.add_lwpolyline(fire,close=True,dxfattribs={'layer':'GR-SECTION-FIRESTOP'});_fill(block,fire,'GR-SECTION-FIRESTOP',51)
    clo=[(-fd-ct,-cav),(-fd,-cav),(-fd,-1),(-fd-ct,-1)]
    block.add_lwpolyline(clo,close=True,dxfattribs={'layer':'GR-SECTION-CLOSURE'});_fill(block,clo,'GR-SECTION-CLOSURE',1)
    block.add_line((-fd-ct-12,-1),(-fd-ct,-1),dxfattribs={'layer':'GR-SECTION-FIXING'})
    block.add_line((-fd-ct-6,-1),(-fd-ct-6,60),dxfattribs={'layer':'GR-SECTION-FIXING'})
    seal=[(-fd-ct,-cav),(0,-cav),(0,-cav+4),(-fd-ct,-cav+4)]
    block.add_lwpolyline(seal,close=True,dxfattribs={'layer':'GR-SECTION-SEALANT'})
    for y in (yo,yw,yw+g):block.add_line((lo,y),(hi,y),dxfattribs={'layer':'GR-SECTION-CHANNEL'})
    _transform_new(block,n0,Matrix44.z_rotate(math.pi/2))
    R=lambda p:(-p[1],p[0])
    dims=[((-D,300),(0,300),(0,520),'v'),((-fd,-cav),(0,-cav),(0,-cav-60),'v'),
          ((-fd-ct,-cav*.5),(-fd,-cav*.5),(0,-cav-30),'v'),
          ((hi-20,-T),(hi-20,-cav),(hi+60,0),'h'),((hi-20,-cav),(hi-20,0),(hi+30,0),'h')]
    for p1,p2,base,o in dims:_dim(block,R(p1),R(p2),R(base),90 if o=='v' else 0,k=k)
    labels=[((hi*.5,-cav-t/2),f"STONE CLADDING {t:g} MM"),
            ((hi*.6,(yo+yw)/2),'U-CHANNEL PASSES THROUGH - SEAL AROUND IT'),
            ((-fd*.5,-cav*.5),'FIRE STOP: '+sp['firestop']),
            ((-fd*.5,-cav+2),'FIRE SEALANT: '+sp['sealant']),
            ((-fd-ct/2,-cav*.3),f"CLOSURE {ct:g} MM: "+sp['closure']),
            ((-D*.5,200),'SLAB EDGE'),
            ((lo*.8,-1),'WATERPROOFING: '+sp['waterproofing']),
            ((lo*.9,75),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT'))]
    labels=[(R(p),txt) for p,txt in labels];labels.sort(key=lambda l:(-l[0][1],-l[0][0]))
    ys=[p[1] for p,_ in labels];top,bottom=max(ys)+30,min(ys)-30
    step=(top-bottom)/max(len(labels)-1,1);lx=T+200
    _stack(block,list(labels),lx,top,step,height=LABEL_H*K)
    block.add_text(f"SLAB LEVEL +{v['level_mm']:g}",height=LABEL_H*K,dxfattribs={'layer':'GR-SECTION-LABEL','insert':(-560,6)})
    _title_bubble(block,d,K)


def draw_junction(block,d):
    """Plan through a vertical junction (a horizontal one is turned upright): stone on one side
    with its channel, the adjacent system by others on the other at its face offset, sealant and
    backer rod between the two faces, nothing crossing the joint."""
    from ezdxf.math import Matrix44
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];clr=v['channel_clearance_mm']
    cw=v['channel_width_mm'];cd=v['channel_depth_mm'];T=cav+t
    j=v['joint_mm'];rod=v['backer_rod_mm'];sd=v['sealant_depth_mm'];of=v['adjacent_face_offset_mm'];at=v['adjacent_thickness_mm']
    vert=d['joint_orientation']=='VERTICAL';W=max(170,cw*4.2);K=1.6 if vert else 2.0;k=1.6
    n_start=len(block)
    sub=[(-W-40,0),(W+40,0),(W+40,150),(-W-40,150)]
    block.add_lwpolyline(sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'});_fill(block,sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',4)
    block.add_line((-W-40,-1),(W+40,-1),dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    st=[(-W,-T),(-j/2,-T),(-j/2,-cav),(-W,-cav)]
    block.add_lwpolyline(st,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,st,'GR-SECTION-STONE',30)
    adj=[(j/2,-T+of),(W,-T+of),(W,-T+of+at),(j/2,-T+of+at)]
    block.add_lwpolyline(adj,close=True,dxfattribs={'layer':'GR-SECTION-FRAME'});_fill(block,adj,'GR-SECTION-FRAME',3,'ANSI37',1.5)
    for x in (-W,W):block.add_line((x,-T-10),(x,-cav+10),dxfattribs={'layer':'GR-SECTION-BREAK'})
    a,_=_junction_bond(v,t)
    seal=[(-j/2,a),(j/2,a),(j/2,a+sd),(-j/2,a+sd)]
    block.add_lwpolyline(seal,close=True,dxfattribs={'layer':'GR-SECTION-SEALANT'});_fill(block,seal,'GR-SECTION-SEALANT',6)
    rc=(0,a+sd+rod/2);block.add_circle(rc,rod/2,dxfattribs={'layer':'GR-SECTION-SEALANT'})
    n0=len(block);ch,nut=_channel(block,-W*.6,cav-clr,cav-clr-cd,v,bolt_to=-60);_transform_new(block,n0,Matrix44.scale(1,-1,1))
    ch=(ch[0],-ch[1]);nut=(nut[0],-nut[1])
    dims=[((-j/2,-T),(j/2,-T),(0,-T-60)),((-j/2-2,a),(-j/2-2,a+sd),(-W*.3,0),90),
          ((W-20,-T),(W-20,-T+of),(W+60,0),90),
          ((-W+20,-T),(-W+20,-cav),(-W-60,0),90),((-W+20,-cav),(-W+20,0),(-W-30,0),90)]
    labels=[((-W*.3,75),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT')),
            ((W*.85,-1),'WATERPROOFING: '+d['specs']['waterproofing']),
            (ch,f"U-CHANNEL {cw:g} x {cd:g} x {v['channel_gauge_mm']:g} (STONE SIDE ONLY)"),
            (nut,'SPRING NUT + BOLT - DESIGN PENDING'),
            ((W*.6,-T+of+at*.6),f"{d['adjacent_kind']}: {d['specs']['adjacent']} - OWN SUPPORT"),
            ((0,a+sd+rod),'EITHER PANEL REPLACEABLE WITHOUT REMOVING THE OTHER'),
            (rc,f"BACKER ROD {rod:g} MM"),
            ((0,a+sd/2),'SEALANT: '+d['specs']['sealant']),
            ((-W*.5,-cav-t/2),f"STONE CLADDING {t:g} MM")]
    flip=d['stone_side']=='AFTER'
    if flip:_transform_new(block,n_start,Matrix44.scale(-1,1,1))
    F=(lambda p:(-p[0],p[1])) if flip else (lambda p:p)
    dims=[(F(p1),F(p2),F(b),*an) for p1,p2,b,*an in dims];labels=[(F(p),x) for p,x in labels]
    if not vert:
        _transform_new(block,n_start,Matrix44.z_rotate(math.pi/2))
        R=lambda p:(-p[1],p[0])
        for p1,p2,base,*ang in dims:_dim(block,R(p1),R(p2),R(base),0 if ang else 90,k=k)
        labels=[(R(p),txt) for p,txt in labels];lx=T+260
    else:
        for p1,p2,base,*ang in dims:_dim(block,p1,p2,base,*ang,k=k)
        lx=W+300
    labels.sort(key=lambda l:(-l[0][1],-l[0][0]))
    ys=[p[1] for p,_ in labels];top,bottom=max(ys)+40,min(ys)-60
    step=(top-bottom)/max(len(labels)-1,1)
    _stack(block,list(labels),lx,top,step,height=LABEL_H*K)
    _title_bubble(block,d,K)


def draw_base(block,d):
    """Vertical section at the wall base. Stone outer face on x=0, substrate face on x=sx,
    finished ground on y=0. Shown heights above the first course are graphic only."""
    import math
    from ezdxf.math import Matrix44
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];clr=v['channel_clearance_mm']
    g0=v['ground_clearance_mm'];leg=v['start_angle_leg_mm'];at=v['start_angle_thickness_mm']
    mh=v.get('mortar_backfill_mm');term=v.get('insulation_termination_mm');ins=v.get('insulation_mm')
    sx=t+cav;H=g0+max(360,(mh or 0)+120,(term or 0)+120);K=1.5
    # ground and substrate
    block.add_line((-160,0),(sx+220,0),dxfattribs={'layer':'GR-SECTION-GROUND'})
    earth=[(-160,0),(sx,0),(sx,-60),(-160,-60)]
    _fill(block,earth,'GR-SECTION-GROUND',8,'EARTH',2)
    sub=[(sx,-80),(sx+200,-80),(sx+200,H),(sx,H)]
    block.add_lwpolyline(sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'});_fill(block,sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',4)
    if mh:
        mortar=[(t,g0),(sx,g0),(sx,g0+mh),(t,g0+mh)]
        block.add_lwpolyline(mortar,close=True,dxfattribs={'layer':'GR-SECTION-MORTAR'});_fill(block,mortar,'GR-SECTION-MORTAR',9)
    block.add_line((sx-1,-60),(sx-1,H),dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    # first course stone
    st=[(0,g0),(t,g0),(t,H),(0,H)]
    block.add_lwpolyline(st,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,st,'GR-SECTION-STONE',30)
    block.add_line((-10,H),(t+10,H),dxfattribs={'layer':'GR-SECTION-BREAK'})
    # load-bearing start angle under the stone, bracket across the cavity to the substrate
    ang=[(t+at-leg,g0-at),(t+at,g0-at),(t+at,g0-at+leg),(t,g0-at+leg),(t,g0),(t+at-leg,g0)]
    block.add_lwpolyline(ang,close=True,dxfattribs={'layer':'GR-SECTION-SUPPORT'});_fill(block,ang,'GR-SECTION-SUPPORT',6)
    ay=g0-at+leg*.4
    arm=[(t+at,ay),(sx-1,ay),(sx-1,ay+2*at),(t+at,ay+2*at)]
    block.add_lwpolyline(arm,close=True,dxfattribs={'layer':'GR-SECTION-SUPPORT'})
    block.add_line((sx,ay+at),(sx+70,ay+at),dxfattribs={'layer':'GR-SECTION-FIXING'})
    # restraint U-channel higher up (drawn in the wall's plan frame, turned into the section)
    n0=len(block);cy=g0+(mh or 0)+(H-g0-(mh or 0))*.55
    ch_t,nut_t=_channel(block,cy,cav-clr,cav-clr-v['channel_depth_mm'],v)
    tr=Matrix44.chain(Matrix44.z_rotate(math.pi/2),Matrix44.translate(sx,0,0))
    for e in list(block)[n0:]:
        pat=(e.dxf.pattern_name,e.dxf.pattern_scale,e.dxf.color) if e.dxftype()=='HATCH' and e.pattern else None
        e.transform(tr)
        if pat:e.set_pattern_fill(pat[0],color=pat[2],scale=pat[1])
    rot=lambda p:(sx-p[1],p[0])
    if ins and term is not None:  # rockwool from its confirmed termination level, cut round the channel
        cw=v['channel_width_mm']
        for a,b in ((term,cy-cw/2-4),(cy+cw/2+4,H)):
            if b-a>1:
                band=[(sx-1-ins,a),(sx-1,a),(sx-1,b),(sx-1-ins,b)]
                block.add_lwpolyline(band,close=True,dxfattribs={'layer':'GR-SECTION-INSULATION'});_fill(block,band,'GR-SECTION-INSULATION',51)
    # verified dimensions
    _dim(block,(-30,0),(-30,g0),(-70,0),90)
    _dim(block,(0,H-40),(t,H-40),(0,H+30))
    _dim(block,(t,H-40),(sx,H-40),(0,H+30))
    if mh:_dim(block,(t+5,g0),(t+5,g0+mh),(-110,0),90)
    if term is not None:_dim(block,(sx+200,0),(sx+200,term),(sx+240,0),90)
    # labels on the right, ordered by height
    labels=[((t/2,H-80),f"STONE CLADDING {t:g} MM"),
            ((t+at-leg/2,g0-at/2),f"START ANGLE L{leg:g} x {leg:g} x {at:g} - LOAD-BEARING"),
            (((t+sx)/2,ay+at),'SUPPORT BRACKET + ANCHOR - DESIGN PENDING'),
            (rot(ch_t),f"U-CHANNEL {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g} - RESTRAINT"),
            (rot(nut_t),'SPRING NUT + BOLT - DESIGN PENDING'),
            ((sx+100,H*.75),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT')),
            ((sx-1,H*.9),'WATERPROOFING: '+d.get('specs',{}).get('waterproofing','RFI')),
            ((sx+150,0),'FINISHED GROUND LEVEL')]
    if mh:labels.append(((t+cav/3,g0+mh/2),f"MORTAR BACKFILL {mh:g} MM"))
    if ins and term is not None:labels.append(((sx-1-ins/2,(term+H)/2),f"ROCKWOOL {ins:g} MM - TERMINATES +{term:g}"))
    ys=[p[1] for p,_ in labels];top,bottom=max(ys)+40,min(ys)-40
    step=(top-bottom)/max(len(labels)-1,1);lx=sx+200+70
    _stack(block,list(sorted(labels,key=lambda l:-l[0][1])),lx,top,step,height=LABEL_H*K)
    _title_bubble(block,d,K)


def draw_section(block,d):
    """Shop-drawing section in the style of the client reference (Preliminary Details p.8).
    Every DIMENSION comes from verified project data (d['values']). Graphic extents (how much
    wall and substrate is shown, label positions) are display only and never dimensioned.
    Anchors/bolts are shown symbolically and labelled DESIGN PENDING."""
    v=d['values'];t=d['stone_thickness_mm'];depth=v['return_depth_mm'];j=v['joint_mm']
    span=max(180,v['channel_width_mm']*3) # graphic cropped extent, intentionally not dimensioned
    sill=d['side'] in ('SILL','THRESHOLD');sgn=-1 if sill else 1
    sx=t+v['cavity_mm'];sub_w=200
    dims=[]
    mirror=d['side']=='JAMB_RIGHT'  # a right jamb is the left jamb's mirror image
    # --- stone face + return (filled, like the reference's orange stone)
    face=[(0,0),(t,0),(t,sgn*span),(0,sgn*span)]
    block.add_lwpolyline(face,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,face,'GR-SECTION-STONE',30)
    if sill:
        fall=v['sill_fall_mm']
        ret=[(0,0),(depth,fall),(depth,t+fall),(0,t)]
        fy=t+fall*v['frame_offset_mm']/depth+j
        dims.append(((0,t),(depth,t+fall),(0,t+fall+v['frame_width_mm']+45)))
        sub=[(sx,-15),(sx+sub_w,-15),(sx+sub_w,-span),(sx,-span)]
    else:
        ret=[(t,0),(depth,0),(depth,t),(t,t)];fy=-j-v['frame_width_mm']
        dims.append(((0,0),(depth,0),(0,-j-v['frame_width_mm']-25)))
        sub=[(sx,t+15),(sx+sub_w,t+15),(sx+sub_w,span),(sx,span)]
    block.add_lwpolyline(ret,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,ret,'GR-SECTION-STONE',30)
    # --- substrate (hatched, graphic extent) and waterproofing on its face
    block.add_lwpolyline(sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'})
    _fill(block,sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',4)
    block.add_line((sx,sgn*40),(sx,sgn*(span+15)),dxfattribs={'layer':'GR-SECTION-SUBSTRATE'})
    block.add_line((sx-1,sgn*40),(sx-1,sgn*(span+15)),dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    # --- frame by others + sealant joint
    fx=v['frame_offset_mm']
    frame=[(fx,fy),(fx+v['frame_depth_mm'],fy),(fx+v['frame_depth_mm'],fy+v['frame_width_mm']),(fx,fy+v['frame_width_mm'])]
    block.add_lwpolyline(frame,close=True,dxfattribs={'layer':'GR-SECTION-FRAME'})
    _fill(block,frame,'GR-SECTION-FRAME',3,'ANSI37',1.5)
    edge=t+v['sill_fall_mm']*fx/depth if sill else 0
    frame_edge=fy if sill else fy+v['frame_width_mm']
    dims.append(((fx,edge),(fx,frame_edge),(-20,edge),90))
    block.add_line((fx,edge),(fx,frame_edge),dxfattribs={'layer':'GR-SECTION-SEALANT'})
    block.add_circle((fx+3,(edge+frame_edge)/2),max(1.5,abs(frame_edge-edge)/2.5),dxfattribs={'layer':'GR-SECTION-SEALANT'})
    # --- U-channel (exact profile from data) + spring nut and bolt (symbolic, design pending)
    cx=t+v['channel_clearance_mm'];cy=sgn*span*.55
    cw=v['channel_width_mm'];cd=v['channel_depth_mm'];g=v['channel_gauge_mm']
    pts=[(cx,cy-cw/2),(cx+cd,cy-cw/2),(cx+cd,cy+cw/2),(cx,cy+cw/2),
         (cx,cy+cw/2-g),(cx+cd-g,cy+cw/2-g),(cx+cd-g,cy-cw/2+g),(cx,cy-cw/2+g)]
    block.add_lwpolyline(pts,close=True,dxfattribs={'layer':'GR-SECTION-CHANNEL'});_fill(block,pts,'GR-SECTION-CHANNEL',1)
    nut=[(cx+g+1,cy-cw/4),(cx+g+1+cd/5,cy-cw/4),(cx+g+1+cd/5,cy+cw/4),(cx+g+1,cy+cw/4)]
    block.add_lwpolyline(nut,close=True,dxfattribs={'layer':'GR-SECTION-FIXING'})
    block.add_line((cx+g+1+cd/5,cy),(sx+60,cy),dxfattribs={'layer':'GR-SECTION-FIXING'})
    # --- optional confirmed rockwool, between the channels, against the substrate
    ins=v.get('insulation_mm')
    if ins:
        lo,hi=sorted((sub[0][1],sgn*span))
        for a,b in ((lo,min(cy,cy)-cw/2-4),(cy+cw/2+4,hi)) if not sill else ((lo,cy-cw/2-4),(cy+cw/2+4,hi)):
            if b-a>5:
                band=[(sx-1-ins,a),(sx-1,a),(sx-1,b),(sx-1-ins,b)]
                block.add_lwpolyline(band,close=True,dxfattribs={'layer':'GR-SECTION-INSULATION'})
                _fill(block,band,'GR-SECTION-INSULATION',51)
    # --- existing verified dimensions
    block.add_line((0,sgn*span),(t,sgn*span),dxfattribs={'layer':'GR-SECTION-BREAK'})
    dims.append(((0,sgn*span),(t,sgn*span),(0,sgn*(span+20))))
    dims.append(((t,sgn*(span+10)),(sx,sgn*(span+10)),(0,sgn*(span+40))))
    dims.append(((cx,cy-cw/2),(cx+cd,cy-cw/2),(0,cy-cw/2-15)))
    if mirror:
        from ezdxf.math import Matrix44
        flip=Matrix44.scale(-1,1,1)
        for e in list(block):
            pat=(e.dxf.pattern_name,e.dxf.pattern_scale,e.dxf.color) if e.dxftype()=='HATCH' and e.pattern else None
            e.transform(flip)
            if pat:e.set_pattern_fill(pat[0],color=pat[2],scale=pat[1])  # transform stretches pattern spacing
    mx=(lambda p:(-p[0],p[1])) if mirror else (lambda p:p)
    for p1,p2,base,*ang in dims:
        _dim(block,mx(p1),mx(p2),mx(base),*ang)
    # --- labels with leaders (text on the right of the substrate, top to bottom)
    kind=d.get('opening_kind','OPENING')
    specs=d.get('specs',{})
    labels=[((sx+sub_w*.6,sgn*span*.8),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT')),
            ((sx-1,sgn*span*.7),'WATERPROOFING: '+specs.get('waterproofing','RFI')),
            ((cx+cd*.7,cy+cw/2),f"U-CHANNEL {cw:g} x {cd:g} x {g:g}"),
            ((cx+g+3,cy),'SPRING NUT + BOLT - DESIGN PENDING'),
            ((t/2,sgn*span*.85),f"STONE CLADDING {t:g} MM"),
            ((fx+v['frame_depth_mm']/2,fy+v['frame_width_mm']/2),f"{kind} FRAME BY OTHERS"),
            ((fx,(edge+frame_edge)/2),'SEALANT: '+specs.get('sealant','RFI'))]
    if ins:labels.insert(2,((sx-1-ins/2,sgn*span*.9),f"ROCKWOOL {ins:g} MM"))
    # Leaders must not cross: give the label slots, top to bottom, to the targets in the same
    # order (highest target gets the top slot), spread over the drawing's own height.
    ys=[p[1] for p,_ in labels]+[sgn*span,fy,fy+v['frame_width_mm']]
    top,bottom=max(ys)+20,min(ys)-20
    step=(top-bottom)/max(len(labels)-1,1)
    lx=-(sx+sub_w+60) if mirror else sx+sub_w+60
    for n,(target,text) in enumerate(sorted(labels,key=lambda l:-l[0][1])):
        _label(block,mx(target),text,(lx,top-n*step),right=mirror)
    _title_bubble(block,d)
    block.add_text('SECTION EXTENT CROPPED',height=LABEL_H,dxfattribs={'layer':'GR-SECTION-NOTE','insert':(0,sgn*(span+60))})


def _aligned_dim(space,p1,p2,distance,k=1.0):
    space.add_aligned_dim(p1=p1,p2=p2,distance=distance,text=_dim_text(math.dist(p1,p2)),
        override={'dimtxt':11*k,'dimasz':3*k,'dimexo':1,'dimexe':2,'dimdec':1,'dimtad':1},
        dxfattribs={'layer':'GR-SECTION-DIM'}).render()


def draw_crown(block,d):
    """Vertical section of the crown band (reference p.8). Finished wall stone face on x=0,
    outwards -x, crown bottom y=0, substrate face x=sx. Wall above/below is graphic only."""
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];clr=v['channel_clearance_mm']
    cw=v['channel_width_mm'];cd=v['channel_depth_mm'];gg=v['channel_gauge_mm'];ins=v.get('insulation_mm')
    g=crown_geometry(v,t);H=g['H'];Pt=g['Pt'];Pb=g['Pb'];s=g['s'];xo=g['x_out']
    sx=t+cav;E=100;K=2.2;bal=d.get('crown_kind')=='BALUSTRADE';specs=d.get('specs',{})
    def stone(pts):
        block.add_lwpolyline(pts,close=True,dxfattribs={'layer':'GR-SECTION-STONE'});_fill(block,pts,'GR-SECTION-STONE',30)
    # substrate (graphic extent) + waterproofing on its face
    sub=[(sx,-E),(sx+200,-E),(sx+200,H+E),(sx,H+E)]
    block.add_lwpolyline(sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'});_fill(block,sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',4)
    block.add_line((sx-1,-E),(sx-1,H+E),dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    # wall stone below; above: wall stone (typical) or the balustrade by others
    stone([(0,-E),(t,-E),(t,0),(0,0)])
    if bal:
        above=[(0,H),(t,H),(t,H+E),(0,H+E)]
        block.add_lwpolyline(above,close=True,dxfattribs={'layer':'GR-SECTION-FRAME'});_fill(block,above,'GR-SECTION-FRAME',3,'ANSI37',1.5)
    else:stone([(0,H),(t,H),(t,H+E),(0,H+E)])
    for y in (-E,H+E):block.add_line((-10,y),(t+10,y),dxfattribs={'layer':'GR-SECTION-BREAK'})
    # top and bottom returns
    stone([(-Pt,H-t),(t,H-t),(t,H),(-Pt,H)])
    stone([(-Pb,0),(t,0),(t,t),(-Pb,t)])
    # sloped face, optionally split (lower piece from the bottom return) with a joint
    A=(xo(H-t),H-t);B=(xo(t),t);L=g['L'];u=((A[0]-B[0])/L,(A[1]-B[1])/L)
    along=lambda q:(B[0]+u[0]*q,B[1]+u[1]*q)
    piece=lambda q0,q1:[along(q0),along(q1),(along(q1)[0]+s,along(q1)[1]),(along(q0)[0]+s,along(q0)[1])]
    split=v.get('face_split_mm');joint=v.get('face_joint_mm')
    upper0=split+joint if split else 0
    if split:stone(piece(0,split))
    up=piece(upper0,L)
    gw=v.get('groove_width_mm')
    if gw:  # groove cut into the outer face, measured down the face from its top
        n=(u[1],-u[0]) if u[1]>0 else (-u[1],u[0])  # unit normal pointing into the stone (+x side)
        if n[0]<0:n=(-n[0],-n[1])
        q1=L-v['groove_offset_mm'];q0=q1-gw;dp=v['groove_depth_mm']
        a,b=along(q0),along(q1)
        notch=[a,(a[0]+n[0]*dp,a[1]+n[1]*dp),(b[0]+n[0]*dp,b[1]+n[1]*dp),b]
        up=[up[0]]+notch+up[1:]
    stone(up)
    # U-channel frame box, clear of the stone by the channel clearance, against the substrate
    yb,yt=t+clr,H-t-clr
    outer=[(xo(yb)+s+clr,yb),(sx-1,yb),(sx-1,yt),(xo(yt)+s+clr,yt)]
    inner=[(xo(yb+cd)+s+clr+cd,yb+cd),(sx-1-cd,yb+cd),(sx-1-cd,yt-cd),(xo(yt-cd)+s+clr+cd,yt-cd)]
    block.add_lwpolyline(outer,close=True,dxfattribs={'layer':'GR-SECTION-CHANNEL'})
    block.add_lwpolyline(inner,close=True,dxfattribs={'layer':'GR-SECTION-CHANNEL'})
    h=block.add_hatch(color=1,dxfattribs={'layer':'GR-SECTION-CHANNEL'})
    h.paths.add_polyline_path(outer,is_closed=True);h.paths.add_polyline_path(inner,is_closed=True)
    # spring nuts + bolts from the frame into the returns and the face (symbolic, design pending)
    nuts=[]
    for fx in (.35,.7):
        for y0,sg in ((yt,1),(yb,-1)):
            x=outer[3][0]+(outer[2][0]-outer[3][0])*fx if sg>0 else outer[0][0]+(outer[1][0]-outer[0][0])*fx
            block.add_lwpolyline([(x-cw/4,y0),(x+cw/4,y0),(x+cw/4,y0+sg*8),(x-cw/4,y0+sg*8)],close=True,dxfattribs={'layer':'GR-SECTION-FIXING'})
            block.add_line((x,y0),(x,y0+sg*(clr+t*.6)),dxfattribs={'layer':'GR-SECTION-FIXING'});nuts.append((x,y0+sg*4))
    # L angles + fix bolts into the substrate
    angles=[]
    for y0 in (yb+cd+40,yt-cd-40):
        la=[(sx-1-cd-30,y0),(sx-1-cd,y0),(sx-1-cd,y0+30),(sx-1-cd-3,y0+30),(sx-1-cd-3,y0+3),(sx-1-cd-30,y0+3)]
        block.add_lwpolyline(la,close=True,dxfattribs={'layer':'GR-SECTION-SUPPORT'})
        block.add_line((sx-1-cd,y0+15),(sx+70,y0+15),dxfattribs={'layer':'GR-SECTION-FIXING'});angles.append((sx-1-cd-15,y0+1.5))
    led_t=None
    if split and specs.get('led'):
        q=split+joint/2;p=along(q);led_t=(p[0]+s*.6,p[1])
        block.add_circle(led_t,max(2,min(joint,s)/3),dxfattribs={'layer':'GR-SECTION-FIXING'})
    if ins:  # confirmed rockwool on the substrate above and below the crown
        for a,b in ((-E,0),(H,H+E)):
            band=[(sx-1-ins,a),(sx-1,a),(sx-1,b),(sx-1-ins,b)]
            block.add_lwpolyline(band,close=True,dxfattribs={'layer':'GR-SECTION-INSULATION'});_fill(block,band,'GR-SECTION-INSULATION',51)
    # verified dimensions only (text enlarged: this drawing is shrunk more on the sheet)
    k=2.0
    _dim(block,(-Pt,0),(-Pt,H),(-Pt-60,0),90,k=k)
    _dim(block,(-Pt,H),(0,H),(0,H+E+50),k=k)
    _dim(block,(-Pb,0),(0,0),(0,-E-50),k=k)
    _dim(block,(0,H+E-20),(t,H+E-20),(0,H+E+50),k=k)
    _dim(block,(t,H+E-20),(sx,H+E-20),(0,H+E+50),k=k)
    _aligned_dim(block,A,B,-90,k=k)
    if split:
        _aligned_dim(block,B,along(split),30,k=k)
        _aligned_dim(block,along(split),along(upper0),30,k=k)
    if gw:_aligned_dim(block,along(q0),along(q1),-30,k=k)
    # labels: stone-side items on the left, substrate-side items on the right; each side ordered
    # by height so leaders do not cross
    left=[(((outer[2][0]+outer[3][0])/2,yt-cd/2),f"U-CHANNEL FRAME {cw:g} x {cd:g} x {gg:g}"),
          (nuts[0],'SPRING NUT + BOLT - DESIGN PENDING'),
          ((-Pt*.5,H-t/2),f"STONE CLADDING {t:g} MM")]
    right=[((sx+100,H*.5),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT')),
           ((sx-1,H+E*.6),'WATERPROOFING: '+specs.get('waterproofing','RFI')),
           (angles[0],'L ANGLE + FIX BOLT - DESIGN PENDING')]
    if bal:right.append(((t/2,H+E*.5),specs['balustrade']))
    if led_t:left.append((led_t,'LED: '+specs['led']))
    if gw:left.append((along((q0+q1)/2),f"GROOVE {gw:g} x {v['groove_depth_mm']:g} MM"))
    if ins:right.append(((sx-1-ins/2,-E*.5),f"ROCKWOOL {ins:g} MM"))
    for group,lx,rt in ((left,-Pt-200,True),(right,sx+260,False)):
        ys=[p[1] for p,_ in group];top,bottom=max(ys)+60,min(ys)-60
        step=(top-bottom)/max(len(group)-1,1)
        _stack(block,list(sorted(group,key=lambda l:-l[0][1])),lx,top,step,height=LABEL_H*K,right=rt)
    _title_bubble(block,d,K)


PER_SHEET=2
CHAR_W=1.05  # AutoCAD txt/Standard font: measured ~1.0 x height per character (ezdxf estimates narrower)


def _plot_extents(block):
    """Block extents with TEXT widths budgeted for AutoCAD's font, so labels never leave the cell."""
    from ezdxf import bbox
    from ezdxf.math import BoundingBox
    ext=BoundingBox()
    other=[e for e in block if e.dxftype()!='TEXT']
    if other:
        b=bbox.extents(other)
        if b.has_data:ext.extend([b.extmin,b.extmax])
    for t in block.query('TEXT'):
        w=len(t.dxf.text)*t.dxf.height*CHAR_W
        p=t.dxf.align_point if t.dxf.halign else t.dxf.insert
        x0=p.x-w if t.dxf.halign==2 else p.x
        ext.extend([(x0,p.y),(x0+w,p.y+t.dxf.height)])
    return ext


def _fixing_line(d):
    v=d['values']
    if d.get('bracket'):return f"{d['bracket']} bracket: {v['bracket_leg_mm']:g} x {v['bracket_thickness_mm']:g}, {v['bracket_width_mm']:g} wide"
    return f"U: {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g}"


def annotate_package(doc, package):
    from ezdxf import bbox
    colors={'STONE':7,'FRAME':3,'CHANNEL':1,'SUBSTRATE':8,'WATERPROOF':4,'DIM':2,'BREAK':8,'NOTE':7,'RFI':6,'LINK':5,'SEALANT':6,
            'LEADER':5,'LABEL':5,'TITLE':7,'FIXING':1,'INSULATION':51,'MORTAR':9,'SUPPORT':6,'GROUND':8,
            'ADHESIVE':2,'ANCHOR':1,'BRACKET':1,'FIRESTOP':51,'CLOSURE':1,'SLAB':8}
    for name,color in colors.items():
        layer='GR-SECTION-'+name
        if layer not in doc.layers:doc.layers.add(layer,color=color)
    m=doc.modelspace();sheet=None
    for i,d in enumerate(package['details']):
        if i%PER_SHEET==0:
            sheet=doc.layouts.new(f'DT-{i//PER_SHEET+1:03d}');sheet.page_setup(size=(420,297),margins=(10,10,10,10))
            sheet.add_text('STONE CLADDING INTERFACES / COORDINATION DRAFT',height=4,dxfattribs={'insert':(0,272),'layer':'GR-SECTION-NOTE'})
            sheet.add_text('HDG STEEL / NO SECONDARY FRAME / NOT FOR CONSTRUCTION',height=2.5,dxfattribs={'insert':(0,266),'layer':'GR-SECTION-RFI'})
            sheet.add_text('Black: stone | Red: U-channel / bracket | Green: frame envelope | Cyan: waterproofing | Magenta: sealant/RFI',height=2,dxfattribs={'insert':(0,261)})
        d['sheet']=sheet.name;d['view']=i%PER_SHEET+1
        # one detail per full-width band, so labels stay readable when plotted.
        # Layout origin = printable-area corner in AutoCAD (A3 with 10 mm margins -> 400 x 277).
        x=0;y=130-(i%PER_SHEET)*129;W=400;H=125
        _rect(sheet,x,y,W,H,'GR-SECTION-NOTE')
        title=f"{d['view']} | {d['side']} | {d['opening_id']}"
        sheet.add_mtext(title,dxfattribs={'insert':(x+4,y+H-4),'width':290,'char_height':3})
        sheet.add_text(d['id'],height=2,dxfattribs={'insert':(x+4,y+H-11)})
        if d['missing']:
            sheet.add_mtext('RFI - GEOMETRY WITHHELD\\P'+', '.join(d['missing']),dxfattribs={'insert':(x+5,y+H-22),'width':380,'char_height':2.5,'layer':'GR-SECTION-RFI'})
        else:
            block=doc.blocks.new(d['id']);{'WALL_CORNER':draw_corner,'WALL_BASE':draw_base,'WALL_CROWN':draw_crown,'TYPICAL_VERTICAL':draw_typical,'TYPICAL_HORIZONTAL':draw_typical,'MOVEMENT_JOINT':draw_movement_joint,'EDGE_FIXING':draw_edge_fixing,'FIRE_STOP':draw_fire_stop,'SYSTEM_JUNCTION':draw_junction}.get(d['side'],draw_section)(block,d)
            bounds=_plot_extents(block);width=bounds.size.x;height=bounds.size.y;scale=min(290/width,98/height)
            sheet.add_blockref(block.name,(x+4-bounds.extmin.x*scale,y+13-bounds.extmin.y*scale),dxfattribs={'xscale':scale,'yscale':scale})
            m.add_blockref(block.name,((i%4)*1500,-4000-(i//4)*1500))
            v=d['values']
            if d['side']=='WALL_BASE':
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Cavity: {v['cavity_mm']:g} mm",f"Ground clearance: {v['ground_clearance_mm']:g} mm",f"Start angle: L{v['start_angle_leg_mm']:g} x {v['start_angle_leg_mm']:g} x {v['start_angle_thickness_mm']:g}",f"U: {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g}"]
                if 'mortar_backfill_mm' in v:summary.append(f"Mortar backfill: {v['mortar_backfill_mm']:g} mm")
                if 'insulation_termination_mm' in v:summary.append(f"Insulation from: +{v['insulation_termination_mm']:g} mm")
            elif d['side']=='WALL_CROWN':
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Crown height: {v['crown_height_mm']:g} mm",f"Projection top / bottom: {v['top_projection_mm']:g} / {v['bottom_projection_mm']:g} mm",f"Cavity: {v['cavity_mm']:g} mm",f"U frame: {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g}"]
                if 'face_split_mm' in v:summary.append(f"Face split: {v['face_split_mm']:g} + joint {v['face_joint_mm']:g} mm")
                if 'groove_width_mm' in v:summary.append(f"Groove: {v['groove_width_mm']:g} x {v['groove_depth_mm']:g} mm")
            elif d['side']=='SYSTEM_JUNCTION':
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Joint: {v['joint_mm']:g} mm",f"Sealant depth: {v['sealant_depth_mm']:g} mm",f"Backer rod: {v['backer_rod_mm']:g} mm",f"{d['adjacent_kind'].title()} face offset: {v['adjacent_face_offset_mm']:g} mm",f"Cavity: {v['cavity_mm']:g} mm"]
            elif d['side']=='FIRE_STOP':
                summary=[f"Slab level: +{v['level_mm']:g} mm",f"Slab edge depth: {v['slab_depth_mm']:g} mm",f"Fire stop depth: {v['firestop_depth_mm']:g} mm",f"Closure: {v['closure_thickness_mm']:g} mm",f"Cavity: {v['cavity_mm']:g} mm",f"Stone: {d['stone_thickness_mm']:g} mm"]
            elif d['side']=='EDGE_FIXING':
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Joint: {v['horizontal_joint_mm']:g} mm",f"Groove: {v['groove_width_mm']:g} x {v['groove_depth_mm']:g} mm",f"Anchor: {v['anchor_thickness_mm']:g} mm",f"Engagement: {v['anchor_engagement_mm']:g} mm each stone",'Adhesive: '+d['specs']['adhesive'][:28]]
            elif d['side'].startswith('TYPICAL_'):
                jf='horizontal_joint_mm' if d['side']=='TYPICAL_VERTICAL' else 'vertical_joint_mm'
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Panel module: {v['module_mm']:g} mm",f"Stone size: {v['stone_size_mm']:g} mm",f"Joint: {v[jf]:g} mm",f"Cavity: {v['cavity_mm']:g} mm",_fixing_line(d)]
                if 'channel_edge_offset_mm' in v:summary.append(f"Channel from panel edge: {v['channel_edge_offset_mm']:g} mm")
                if 'bracket_edge_offset_mm' in v:summary.append(f"Bracket from panel edge: {v['bracket_edge_offset_mm']:g} mm")
                if 'bracket_clearance_mm' in v:summary.append(f"Z flange to stone back: {v['bracket_clearance_mm']:g} mm")
                if 'groove_width_mm' in v:summary+= [f"Groove: {v['groove_width_mm']:g} x {v['groove_depth_mm']:g} mm",f"Anchor: {v['anchor_thickness_mm']:g} mm, {v['anchor_engagement_mm']:g} mm in"]
            elif d['side']=='MOVEMENT_JOINT':
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Movement joint: {v['joint_mm']:g} mm {d['joint_orientation'].lower()}",f"At: {v['position_mm']:g} mm from wall {'left' if d['joint_orientation']=='VERTICAL' else 'bottom'}",f"Sealant depth: {v['sealant_depth_mm']:g} mm",f"Backer rod: {v['backer_rod_mm']:g} mm",f"Cavity: {v['cavity_mm']:g} mm"]
            elif d['side']=='WALL_CORNER':
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Cavity: {v['cavity_mm']:g} mm",f"U: {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g}",f"Corner: {d['corner_kind']} {d['corner_position']}",'Joint: '+corner_joint_text(d)]
            else:
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Joint: {v['joint_mm']:g} mm",f"Return: {v['return_depth_mm']:g} mm",f"Frame offset: {v['frame_offset_mm']:g} mm",f"Frame: {v['frame_depth_mm']:g} x {v['frame_width_mm']:g}",f"Cavity: {v['cavity_mm']:g} mm",f"U: {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g}"]
                if 'sill_fall_mm' in v:summary.append(f"Fall: {v['sill_fall_mm']:g} mm outward")
                if 'threshold_level_mm' in v:summary.append(f"Threshold level: {v['threshold_level_mm']:g} mm")
            if v.get('insulation_mm'):summary.append(f"Rockwool: {v['insulation_mm']:g} mm")
            for n,line in enumerate(summary):sheet.add_text(line,height=2.5,dxfattribs={'insert':(x+300,y+H-20-n*7)})
            sheet.add_text('DISPLAY NTS / BLOCK 1:1 mm',height=2,dxfattribs={'insert':(x+300,y+11)})
        foot='Fixing connections / edge machining: design pending' if 'EDGE_AND_GROOVE_DESIGN_PENDING' in d['holds'] else 'Fixing connections / anchor capacity: design pending'
        sheet.add_text(foot,height=2,dxfattribs={'insert':(x+300,y+5),'layer':'GR-SECTION-RFI'})
        px,py=d['point_mm'];side=d['side'];dx=-150 if side=='JAMB_LEFT' or d.get('corner_position')=='LEFT' else 150
        dy=100 if side in ('HEAD','WALL_CROWN') else (-140 if side in ('SILL','THRESHOLD','BASE','WALL_BASE') else 80)
        layer='GR-SECTION-RFI' if d['missing'] else 'GR-SECTION-LINK'
        m.add_line((px,py),(px+dx,py+dy),dxfattribs={'layer':layer})
        m.add_text(f"{d['sheet']}/{d['view']}",height=25,dxfattribs={'insert':(px+dx,py+dy),'layer':layer})
    # Referenced face panel list shares the exact panel IDs and dimensions drawn by the engine.
    for start in range(0,len(package['panels']),25):
        lay=doc.layouts.new(f'CL-{start//25+1:03d}');lay.page_setup(size=(420,297),margins=(10,10,10,10))
        lay.add_text('FACE PANEL SCHEDULE - DRAFT / NOT FOR CUTTING',height=4,dxfattribs={'insert':(10,274),'layer':'GR-SECTION-RFI'})
        lay.add_text('ID | WALL | WIDTH x HEIGHT x THICKNESS mm | QTY | AREA m2',height=3,dxfattribs={'insert':(10,261)})
        for n,row in enumerate(package['panels'][start:start+25]):
            # IDs/materials are available verbatim in JSON; bound long CAD labels to cell width.
            label=f"{row['panel_id']} | {row['wall_id']} | {row['width_mm']:.3f} x {row['height_mm']:.3f} x {row['thickness_mm']:g} | 1 | {row['area_m2']:.6f}"
            lay.add_mtext(label,dxfattribs={'insert':(10,250-n*8),'width':385,'char_height':2.4})
        lay.add_text('Face panels only. Returns / copings / grooves / waste excluded.',height=2.5,dxfattribs={'insert':(10,29)})
        lay.add_text('Saw compensation and separate horizontal/vertical joints require review.',height=2.5,dxfattribs={'insert':(10,19),'layer':'GR-SECTION-RFI'})
