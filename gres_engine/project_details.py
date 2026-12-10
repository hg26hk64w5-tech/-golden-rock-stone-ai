"""Source-bound U-channel coordination sections and panel schedule (draft only).

Full-size blocks contain only verified section geometry. Display extents are graphic,
not manufacturing dimensions. Anchors, pins and load design remain explicit holds.
"""
import hashlib
from coordination import _usable, _plain

GEOMETRY_FIELDS=('joint_mm','frame_offset_mm','frame_depth_mm','frame_width_mm','return_depth_mm')
FIXING_FIELDS=('cavity_mm','channel_width_mm','channel_depth_mm','channel_gauge_mm','channel_clearance_mm')
# Optional, drawn only when confirmed: rockwool between the channels, against the substrate.
OPTIONAL_FIXING_FIELDS=('insulation_mm',)


def compile_package(raw, pkg):
    details=[];rows=[];cursor=0;schedule=[]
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
        import wall_details
        details+=wall_details.compile_wall(raw,wall,fix,cursor)
        comps,comp_missing=_fixing_components(fix)
        if comps:
            key=tuple(comps['value'])
            g=next((x for x in schedule if tuple(x['components'])==key and x['source']==comps['source']),None)
            if g:g['walls'].append(wall['id'])
            else:schedule.append(dict(components=list(key),source=comps['source'],walls=[wall['id']]))
        for d in details:  # position on the wall's own elevation, for the callout bubbles on SD sheets
            if d['wall_id']==wall['id'] and 'elevation' not in d:
                d['elevation']=wall['elevation']
                if d.get('point_mm') is not None:d['wall_point_mm']=(d['point_mm'][0]-cursor,d['point_mm'][1])
                if comp_missing:
                    d['missing']=sorted(set(d['missing']+comp_missing));d['status']='RFI_REQUIRED'
                elif comps:  # approved fixing components (verified project data) replace the design hold
                    d['fixing_approved']=True;d['sources']['installation.fixing_components']=comps['source']
                    d['holds']=[h for h in d['holds'] if h!='FIXING_CONNECTION_DESIGN_PENDING']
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
        fixing_schedule=schedule,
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


TB_A3=(300,1,400,37)  # A3 title block: bottom right of the printable area, 10 rows x 3.6 mm


def _a3_title_block(lay,package,title,scale):
    """Compact title block on A3 sheets (ISO 7200 fields + client, location, project no.).
    Values come from package['sheet_info']; anything unknown prints as '-' (checked / approved
    stay '-' until a person signs)."""
    from drafting_standards import title_block_fields
    if package.get('sheet_info',{}).get('style')=='DQ':return  # the DQ title strip is drawn for every sheet at the end
    f=dict(title_block_fields(package.get('sheet_info',{}),lay.name,title,scale))
    x0,y0,x1,y1=TB_A3;h=1.8;cw=(x1-x0)/2;rh=4.5
    lay.add_lwpolyline([(x0,y0),(x1,y0),(x1,y1),(x0,y1)],close=True,dxfattribs={'layer':'GR-BORDER'})
    rows=[[f['LEGAL_OWNER'],'PROJECT NO: '+f['PROJECT_NO']],['PROJECT: '+f['PROJECT']],['CLIENT: '+f['CLIENT']],
          ['LOCATION: '+f['LOCATION']],[f['TITLE']],['SHEET NO: '+f['SHEET'],'REV: '+f['REVISION']],['DWG NO: '+f['DRAWING_NUMBER']],
          ['STATUS: '+f['STATUS']],['DATE: '+f['DATE_OF_ISSUE'],'SCALE: '+f['SCALE']]]
    rows.append(['DRAWN: '+f['CREATED_BY'],'CHK: '+f['CHECKED_BY']+'  APP: '+f['APPROVED_BY']])
    rh=(y1-y0)/len(rows)
    for i,cells in enumerate(rows):
        top=y1-i*rh
        if i:lay.add_line((x0,top),(x1,top),dxfattribs={'layer':'GR-BORDER'})
        w=(x1-x0) if len(cells)==1 else cw
        for j,text in enumerate(cells):
            if j:lay.add_line((x0+cw,top),(x0+cw,top-rh),dxfattribs={'layer':'GR-BORDER'})
            n=int((w-2)/(h*1.05))
            text=text if len(text)<=n else text[:n-3]+'...'
            lay.add_text(text,height=h,dxfattribs={'insert':(x0+1+j*cw,top-rh/2-h/2),'layer':'GR-TEXT'})


def annotate_numbering(doc,package):
    """Stone mark under every panel id on the elevations + paginated stone schedule (SN-xx)."""
    if 'GR-PANEL-MARK' not in doc.layers:doc.layers.add('GR-PANEL-MARK',color=3)
    m=doc.modelspace();mark={r['panel_id']:r['mark'] for r in package['panels']}
    for t in list(m.query('TEXT[layer=="GR-PANEL-ID"]')):
        if t.dxf.text in mark:
            p=t.dxf.insert;h=t.dxf.height
            m.add_text(mark[t.dxf.text],height=h*.9,dxfattribs={'layer':'GR-PANEL-MARK','insert':(p.x,p.y-h*1.6)})
    if package.get('sheet_info',{}).get('style')=='DQ' and package.get('parts_schedule'):return  # DQ: SN from parts_schedule
    rows=package['stone_types'];per=22
    from drafting_standards import fmt_length
    cols=[('MARK',0),('MATERIAL',28),('T mm',58),('W x H cm',78),('EDGE WORK',125),('QTY',255),('AREA m2',275),('STATUS',305)]
    for page,start in enumerate(range(0,max(len(rows),1),per),1):
        lay=doc.layouts.new(f'SN-{page:02d}');lay.page_setup(size=(420,297),margins=(10,10,10,10))
        _a3_title_block(lay,package,'STONE NUMBERING SCHEDULE','-')
        lay.add_text('STONE NUMBERING SCHEDULE',height=5,dxfattribs={'insert':(0,268),'layer':'GR-SECTION-NOTE'})
        lay.add_text('NOT FOR ORDERING - SITE SURVEY AND APPROVAL PENDING',height=3.5,dxfattribs={'insert':(0,260),'layer':'GR-SECTION-RFI'})
        lay.add_text('One mark per distinct material, thickness, size and edge work. Marks shown under each panel ID on the elevations.',height=2.5,dxfattribs={'insert':(0,254)})
        y=244
        for name,x in cols:lay.add_text(name,height=2.5,dxfattribs={'insert':(x+1,y)})
        lay.add_line((0,y-2),(400,y-2));y-=9
        for r in rows[start:start+per]:
            vals=[r['mark'],r['material'],f"{r['thickness_mm']:g}",f"{fmt_length(r['width_mm'])} x {fmt_length(r['height_mm'])}",
                  ', '.join(r['edge_work']) or 'FACE ONLY',str(r['quantity']),f"{r['area_m2']:.2f}",'DRAFT']
            for (name,x),val in zip(cols,vals):lay.add_text(val,height=2.5,dxfattribs={'insert':(x+1,y)})
            lay.add_line((0,y-2.5),(400,y-2.5),dxfattribs={'color':8});y-=9
        if start+per>=len(rows):
            lay.add_text(f"TOTAL: {sum(r['quantity'] for r in rows)} panels, {sum(r['area_m2'] for r in rows):.2f} m2 face area (no waste, returns or copings)",height=2.5,dxfattribs={'insert':(0,y-4)})


def _fixing_components(fix):
    """Approved fixing components (verified project data), e.g. from the approved shop drawing:
    installation.fixing_components = {value: [names...], verified: true, source: ...}.
    Returns (datum, []) when usable, (None, [RFI]) when given but not usable, (None, []) if absent."""
    c=fix.get('fixing_components')
    if c is None:return None,[]
    ok=(isinstance(c,dict) and c.get('verified') is True and isinstance(c.get('source'),str) and c['source'].strip()
        and isinstance(c.get('value'),list) and c['value']
        and all(isinstance(x,str) and x.strip() and len(x)<=120 and all(32<=ord(ch)<=126 and ch not in '\\{}' for ch in x) for x in c['value']))
    return (dict(value=[x.strip().upper() for x in c['value']],source=c['source'].strip()),[]) if ok else (None,['installation.fixing_components'])


def _fix_label(d,text):
    return text+(' - SEE FIXING SCHEDULE' if d.get('fixing_approved') else ' - DESIGN PENDING')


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


CORNER_JOINTS={'45_DEGREE_MITRE':'45 DEGREE MITRE','5MM_THEN_45_BIRDS_MOUTH':"5 MM THEN 45 DEGREE BIRD'S MOUTH",
               'BUTT':'BUTT JOINT','QUIRK_MITRE':'QUIRK MITRE'}
CORNER_SIZE_FIELDS=('corner_joint_mm','quirk_mm')  # optional sizes for BUTT / QUIRK_MITRE
BIRDS_MOUTH_NOSE_MM=5  # defined by the approved option name itself (knowledge.corner_options)


def _corner_details(raw,wall,panels,fix,cursor):
    """Wall corner details. Corner type comes from the approved options; stone, cavity, channel and
    rockwool from the wall's verified installation data. Nothing is drawn from a guess."""
    out=[];corners=wall.get('corners',[])
    if not isinstance(corners,list):raise ValueError('corners must be a list')
    for c in corners:
        if not isinstance(c,dict) or c.get('position') not in ('LEFT','RIGHT') or c.get('kind') not in ('EXTERNAL','INTERNAL') or not c.get('id'):
            raise ValueError('Each corner needs id, position LEFT|RIGHT and kind EXTERNAL|INTERNAL')
        missing=[]
        if not _usable('corner_joint',c.get('corner_joint')):missing+=['corner.corner_joint']
        elif c['corner_joint']['value'] not in CORNER_JOINTS:missing+=['CORNER_JOINT_UNSUPPORTED']
        if not _usable('waterproofing',c.get('waterproofing')):missing+=['corner.waterproofing']
        missing+=['installation.'+f for f in FIXING_FIELDS if not _usable(f,fix.get(f))]
        if wall['fixing_system']!='U_CHANNEL':missing+=['SYSTEM_DETAIL_NOT_IMPLEMENTED']
        values={f:d['value'] for f in FIXING_FIELDS if _usable(f,(d:=fix.get(f)))}
        for f in CORNER_SIZE_FIELDS:
            if f in c:
                if _usable(f,c[f]) and c[f]['value']>0:values[f]=c[f]['value']
                else:missing+=['corner.'+f]
        cj=c['corner_joint']['value'] if _usable('corner_joint',c.get('corner_joint')) else None
        if cj in CORNER_JOINTS:
            from wall_details import corner_joint_checks
            missing+=corner_joint_checks('INTERNAL_CORNER' if c['kind']=='INTERNAL' else 'WALL_CORNER',cj,values)
            if cj=='QUIRK_MITRE' and 'quirk_mm' in values and values['quirk_mm']>=wall['stone_thickness_mm']:missing+=['QUIRK_TOO_DEEP']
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
        if joint=='5MM_THEN_45_BIRDS_MOUTH' and wall['stone_thickness_mm']<=BIRDS_MOUTH_NOSE_MM:missing+=['BIRDS_MOUTH_STONE_TOO_THIN']
        token=hashlib.sha256((raw['id']+'\0'+wall['id']+'\0'+c['id']+'\0WALL_CORNER').encode()).hexdigest()[:12].upper()
        edge=0 if c['position']=='LEFT' else wall['width'];tol=wall.get('kerf_mm',0)/2+.01
        adjacent=[p['id'] for p in panels if abs((p['bbox_mm'][0] if c['position']=='LEFT' else p['bbox_mm'][2])-edge)<=tol]
        out.append(dict(id='D-'+token,wall_id=wall['id'],opening_id=c['id'],side='INTERNAL_CORNER' if c['kind']=='INTERNAL' else 'WALL_CORNER',
            corner_kind=c['kind'],corner_position=c['position'],corner_joint=joint,
            missing=sorted(set(missing)),status='RFI_REQUIRED' if missing else 'COORDINATION_DRAFT',
            values=values,stone_thickness_mm=wall['stone_thickness_mm'],point_mm=(cursor+edge,wall['height']/2),
            panel_ids=adjacent,opening_kind='WALL',substrate=wall.get('substrate'),
            specs={'waterproofing':c['waterproofing']['value']} if _usable('waterproofing',c.get('waterproofing')) else {},
            sources={**{'corner.'+f:c[f]['source'] for f in ('corner_joint','waterproofing',*CORNER_SIZE_FIELDS) if _usable(f,c.get(f))},
                     **{'installation.'+f:fix[f]['source'] for f in (*FIXING_FIELDS,*OPTIONAL_FIXING_FIELDS) if _usable(f,fix.get(f))}},
            holds=['FIXING_CONNECTION_DESIGN_PENDING','STRUCTURAL_REVIEW_PENDING','EDGE_AND_GROOVE_DESIGN_PENDING']))
    return out


def _rect(space,x,y,w,h,layer):
    space.add_lwpolyline([(x,y),(x+w,y),(x+w,y+h),(x,y+h)],close=True,dxfattribs={'layer':layer})


# Annotation is sized for the standard scale the detail is printed at (drafting_standards):
# _N is that scale's denominator while a detail block is drawn, so text and dimensions plot
# at standard lettering heights (ISO 3098) whatever the detail's size.
_N=5


def _h(role):
    from drafting_standards import text_height
    return text_height(role,_N)


def _dim(space,p1,p2,base,angle=0):
    from drafting_standards import load
    d=load()['dimensioning']
    space.add_linear_dim(base=base,p1=p1,p2=p2,angle=angle,
        override={'dimtxt':_h('dimension'),'dimasz':d['terminator_size_mm']*_N,'dimexo':d['extension_gap_mm']*_N,
                  'dimexe':d['extension_beyond_mm']*_N,'dimdec':2,'dimzin':8,'dimtad':1,'dimblk':d['terminator'],
                  'dimlfac':d['display_factor_from_mm'],'dimrnd':0.01,'dimdsep':ord('.')},  # model in mm, written in the drawing unit (cm)
        dxfattribs={'layer':'GR-SECTION-DIM'}).render()


def _fill(block,pts,layer,color=None,pattern=None,scale=1.0):
    attribs={'layer':layer}
    h=block.add_hatch(color=color if color is not None else 256,dxfattribs=attribs)
    if pattern:h.set_pattern_fill(pattern,scale=scale,color=color if color is not None else 256)
    h.paths.add_polyline_path(pts,is_closed=True)
    return h


def _label(block,target,text,anchor,height=None,right=False):
    """Leader from the target point to a label anchor; text sits after the elbow.
    right=True: labels on the left of the drawing, text right-aligned to the elbow."""
    from ezdxf.enums import TextEntityAlignment
    height=height or _h('label')
    tx,ty=anchor;k=-1 if right else 1
    block.add_lwpolyline([target,(tx-height*k,ty),(tx,ty)],dxfattribs={'layer':'GR-SECTION-LEADER'})
    block.add_circle(target,.25*_N,dxfattribs={'layer':'GR-SECTION-LEADER'})
    t=block.add_text(text,height=height,dxfattribs={'layer':'GR-SECTION-LABEL'})
    t.set_placement((tx+.25*height*k,ty-height/2),align=TextEntityAlignment.RIGHT if right else TextEntityAlignment.LEFT)


TITLES={'JAMB_LEFT':'SECTION: TYPICAL {k} JAMB DETAIL (LEFT)','JAMB_RIGHT':'SECTION: TYPICAL {k} JAMB DETAIL (RIGHT)',
        'HEAD':'SECTION: TYPICAL {k} HEAD DETAIL','SILL':'SECTION: TYPICAL WINDOW SILL DETAIL',
        'THRESHOLD':'SECTION: TYPICAL DOOR THRESHOLD DETAIL','BASE':'SECTION: TYPICAL BASE DETAIL',
        'WALL_CORNER':'SECTION: TYPICAL WALL CORNER DETAIL','WALL_BASE':'SECTION: TYPICAL WALL BASE DETAIL'}


def section_title(d):
    if d['side'] in TITLES:return TITLES[d['side']].format(k=d.get('opening_kind','OPENING'))
    import drawing_methods as dm  # wall-level details (wall_details): title from the method database
    return dm.load()['detail_types'][d['side']]['title']


def _title_bubble(block,d):
    """Reference style: circle with cross, 'SECTION: ...' and the scale, below the drawing."""
    from ezdxf import bbox
    from drafting_standards import scale_label
    T=_h('detail_title');ext=bbox.extents(block);ty=ext.extmin.y-2.8*T;r=.9*T;x0=ext.extmin.x+.1*T
    block.add_circle((x0+r,ty),r,dxfattribs={'layer':'GR-SECTION-TITLE'})
    block.add_line((x0,ty),(x0+2*r,ty),dxfattribs={'layer':'GR-SECTION-TITLE'})
    block.add_line((x0+r,ty-r),(x0+r,ty+r),dxfattribs={'layer':'GR-SECTION-TITLE'})
    block.add_text(section_title(d),height=T,dxfattribs={'layer':'GR-SECTION-TITLE','insert':(x0+2*r+.55*T,ty+.11*T)})
    block.add_text(scale_label(_N)+' - DIMENSIONS FROM VERIFIED PROJECT DATA ONLY',height=_h('note'),
                   dxfattribs={'layer':'GR-SECTION-TITLE','insert':(x0+2*r+.55*T,ty-.6*T-_h('note'))})


def _channel(block,cx,y_open,y_web,v):
    """U-channel across a horizontal leg: open towards the stone (y_open), web on the substrate side,
    with a spring nut inside and a bolt line into the substrate. Returns label targets."""
    cw=v['channel_width_mm'];g=v['channel_gauge_mm']
    a,b=cx-cw/2,cx+cw/2
    pts=[(a,y_open),(a,y_web),(b,y_web),(b,y_open),(b-g,y_open),(b-g,y_web+g),(a+g,y_web+g),(a+g,y_open)]
    block.add_lwpolyline(pts,close=True,dxfattribs={'layer':'GR-SECTION-CHANNEL'});_fill(block,pts,'GR-SECTION-CHANNEL',1)
    depth=y_open-y_web;ny=y_web+g+1
    nut=[(cx-cw/4,ny),(cx+cw/4,ny),(cx+cw/4,ny+depth/5),(cx-cw/4,ny+depth/5)]
    block.add_lwpolyline(nut,close=True,dxfattribs={'layer':'GR-SECTION-FIXING'})
    block.add_line((cx,ny),(cx,-60),dxfattribs={'layer':'GR-SECTION-FIXING'})
    return (b,(y_open+y_web)/2),(cx,ny+depth/10)


def draw_corner(block,d):
    """Plan section of an EXTERNAL wall corner (reference p.8 'TYPICAL WALL CORNER DETAIL').
    Substrate faces on y=0 (leg A) and x=0 (leg B); the leg B geometry is leg A swapped about
    y=x. Stone, cavity, channel, rockwool from verified data; extents are graphic only."""
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];clr=v['channel_clearance_mm']
    cw=v['channel_width_mm'];cd=v['channel_depth_mm'];ins=v.get('insulation_mm')
    L=max(400,cw*8)
    sw=lambda pts:[(y,x) for x,y in pts]
    # substrate: L-shaped crop of the wall corner (graphic extent, never dimensioned)
    sub=[(-L,0),(0,0),(0,-L),(-200,-L),(-200,-200),(-L,-200)]
    block.add_lwpolyline(sub,close=True,dxfattribs={'layer':'GR-SECTION-SUBSTRATE'})
    _fill(block,sub,'GR-SECTION-SUBSTRATE',8,'ANSI31',4)
    # waterproofing on both substrate faces, continuous round the corner
    block.add_lwpolyline([(-L,1),(1,1),(1,-L)],dxfattribs={'layer':'GR-SECTION-WATERPROOF'})
    # stone legs meeting at the approved corner joint
    T=cav+t
    if d['corner_joint'] in ('5MM_THEN_45_BIRDS_MOUTH','QUIRK_MITRE'):
        n=BIRDS_MOUTH_NOSE_MM if d['corner_joint']=='5MM_THEN_45_BIRDS_MOUTH' else v['quirk_mm']
        A=[(-L,cav),(cav,cav),(T-n,T-n),(T-n,T),(-L,T)]
        B=[(cav,-L),(T,-L),(T,T),(T-n,T),(T-n,T-n),(cav,cav)]
    elif d['corner_joint']=='BUTT':  # leg A runs through and covers the end of leg B
        j=v['corner_joint_mm']
        A=[(-L,cav),(T,cav),(T,T),(-L,T)]
        B=[(cav,-L),(T,-L),(T,cav-j),(cav,cav-j)]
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
    _dim(block,(-L+30,cav),(-L+30,T),(-L-25,0),90)
    _dim(block,(-L+30,0),(-L+30,cav),(-L-25,0),90)
    _dim(block,(cav,-L+30),(T,-L+30),(0,-L-25))
    _dim(block,(cx-cw/2,y_web),(cx+cw/2,y_web),(0,T+30))
    if d['corner_joint']=='5MM_THEN_45_BIRDS_MOUTH':
        _dim(block,(T-BIRDS_MOUTH_NOSE_MM,T),(T,T),(0,T+30))
    elif d['corner_joint']=='QUIRK_MITRE':
        _dim(block,(T-v['quirk_mm'],T),(T,T),(0,T+30))
    elif d['corner_joint']=='BUTT':
        _dim(block,(T,cav-v['corner_joint_mm']),(T,cav),(T+60,0),90)
    # labels: leg A items on the left (right-aligned), the corner joint on the right
    labels=[((-L*.6,-120),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT')),
            ((-L*.85,1),'WATERPROOFING: '+d.get('specs',{}).get('waterproofing','RFI')),
            (ch_target,f"U-CHANNEL {cw:g} x {cd:g} x {v['channel_gauge_mm']:g}"),
            (nut_target,_fix_label(d,'SPRING NUT + BOLT')),
            ((-L*.3,cav+t/2),f"STONE CLADDING {t:g} MM")]
    if ins:labels.append(((-L*.9,1+ins/2),f"ROCKWOOL {ins:g} MM"))
    ys=[p[1] for p,_ in labels];top,bottom=max(ys)+60,min(ys)-20
    # label column clear of the left dimension chain (dimension text grows with the scale)
    step=(top-bottom)/max(len(labels)-1,1);lx=-L-40-3*_h('dimension')
    for n,(target,text) in enumerate(sorted(labels,key=lambda l:-l[0][1])):
        _label(block,target,text,(lx,top-n*step),right=True)
    _label(block,((cav+T)/2,(cav+T)/2),'CORNER JOINT: '+CORNER_JOINTS[d['corner_joint']],(T+10,T+110),right=True)
    _title_bubble(block,d)


def draw_base(block,d):
    """Vertical section at the wall base. Stone outer face on x=0, substrate face on x=sx,
    finished ground on y=0. Shown heights above the first course are graphic only."""
    import math
    from ezdxf.math import Matrix44
    v=d['values'];t=d['stone_thickness_mm'];cav=v['cavity_mm'];clr=v['channel_clearance_mm']
    g0=v['ground_clearance_mm'];leg=v['start_angle_leg_mm'];at=v['start_angle_thickness_mm']
    mh=v.get('mortar_backfill_mm');term=v.get('insulation_termination_mm');ins=v.get('insulation_mm')
    sx=t+cav;H=g0+max(360,(mh or 0)+120,(term or 0)+120)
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
            (((t+sx)/2,ay+at),_fix_label(d,'SUPPORT BRACKET + ANCHOR')),
            (rot(ch_t),f"U-CHANNEL {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g} - RESTRAINT"),
            (rot(nut_t),_fix_label(d,'SPRING NUT + BOLT')),
            ((sx+100,H*.75),'SUBSTRATE: '+str(d.get('substrate') or 'PER PROJECT')),
            ((sx-1,H*.9),'WATERPROOFING: '+d.get('specs',{}).get('waterproofing','RFI')),
            ((sx+150,0),'FINISHED GROUND LEVEL')]
    if mh:labels.append(((t+cav/3,g0+mh/2),f"MORTAR BACKFILL {mh:g} MM"))
    if ins and term is not None:labels.append(((sx-1-ins/2,(term+H)/2),f"ROCKWOOL {ins:g} MM - TERMINATES +{term:g}"))
    ys=[p[1] for p,_ in labels];top,bottom=max(ys)+40,min(ys)-40
    step=(top-bottom)/max(len(labels)-1,1);lx=sx+200+70
    for n,(target,text) in enumerate(sorted(labels,key=lambda l:-l[0][1])):
        _label(block,target,text,(lx,top-n*step))
    _title_bubble(block,d)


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
            ((cx+g+3,cy),_fix_label(d,'SPRING NUT + BOLT')),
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
    block.add_text('SECTION EXTENT CROPPED',height=_h('note'),dxfattribs={'layer':'GR-SECTION-NOTE','insert':(0,sgn*(span+60))})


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


def _fixing_schedule_sheet(doc,package):
    """FX-01: the approved fixing components per wall group, with their source."""
    groups=package.get('fixing_schedule') or []
    if not groups:return
    lay=doc.layouts.new('FX-01');lay.page_setup(size=(420,297),margins=(10,10,10,10))
    _a3_title_block(lay,package,'FIXING COMPONENTS - APPROVED','-')
    lay.add_text('FIXING COMPONENTS - U-CHANNEL SYSTEM',height=5,dxfattribs={'insert':(0,268),'layer':'GR-SECTION-NOTE'})
    lay.add_text('Approved project data. Sizes, spacing and capacities as per the approved submittal / structural engineer.',height=2.5,dxfattribs={'insert':(0,260)})
    y=248;n=0
    for g in groups:
        lay.add_text('WALLS: '+', '.join(g['walls']),height=2.5,dxfattribs={'insert':(0,y),'layer':'GR-SECTION-LABEL'});y-=5
        lay.add_text('SOURCE: '+g['source'][:140],height=1.8,dxfattribs={'insert':(0,y),'layer':'GR-SECTION-NOTE'});y-=7
        for c in g['components']:
            if y<44:
                lay.add_text('LIST CONTINUES IN THE PROJECT DATA (JSON)',height=2.5,dxfattribs={'insert':(0,y),'layer':'GR-SECTION-RFI'});return
            n+=1;lay.add_text(f'{n:02d}',height=2.5,dxfattribs={'insert':(0,y)});lay.add_text(c,height=2.5,dxfattribs={'insert':(12,y)})
            lay.add_line((0,y-2.5),(290,y-2.5),dxfattribs={'layer':'GR-SECTION-NOTE'});y-=7
        y-=4


CALLOUT_R=7  # callout bubble radius on paper (mm)
CALLOUT_OFFSET={'JAMB_LEFT':(14,0),'JAMB_RIGHT':(-14,0),'HEAD':(0,-14),'SILL':(0,14),'THRESHOLD':(0,14),'BASE':(0,14)}


def _callouts_on_elevations(doc,package):
    """Detail reference bubbles on the SD elevations (ISO 7519 convention): circle split in two,
    detail number above, detail sheet below, leader to where the detail applies. Opening details
    sit inside the (empty) opening; corner and base bubbles outside the facade. A detail still
    waiting for data gets an RFI bubble at the same place, so the gap is visible on the elevation."""
    from ezdxf.enums import TextEntityAlignment
    views=package.get('view_transforms') or {}
    placed={}  # sheet -> bubble centres already drawn
    texts_on={}  # sheet -> boxes of the texts already on it
    for d in package['details']:
        v=views.get(d.get('elevation'))
        if not v or 'wall_point_mm' not in d or v['sheet'] not in doc.layouts:continue
        lay=doc.layouts.get(v['sheet']);wx,wy=d['wall_point_mm']
        px,py=v['ox']+wx*v['sc'],v['oy']+wy*v['sc']
        if v.get('callouts')=='outside':  # small-scale view: bubbles in rows outside the facade
            bx0,by0,bx1,by1=v['bbox'];gap=CALLOUT_R+5
            side=d['side'];pos=d.get('corner_position')
            if side=='JAMB_LEFT' or (side in ('WALL_CORNER','INTERNAL_CORNER') and pos=='LEFT'):cx,cy,step=bx0-gap,py,(0,1)
            elif side=='JAMB_RIGHT' or side in ('WALL_CORNER','INTERNAL_CORNER'):cx,cy,step=bx1+gap,py,(0,1)
            elif side=='HEAD':cx,cy,step=px,by1+gap,(1,0)
            else:cx,cy,step=px,by0-gap,(1,0)
            dx,dy=cx-px,cy-py
        elif d['side'] in ('WALL_CORNER','INTERNAL_CORNER'):dx,dy=(-18 if d.get('corner_position')=='LEFT' else 18),25
        elif d['side']=='WALL_BASE':dx,dy=30,-24
        else:dx,dy=CALLOUT_OFFSET.get(d['side'],(14,0))
        r=CALLOUT_R;L0=(dx*dx+dy*dy)**.5 or 1;ux,uy=dx/L0,dy/L0
        if v.get('callouts')=='outside':ux,uy=step  # rows: slide along the facade edge, not further out
        cx,cy=px+dx,py+dy;taken=placed.setdefault(v['sheet'],[])
        if v['sheet'] not in texts_on:
            from drafting_standards import _text_box
            texts_on[v['sheet']]=[_text_box(t) for t in lay.query('TEXT')]
        hits_text=lambda cx,cy:any((max(b[0],min(cx,b[2]))-cx)**2+(max(b[1],min(cy,b[3]))-cy)**2<(r+1)**2 for b in texts_on[v['sheet']])
        rows=v.get('callouts')=='outside';home=(cx,cy)
        for k in range(24):  # never on another bubble or a text
            if all((cx-a)**2+(cy-b)**2>=(2*r+1.5)**2 for a,b in taken) and not hits_text(cx,cy):break
            if rows:  # slide along the facade edge, alternating sides: +1, -1, +2, -2 ...
                n=(k//2+1)*(1 if k%2==0 else -1);cx,cy=home[0]+ux*(2*r+2)*n,home[1]+uy*(2*r+2)*n
            else:cx,cy=cx+ux*(2*r+2),cy+uy*(2*r+2)
        taken.append((cx,cy));dx,dy=cx-px,cy-py
        layer='GR-RFI' if d['missing'] else 'GR-CALLOUT'
        lay.add_circle((cx,cy),r,dxfattribs={'layer':layer})
        lay.add_line((cx-r,cy),(cx+r,cy),dxfattribs={'layer':layer})
        L=(dx*dx+dy*dy)**.5
        if L>r:lay.add_line((px,py),(cx-dx/L*r,cy-dy/L*r),dxfattribs={'layer':'GR-LEADER'})
        number=(package.get('sheet_numbers') or {}).get(d.get('sheet'),d.get('sheet'))
        top,bottom=('?','RFI') if d['missing'] else (str(d['view']),number)
        t=lay.add_text(top,height=2.5,dxfattribs={'layer':layer});t.set_placement((cx,cy+1.2),align=TextEntityAlignment.BOTTOM_CENTER)
        t=lay.add_text(bottom,height=1.8,dxfattribs={'layer':layer});t.set_placement((cx,cy-1.2),align=TextEntityAlignment.TOP_CENTER)


def wall_details_kinds():
    import wall_details
    return wall_details.KIND_GROUP


CELL_W,CELL_H=290,98  # drawing area of one detail band on the A3 DT sheet (mm)


def _draw_at_standard_scale(doc,d,cell_h=None):
    """Draw the detail with annotation sized for a standard scale, then check it fits its cell
    at that scale; if not, redraw for the next standard scale. Returns (block, n, extents)."""
    global _N
    from drafting_standards import choose_scale
    import wall_details
    draw={'WALL_CORNER':draw_corner,'WALL_BASE':draw_base,**wall_details.DRAW}.get(d['side'],draw_section)
    n=5;tried=set()
    try:
        while True:
            _N=n;block=doc.blocks.new(d['id']);draw(block,d)
            bounds=_plot_extents(block)
            need=choose_scale(min(CELL_W/bounds.size.x,(cell_h or CELL_H)/bounds.size.y))
            if need<=n or n in tried:
                return block,n,bounds
            tried.add(n)
            for dim in block.query('DIMENSION'):
                if dim.dxf.hasattr('geometry') and dim.dxf.geometry in doc.blocks:doc.blocks.delete_block(dim.dxf.geometry,safe=False)
            doc.blocks.delete_block(d['id'],safe=False);n=need
    finally:
        _N=5


def annotate_package(doc, package):
    from ezdxf import bbox
    from drafting_standards import scale_label
    colors={'STONE':7,'FRAME':3,'CHANNEL':1,'SUBSTRATE':8,'WATERPROOF':4,'DIM':2,'BREAK':8,'NOTE':7,'RFI':6,'LINK':5,'SEALANT':6,
            'LEADER':5,'LABEL':5,'TITLE':7,'FIXING':1,'INSULATION':51,'MORTAR':9,'SUPPORT':6,'GROUND':8,
            'BLOCK':8,'OTHER':4,'FIRESTOP':40}
    for name,color in colors.items():
        layer='GR-SECTION-'+name
        if layer not in doc.layers:doc.layers.add(layer,color=color)
    m=doc.modelspace();sheet=None
    dq=package.get('sheet_info',{}).get('style')=='DQ'
    if dq:  # bands above the DQ title strip (drawing_styles/DQ.json)
        from house_style_dq import load_style
        b=load_style()['dt_bands'];band_y,band_h,cell_h=b['y'],b['h'],b['cell_h']
    else:band_y,band_h,cell_h=[130,1],125,CELL_H
    for i,d in enumerate(package['details']):
        if i%PER_SHEET==0:
            sheet=doc.layouts.new(f'DT-{i//PER_SHEET+1:03d}');sheet.page_setup(size=(420,297),margins=(10,10,10,10))
            _a3_title_block(sheet,package,'DETAIL SECTIONS - U-CHANNEL INTERFACES','AS SHOWN')
            sheet.add_text('U-CHANNEL INTERFACES / COORDINATION DRAFT',height=5,dxfattribs={'insert':(0,272),'layer':'GR-SECTION-NOTE'})
            sheet.add_text('HDG STEEL / NO SECONDARY FRAME / NOT FOR CONSTRUCTION',height=2.5,dxfattribs={'insert':(0,266),'layer':'GR-SECTION-RFI'})
            sheet.add_text('Black: stone | Red: U-channel | Green: frame envelope | Cyan: waterproofing | Magenta: sealant/RFI',height=1.8,dxfattribs={'insert':(0,261)})
        d['sheet']=sheet.name;d['view']=i%PER_SHEET+1
        # one detail per full-width band, so labels stay readable when plotted.
        # Layout origin = printable-area corner in AutoCAD (A3 with 10 mm margins -> 400 x 277).
        x=0;y=band_y[i%PER_SHEET];W=400;H=band_h
        _rect(sheet,x,y,W,H,'GR-SECTION-NOTE')
        title=f"{d['view']} | {d['side']} | {d['opening_id']}"
        sheet.add_mtext(title,dxfattribs={'insert':(x+4,y+H-4),'width':290,'char_height':3.5})
        sheet.add_text(d['id'],height=1.8,dxfattribs={'insert':(x+4,y+H-11)})
        summary=[]
        if d['missing']:
            sheet.add_mtext('RFI - GEOMETRY WITHHELD\\P'+', '.join(d['missing']),dxfattribs={'insert':(x+5,y+H-22),'width':380,'char_height':2.5,'layer':'GR-SECTION-RFI'})
        else:
            block,scale_n,bounds=_draw_at_standard_scale(doc,d,cell_h);scale=1/scale_n
            sheet.add_blockref(block.name,(x+4-bounds.extmin.x*scale,y+13-bounds.extmin.y*scale),dxfattribs={'xscale':scale,'yscale':scale})
            m.add_blockref(block.name,((i%4)*1500,-4000-(i//4)*1500))
            v=d['values']
            if d['side']=='WALL_BASE':
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Cavity: {v['cavity_mm']:g} mm",f"Ground clearance: {v['ground_clearance_mm']:g} mm",f"Start angle: L{v['start_angle_leg_mm']:g} x {v['start_angle_leg_mm']:g} x {v['start_angle_thickness_mm']:g}",f"U: {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g}"]
                if 'mortar_backfill_mm' in v:summary.append(f"Mortar backfill: {v['mortar_backfill_mm']:g} mm")
                if 'insulation_termination_mm' in v:summary.append(f"Insulation from: +{v['insulation_termination_mm']:g} mm")
            elif d['side'] in wall_details_kinds():
                import wall_details;summary=wall_details.summary(d)
            elif d['side'] in ('WALL_CORNER','INTERNAL_CORNER'):
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Cavity: {v['cavity_mm']:g} mm",f"U: {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g}",f"Corner: {d['corner_kind']} {d['corner_position']}",'Joint: '+CORNER_JOINTS[d['corner_joint']]]
            else:
                summary=[f"Stone: {d['stone_thickness_mm']:g} mm",f"Joint: {v['joint_mm']:g} mm",f"Return: {v['return_depth_mm']:g} mm",f"Frame offset: {v['frame_offset_mm']:g} mm",f"Frame: {v['frame_depth_mm']:g} x {v['frame_width_mm']:g}",f"Cavity: {v['cavity_mm']:g} mm",f"U: {v['channel_width_mm']:g} x {v['channel_depth_mm']:g} x {v['channel_gauge_mm']:g}"]
                if 'sill_fall_mm' in v:summary.append(f"Fall: {v['sill_fall_mm']:g} mm outward")
                if 'threshold_level_mm' in v:summary.append(f"Threshold level: {v['threshold_level_mm']:g} mm")
            if v.get('insulation_mm'):summary.append(f"Rockwool: {v['insulation_mm']:g} mm")
            summary.append(scale_label(scale_n))
            for n,line in enumerate(summary):  # 2.5 mm, or 1.8 mm when the line would leave the column
                sheet.add_text(line,height=2.5 if len(line)*2.5*1.05<=98 else 1.8,dxfattribs={'insert':(x+300,y+H-20-n*6)})
        # right column stays clear of the title block in the bottom-right corner
        sheet.add_text('Fixing: see fixing schedule; edge work pending' if d.get('fixing_approved') else 'Fixing connections / edge machining: design pending',height=1.8,dxfattribs={'insert':(x+300,y+H-20-len(summary)*6),'layer':'GR-SECTION-RFI'})
        if d.get('point_mm') is None:continue  # no verified position on the elevation: no model-space link
        px,py=d['point_mm'];side=d['side'];dx=-150 if side=='JAMB_LEFT' or d.get('corner_position')=='LEFT' else 150
        dy=100 if side=='HEAD' else (-140 if side in ('SILL','THRESHOLD','BASE','WALL_BASE') else 80)
        layer='GR-SECTION-RFI' if d['missing'] else 'GR-SECTION-LINK'
        m.add_line((px,py),(px+dx,py+dy),dxfattribs={'layer':layer})
        m.add_text(f"{d['sheet']}/{d['view']}",height=25,dxfattribs={'insert':(px+dx,py+dy),'layer':layer})
    from drafting_standards import fmt_length
    _fixing_schedule_sheet(doc,package)
    _callouts_on_elevations(doc,package)
    # Referenced face panel list shares the exact panel IDs and dimensions drawn by the engine.
    for start in ([] if package.get('parts_schedule') else range(0,len(package['panels']),25)):  # DQ: marks on PL + SN instead
        lay=doc.layouts.new(f'CL-{start//25+1:03d}');lay.page_setup(size=(420,297),margins=(10,10,10,10))
        _a3_title_block(lay,package,'FACE PANEL SCHEDULE','-')
        lay.add_text('FACE PANEL SCHEDULE - DRAFT / NOT FOR CUTTING',height=5,dxfattribs={'insert':(10,270),'layer':'GR-SECTION-RFI'})
        lay.add_text('ID | WALL | WIDTH x HEIGHT cm | THICKNESS mm | QTY | AREA m2',height=3.5,dxfattribs={'insert':(10,261)})
        for n,row in enumerate(package['panels'][start:start+25]):
            # IDs/materials are available verbatim in JSON; bound long CAD labels to cell width.
            label=f"{row['panel_id']} | {row['wall_id']} | {fmt_length(row['width_mm'])} x {fmt_length(row['height_mm'])} | {row['thickness_mm']:g} | 1 | {row['area_m2']:.3f}"
            lay.add_mtext(label,dxfattribs={'insert':(10,250-n*8),'width':385,'char_height':2.5})
        ny=(44,37) if dq else (29,19)  # clear of the DQ title strip
        lay.add_text('Face panels only. Returns / copings / grooves / waste excluded.',height=2.5,dxfattribs={'insert':(10,ny[0])})
        lay.add_text('Saw compensation and separate horizontal/vertical joints require review.',height=2.5,dxfattribs={'insert':(10,ny[1]),'layer':'GR-SECTION-RFI'})
