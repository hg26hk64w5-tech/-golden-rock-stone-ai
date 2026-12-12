"""Merge checkpoint: approved rectangular walls -> preserved v2.90 drawing engine.

This adapter deliberately supports a narrower contract than raw legacy code.
Native AutoCAD and structural approval remain separate qualification gates.
"""
from pathlib import Path
import re
import math
import tempfile
import ezdxf
from draftsman_core.project_io import project_from_approved_dict
from draftsman_core.validation import validate_project
from draftsman_core.policy import validate_wall_authority
from architectural_massing_v290 import build_architectural_release, export_architectural_dxf


def _cut_ticket_sheets(detail_package):
    """CT-<mark> sheets (cut_tickets), one per mark, numbered last in the register."""
    from cut_tickets import tickets
    return [f"CT-{t['mark']}" for t in tickets(detail_package)]


def _sheet_numbers(raw,pkg,detail_package,coordination):
    """Group numbering like the company's shop drawings: <group>-<n> in reading order
    (elevations, plan, details, fixing schedule, typical diagrams, schedules, notes, RFI)."""
    from project_details import PER_SHEET
    group=str(raw.get('sheet_group',1))
    pending=sum(1 for r in coordination['records'] if r['status']=='OPEN')
    if raw.get('drawing_style')=='DQ':  # the DQ package order (drawing_styles/DQ.json)
        from house_style_dq import hl_pairs
        order=[name for name,_,_ in hl_pairs([w['elevation'] for w in raw['walls']],{w['elevation']:w.get('name') for w in raw['walls']})]+[f'PL-{i:02d}' for i in range(1,len(raw['walls'])+1)]
        order+=[f'FL-{i:02d}' for i,w in enumerate(sorted(raw['walls'],key=lambda w:w['elevation']),1) if w.get('fixing_system','U_CHANNEL')=='U_CHANNEL']
        order+=[f'DT-{i:03d}' for i in range(1,math.ceil(len(detail_package['details'])/PER_SHEET)+1)]
        order+=(['FX-01'] if detail_package.get('fixing_schedule') else [])+['NT-01','GN-01']
        rows=len(detail_package['parts_schedule']['rows'])
        order+=[f'SN-{i:02d}' for i in range(1,max(1,math.ceil(rows/26))+1)]+['QT-01']
        order+=[f"SV-{w['elevation']}" for w in sorted(raw['walls'],key=lambda w:w['elevation'])]
        order+=[f'RFI-{i:02d}' for i in range(1,math.ceil(pending/11)+1)]
        order+=_cut_ticket_sheets(detail_package)
        return {name:f'{group}-{n}' for n,name in enumerate(order,1)}
    sd=[s['sheet_no'] for s in pkg['sheet_contract']]
    first=[x for x in ('SD-02','SD-03','SD-01') if x in sd]
    pending=sum(1 for r in coordination['records'] if r['status']=='OPEN')
    order=first+[f'DT-{i:03d}' for i in range(1,math.ceil(len(detail_package['details'])/PER_SHEET)+1)]
    order+=['FX-01'] if detail_package.get('fixing_schedule') else []
    order+=[x for x in sd if x not in first and x!='SD-05']
    order+=[f'CL-{i:03d}' for i in range(1,math.ceil(len(detail_package['panels'])/25)+1)]
    order+=[f'SN-{i:02d}' for i in range(1,max(1,math.ceil(len(detail_package['stone_types'])/22))+1)]
    order+=['GN-01']+[f"SV-{w['elevation']}" for w in sorted(raw['walls'],key=lambda w:w['elevation'])]
    order+=[x for x in sd if x=='SD-05']+[f'RFI-{i:02d}' for i in range(1,math.ceil(pending/11)+1)]
    order+=_cut_ticket_sheets(detail_package)
    return {name:f'{group}-{n}' for n,name in enumerate(order,1)}


def generate(raw, approval_lookup, output_dir, language='en'):
    """Run the pipeline and attach the five-stage chain report (drafting_chain.py) to any result."""
    from drafting_standards import drawing_style
    with drawing_style(raw.get('drawing_style')):  # DQ: dimensions in cm; every other project: mm
        result=_generate(raw, approval_lookup, output_dir, language)
    from drafting_chain import build_chain
    result['chain']=build_chain(result, language)
    return result


def _generate(raw, approval_lookup, output_dir, language='en'):
    if language not in ('ar','en'):
        raise ValueError('Supported interface languages: ar, en')
    project = project_from_approved_dict(raw, approval_lookup)
    rfis = validate_project(project)
    if not rfis:
        for wall in project.walls:
            rfis.extend(validate_wall_authority(wall))
    dq=raw.get('drawing_style')=='DQ'
    # DQ parts / fixing layouts do not depend on the substrate (only anchor selection does): the
    # question stays open, is listed with the package and blocks release; everything else stops here.
    deferred=[r for r in rfis if dq and r.id.endswith('-SUBSTRATE')]
    rfis=[r for r in rfis if r not in deferred]
    if rfis:
        return {'status':'RFI_REQUIRED','questions':[r.question for r in rfis]}
    walls = sorted(project.walls, key=lambda w: w.elevation)
    if dq:  # DQ sheet set: any number of walls / parts, each its own elevation id (no A1 SD sheets)
        if not walls or len({w.elevation for w in walls})!=len(walls) or not all(re.fullmatch(r'[A-Za-z0-9-]{1,12}',w.elevation) for w in walls):
            raise ValueError('Each wall / part needs its own short elevation id (letters, digits, -)')
    elif len(walls)!=4 or {w.elevation for w in walls}!={'A','B','C','D'}:
        raise ValueError('Four explicit distinct elevations A/B/C/D required; never copy a missing elevation')
    systems={w.fixing_system for w in walls}
    materials={(w.material_code,w.stone_thickness_mm.value) for w in walls}
    heights={w.max_panel_height_mm for w in walls}
    widths={w.preferred_panel_width_mm for w in walls}
    kerfs={w.kerf_mm for w in walls}
    trims={w.edge_trim_mm for w in walls}
    if (len(systems)!=1 or len(materials)!=1 or len(heights)!=1 or len(widths)!=1 or None in widths
            or len(kerfs)!=1 or len(trims)!=1):
        raise ValueError('Current adapter requires one selected system/material and explicit common panel limits, kerf and edge trim')
    for v in [project.id,project.revision]:
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}',v):
            raise ValueError('Unsafe output identifier')
    levels=raw.get('levels')
    def valid_level(l):
        if not isinstance(l,dict) or l.get('verified') is not True or not isinstance(l.get('source'),str) or not l['source'].strip():
            return False
        values=[l.get('y_mm'),l.get('value_m')]
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in values):
            return False
        return abs(values[0]-1000*values[1])<=.01
    no_levels=dq and levels==[]   # DQ parts may be drawn without levels: no level is invented, a blocker is raised
    if not no_levels and (not isinstance(levels,list) or not levels or not all(valid_level(l) for l in levels)):
        raise ValueError('Source-bound consistent level values in m and mm required')
    # User communication may be Arabic; CAD labels remain English/ASCII.
    labels=[project.name,project.drawing_prefix]+[l.get('name','') for l in levels]
    for wall in walls:
        labels += [wall.id,wall.material_code]+[o.id for o in wall.openings]
    if any(not isinstance(s,str) or not s.strip() or len(s)>160 or
           any(ord(c)<32 or ord(c)>126 or c in '\\{}' for c in s) for s in labels):
        raise ValueError('CAD labels require plain English/ASCII without control or formatting codes')
    def opening(o):
        return dict(id=o.id,x=o.x.value,y=o.y.value,width=o.width.value,height=o.height.value,verified=True)
    facades=[dict(id=w.elevation,name=w.id,verified=True,
        outline=[(0,0),(w.width.value,0),(w.width.value,w.height.value),(0,w.height.value)],
        openings=[opening(o) for o in w.openings],features=[]) for w in walls]
    w=walls[0]
    legacy=dict(project_name=project.name,zone_id=project.id,drawing_ref=project.drawing_prefix,
        revision=project.revision,wall_width_mm=w.width.value,wall_height_mm=w.height.value,
        geometry_verified=True,plan_verified=True,elevation_verified=True,section_verified=True,
        material=dict(name=w.material_code,thickness_mm=w.stone_thickness_mm.value),
        levels=levels,facades=facades,openings=facades[0]['openings'],interfaces=[],
        available_slab_width_mm=w.preferred_panel_width_mm,panel_max_height_mm=w.max_panel_height_mm,
        kerf_mm=w.kerf_mm,edge_trim_mm=w.edge_trim_mm)
    pkg=build_architectural_release(legacy,w.fixing_system,require_abcd=not dq)
    if no_levels:  # held as the LEVELS_NOT_PROVIDED release blocker below, nothing is drawn at a level
        pkg['blockers']=[b for b in pkg['blockers'] if b!='MISSING_VERIFIED_LEVEL_DATUMS']
    if pkg['blockers']:
        return {'status':'RFI_REQUIRED','questions':pkg['blockers']}
    # walls with explicit verified panels (irregular parts from an approved source) keep exactly those
    import explicit_parts
    explicit=explicit_parts.apply(pkg,raw['walls'])
    if explicit['errors']:
        return {'status':'RFI_REQUIRED','questions':explicit['errors']}
    from panel_quality import audit_panels
    auto_models=[m for m in pkg['facade_models'] if not m['panelization'].get('explicit')]
    auto_walls=[x for x in walls if x.elevation in {m['facade']['id'] for m in auto_models}]
    geometry_qa=audit_panels(dict(pkg,facade_models=auto_models),auto_walls) if auto_walls else dict(passed=True,errors=[])
    geometry_qa['explicit_walls']=explicit['explicit_walls'];geometry_qa['explicit_warnings']=explicit['warnings']
    if not geometry_qa['passed']:
        return dict(status='QA_FAILED',release_ready=False,geometry_qa=geometry_qa)
    # Each view states its own standard scale; schematic detail diagrams are NTS.
    for sheet in pkg['sheet_contract']:
        sheet['scale']={'SD-04':'NTS - DIAGRAMS','SD-05':'-'}.get(sheet['sheet_no'],'AS SHOWN')
    import datetime
    # Title-block issue data (ISO 7200). Checked/approved stay '-' until a person signs.
    issue=dict(date=datetime.date.today().isoformat(),status='S0 WIP - NOT FOR CONSTRUCTION',
               drawn_by='GRES DRAFTSMAN',checked_by=None,approved_by=None,document_type='SHOP DRAWING - DRAFT')
    pkg['issue']=issue
    # Legacy plan uses first wall only, not a reconstructed building plan.
    pkg['sheet_contract'][0]['title']='SCHEMATIC ONLY - PLAN UNRESOLVED'
    pkg['project_identity']['project_name']='DRAFT / '+project.name
    from coordination import add_section_rfis, build_register, annotate
    coordination=build_register(raw)
    from project_details import compile_package, annotate_package, annotate_numbering
    detail_package=compile_package(raw, pkg)
    add_section_rfis(coordination, detail_package)
    from facade_rules import review, annotate_general_notes
    facade_review=review(raw, detail_package)
    from site_survey import build_survey, annotate_survey
    site_survey=build_survey(raw, detail_package)
    density_rfis=[]
    if dq:  # stones (each with its own returns), marks and quantities per wall / part
        from parts_schedule import schedule as stone_schedule, quantities as part_quantities, _area_mm2
        from fixing_layout import layout as fixing_rule
        from facade_rules import _density as verified_density   # verified, sourced kg/m3 only
        rw={x['elevation']:x for x in raw['walls']}
        parts=[dict(part=rw[m['facade']['id']].get('name') or m['facade']['id'],sheet=rw[m['facade']['id']].get('source_sheet'),
                    panels=m['panelization']['panels'],stated_area_m2=rw[m['facade']['id']].get('stated_area_m2'),
                    drawn_area_m2=round(sum(_area_mm2(p) for p in m['panelization']['panels'])/1e6,3),
                    status='EXPLICIT' if m['panelization'].get('explicit') else 'ENGINE',
                    material_code=rw[m['facade']['id']].get('material_code'),density_kg_m3=verified_density(rw[m['facade']['id']]))
               for m in sorted(pkg['facade_models'],key=lambda m:m['facade']['id'])]
        for pt in parts:
            if pt['stated_area_m2']:
                pt['difference_pct']=round((pt['drawn_area_m2']-pt['stated_area_m2'])/pt['stated_area_m2']*100,2)
        systems_by={x['elevation']:x.get('fixing_system') for x in raw['walls']}
        fix={}
        for m,pt in zip(sorted(pkg['facade_models'],key=lambda m:m['facade']['id']),parts):
            if systems_by.get(m['facade']['id'],'U_CHANNEL')=='U_CHANNEL':
                f=fixing_rule(m['panelization']['panels']);fix[pt['part']]=dict(channel_length_m=f['channel_length_m'],clips=f['clips'])
        detail_package['parts_schedule']=stone_schedule(parts,w.stone_thickness_mm.value,max_panel_height_mm=w.max_panel_height_mm)
        detail_package['quantities']=part_quantities(parts,fix,detail_package['parts_schedule'])
        # no verified density: weights withheld, one open question per material; the drawing goes on
        by_code={}
        for x in sorted(raw['walls'],key=lambda x:x['elevation']):
            if verified_density(x) is None:by_code.setdefault(x.get('material_code'),[]).append(x['id'])
        desc={m.get('code'):m.get('description') for m in raw.get('materials') or []}
        density_rfis=[dict(id=f'RFI-{code}-DENSITY',affected=ids,
            question=(f"Stone {code}{' ('+desc[code]+')' if desc.get(code) else ''}: please give the supplier's tested density "
                      "in kg/m3 with the test report reference. Stone weights (per stone, per part) for handling and dead load "
                      "are withheld until then; no typical value is used."))
            for code,ids in by_code.items()]
    detail_package['view_transforms']=pkg.get('view_transforms',{})
    # Title-block data per project (the company on the drawing is the project's own);
    # anything not given prints as '-'. Sheets are numbered by group: 1-1, 1-2 ...
    sheet_info=dict(owner=raw.get('owner'),project=project.name,drawing_ref=project.drawing_prefix,
                    revision=project.revision,client=raw.get('client'),location=raw.get('location'),
                    project_no=raw.get('project_no'),style=raw.get('drawing_style'),owner_details=raw.get('owner_details'),**issue)
    issue_blockers=(['LEVELS_NOT_PROVIDED'] if dq and no_levels else [])+(['SUBSTRATE_NOT_CONFIRMED'] if deferred else [])+(['STONE_DENSITY_NOT_CONFIRMED'] if density_rfis else [])
    sheet_info['sheet_numbers']=_sheet_numbers(raw,pkg,detail_package,coordination)
    detail_package['sheet_info']=pkg['sheet_info']=sheet_info
    detail_package['sheet_numbers']=sheet_info['sheet_numbers']
    pkg['materials_legend']=raw.get('materials') or [dict(code=w.material_code,description=f"STONE CLADDING {w.stone_thickness_mm.value:g} MM") for w in walls[:1]]
    target=Path(output_dir)/f'{project.id}_{project.revision}_DRAFT.dxf'
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():
        raise FileExistsError('Output revision already exists; select a new revision or output directory')
    # Audit a private candidate before publishing. Exclusive creation prevents overwrites.
    with tempfile.TemporaryDirectory(dir=target.parent) as stage:
        candidate=Path(stage)/'candidate.dxf'
        export_architectural_dxf(pkg,str(candidate))
        detail_package['view_transforms']=pkg.get('view_transforms',{})
        doc=ezdxf.readfile(candidate)
        dq=raw.get('drawing_style')=='DQ'
        if dq:  # company house style: highlighted elevations, parts layouts, notes (house_style_dq)
            import house_style_dq
            detail_package['walls_raw']=raw['walls'];detail_package['anchor_rule']=raw.get('anchor_rule')
            house_style_dq.build_sheets(doc,pkg,detail_package)
            detail_package.pop('walls_raw',None)
        annotate(doc, coordination, detail_package['sheet_info'])
        annotate_package(doc, detail_package)
        annotate_numbering(doc, detail_package)
        annotate_general_notes(doc, facade_review, detail_package)
        annotate_survey(doc, site_survey, raw, detail_package)
        from elevation_marks import annotate_elevation_marks
        annotate_elevation_marks(doc, detail_package)
        if dq:house_style_dq.finish_sheets(doc,detail_package)
        # Cut tickets come after the DQ finish so their own A3 sheets keep their title strip.
        from cut_tickets import annotate_cut_tickets
        annotate_cut_tickets(doc, detail_package, project=project.name, revision=project.revision)
        # General drafting rules (drafting_standards/standards.json): line widths, linetypes,
        # thin hatches, metric units, no-plot layers.
        from drafting_standards import apply as apply_drafting_standards, audit as audit_drafting
        apply_drafting_standards(doc)
        doc.saveas(candidate)
        doc=ezdxf.readfile(candidate);audit=doc.audit()
        from visual_check import check_sheets          # stage 3: reads the sheets as plotted, never edits
        visual_check=check_sheets(doc, detail_package)
        if audit.errors or audit.fixes:
            return dict(status='QA_FAILED',release_ready=False,
                        audit_errors=len(audit.errors),audit_fixes=len(audit.fixes))
        # House drawing method (drawing_methods/methods.json): hatches, layers, verified-only
        # dimensions, titles, labels and sheet rules. A drawing that breaks it is not published.
        from drawing_methods import audit_document
        method_audit=audit_document(doc,detail_package)
        if not method_audit['passed']:
            return dict(status='QA_FAILED',release_ready=False,method_audit=method_audit)
        drafting_audit=audit_drafting(doc,detail_package)
        if not drafting_audit['passed']:
            return dict(status='QA_FAILED',release_ready=False,method_audit=method_audit,drafting_audit=drafting_audit)
        with target.open('xb') as published:
            published.write(candidate.read_bytes())
    from operator_messages import describe
    # Lessons from the reference videos (video_knowledge/videos.json), each finding cited.
    from video_knowledge import review as engineer_review_of
    engineer_review=engineer_review_of(raw)
    return dict(status='QA_FAILED' if audit.errors or audit.fixes else 'CAD_GENERATED',
        message=describe('CAD_GENERATED',language),interface_language=language,cad_language='en',
        engine_version='2.93',geometry_qa=geometry_qa,coordination=coordination,
        detail_package=detail_package,facade_review=facade_review,site_survey=site_survey,visual_check=visual_check,
        deferred_rfis=[dict(id=r.id,question=r.question,affected=r.affected_objects) for r in deferred]+density_rfis,
        method_audit=method_audit,drafting_audit=drafting_audit,engineer_review=engineer_review,
        dxf=str(target),audit_errors=len(audit.errors),audit_fixes=len(audit.fixes),
        layouts={l.name:len(l) for l in doc.layouts},
        release_ready=False,blockers=['PLAN_RECONSTRUCTION_PENDING','DETAILS_NOT_PROJECT_APPROVED',
        'VISUAL_QA_PENDING','AUTOCAD_ACCEPTANCE_PENDING'] +
        (['INTERFACE_DATA_MISSING'] if coordination['open_count'] else []) +
        (['SECTION_DETAILS_PENDING'] if coordination['section_rfi_count'] else []) +
        (['VISUAL_CHECK_RETURNED'] if visual_check['status']!='PASS' else []) +
        (['ENGINEER_REVIEW_BLOCK'] if engineer_review['blocked'] else [])+issue_blockers+
        (['EXPLICIT_PANELS_OVER_SIZE_LIMIT'] if geometry_qa.get('explicit_warnings') else []),
        approval_id=raw['approval_id'])
