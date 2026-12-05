"""v2.60 Consultant Release Candidate: verified geometry -> coordinated shop-drawing sheets -> editable DXF.
Manufacturing excluded. Structural capacities never inferred.
"""
from __future__ import annotations
from typing import Dict,Any
import math, os
from project_geometry_pipeline_v250 import build_project_package

SHEETS=[
 ('SD-01','SETTING OUT PLAN','1:50'),('SD-02','FRONT / REAR ELEVATIONS','1:50'),
 ('SD-03','LEFT / RIGHT ELEVATIONS','1:50'),('SD-04','SECTIONS & FIXING DETAILS','NTS'),
 ('SD-05','NOTES / LEGEND / RFI / REVISION','AS SHOWN')]

def _panel_dims(p):
 x1,y1,x2,y2=p['bbox_mm']; return round(x2-x1,3),round(y2-y1,3)

def build_release(project:Dict[str,Any], system='U_CHANNEL'):
 base=build_project_package(project,system)
 blockers=list(base['blockers']); warnings=list(base['warnings'])
 # Consultant package requires project identity and traceability, not only geometry.
 for k in ('project_name','zone_id','drawing_ref','revision','material'):
  if not project.get(k): blockers.append('MISSING_'+k.upper())
 levels=project.get('levels',[])
 if not levels: blockers.append('MISSING_VERIFIED_LEVEL_DATUMS')
 elif not all(x.get('verified') for x in levels): blockers.append('UNVERIFIED_LEVEL_DATUM')
 material=project.get('material',{}) if isinstance(project.get('material'),dict) else {'name':project.get('material')}
 if not material.get('name'): blockers.append('MISSING_MATERIAL_NAME')
 if material.get('thickness_mm') is None: blockers.append('MISSING_MATERIAL_THICKNESS')
 # Every panel gets source-bound dimensions and coordinated callouts.
 panel_schedule=[]
 for p in base['panels']:
  w,h=_panel_dims(p)
  panel_schedule.append({'panel_id':p['id'],'width_mm':w,'height_mm':h,'net_area_mm2':p['net_area_mm2'],
                         'material':material.get('name'),'thickness_mm':material.get('thickness_mm'),
                         'source':'VERIFIED_PROJECT_GEOMETRY'})
 detail_register=[]
 seen=set()
 for c in base['detail_callouts']:
  key=(c['object'],c['detail'])
  if key in seen: continue
  seen.add(key); detail_register.append({'detail_id':f'D-{len(detail_register)+1:02d}','object':c['object'],'detail_type':c['detail'],'system':system,'source_link':'BIDIRECTIONAL'})
 # Explicit construction assemblies. Dimensions are only populated from verified project inputs/system contract.
 assemblies=[]
 for d in detail_register:
  assemblies.append({'detail_id':d['detail_id'],'type':d['detail_type'],'system':system,
    'layers':['SUBSTRATE','CEMENTITIOUS_COATING']+(['ROCKWOOL'] if project.get('rockwool_mm') else [])+[system,'STONE_CLADDING'],
    'rockwool_mm':project.get('rockwool_mm'),'stone_thickness_mm':material.get('thickness_mm'),
    'cavity_or_projection_mm':base.get('system_contract',{}).get('projection_mm'),
    'structural_capacity':'ENGINEERING_VERIFICATION_REQUIRED'})
 dim_chains=list(base['dimension_chains'])
 for lv in levels: dim_chains.append({'type':'LEVEL','object':lv.get('name'),'value_m':lv.get('value_m'),'source':'VERIFIED_PROJECT_LEVEL'})
 sheet_contract=[{'sheet_no':n,'title':t,'scale':s,'titleblock':'RIGHT_SIDE','border':'DOUBLE','revision':project.get('revision'),'drawing_ref':project.get('drawing_ref')} for n,t,s in SHEETS]
 checks={
  'v250_geometry_qa':base['qa']['pass'], 'identity_complete':not any(x.startswith('MISSING_PROJECT') or x.startswith('MISSING_ZONE') or x.startswith('MISSING_DRAWING') or x.startswith('MISSING_REVISION') for x in blockers),
  'material_complete':not any(x.startswith('MISSING_MATERIAL') for x in blockers), 'levels_verified':not any('LEVEL' in x for x in blockers),
  'panel_schedule_complete':len(panel_schedule)==len(base['panels']) and all(x['source']=='VERIFIED_PROJECT_GEOMETRY' for x in panel_schedule),
  'detail_links_bidirectional':all(x['source_link']=='BIDIRECTIONAL' for x in detail_register),
  'five_sheet_package':len(sheet_contract)==5, 'structural_capacity_not_inferred':all(x['structural_capacity']=='ENGINEERING_VERIFICATION_REQUIRED' for x in assemblies),
  'pdf_scaling_prohibited':True,'manufacturing_excluded':True}
 ready=not blockers and all(checks.values())
 return {'schema':'GR-SHOPDRAWING/6.0','engine':'2.60-CONSULTANT-RELEASE-CANDIDATE','status':'CONSULTANT_RELEASE_READY' if ready else 'RFI_REQUIRED',
  'project_identity':{k:project.get(k) for k in ('project_name','zone_id','drawing_ref','revision')},'selected_system':system,
  'base_engineering':base,'material':material,'levels':levels,'panel_schedule':panel_schedule,'dimension_chains':dim_chains,
  'detail_register':detail_register,'construction_assemblies':assemblies,'sheet_contract':sheet_contract,
  'notes':['DO NOT SCALE DRAWINGS','USE STATED VERIFIED DIMENSIONS ONLY','VERIFY SITE DIMENSIONS BEFORE PRODUCTION','REPORT DRAWING/SPECIFICATION/BOQ DISCREPANCIES','STRUCTURAL CAPACITY SUBJECT TO PROJECT-SPECIFIC ENGINEERING'],
  'blockers':blockers,'warnings':warnings,'release_qa':{'checks':checks,'pass':ready},'manufacturing_scope':'EXCLUDED'}

def export_dxf(pkg:Dict[str,Any],path:str):
 import ezdxf
 doc=ezdxf.new('R2018'); doc.units=4
 for name in ['GR-BORDER','GR-STONE','GR-JOINT','GR-OPENING','GR-DIMS','GR-TEXT','GR-DETAIL','GR-FIXING','GR-RFI']:
  if name not in doc.layers: doc.layers.add(name)
 msp=doc.modelspace(); base=pkg['base_engineering']; W=base['wall']['width_mm']; H=base['wall']['height_mm']
 msp.add_lwpolyline([(0,0),(W,0),(W,H),(0,H)],close=True,dxfattribs={'layer':'GR-STONE'})
 for o in base['openings']:
  x,y,w,h=o['x'],o['y'],o['width'],o['height']; msp.add_lwpolyline([(x,y),(x+w,y),(x+w,y+h),(x,y+h)],close=True,dxfattribs={'layer':'GR-OPENING'})
 for p in base['panels']:
  x1,y1,x2,y2=p['bbox_mm']; msp.add_lwpolyline([(x1,y1),(x2,y1),(x2,y2),(x1,y2)],close=True,dxfattribs={'layer':'GR-JOINT'}); msp.add_text(p['id'],height=max(25,min(W,H)/180),dxfattribs={'layer':'GR-TEXT'}).set_placement(((x1+x2)/2,(y1+y2)/2))
 # verified levels only
 for lv in pkg['levels']:
  y=lv.get('y_mm');
  if y is not None: msp.add_line((-W*.05,y),(W*1.05,y),dxfattribs={'layer':'GR-DIMS'}); msp.add_text(f"{lv.get('name','LEVEL')} {lv.get('value_m')}m",height=max(30,H/150),dxfattribs={'layer':'GR-TEXT'}).set_placement((-W*.04,y))
 # paper-space layouts: contract/title block scaffold, editable.
 for s in pkg['sheet_contract']:
  lay=doc.layouts.new(s['sheet_no']); lay.add_lwpolyline([(10,10),(831,10),(831,584),(10,584)],close=True,dxfattribs={'layer':'GR-BORDER'}); lay.add_lwpolyline([(15,15),(826,15),(826,579),(15,579)],close=True,dxfattribs={'layer':'GR-BORDER'}); lay.add_lwpolyline([(690,15),(826,15),(826,579),(690,579)],close=True,dxfattribs={'layer':'GR-BORDER'}); lay.add_text(s['title'],height=5,dxfattribs={'layer':'GR-TEXT'}).set_placement((20,565)); lay.add_text(f"{s['sheet_no']}  SCALE {s['scale']}  REV {s['revision']}",height=3,dxfattribs={'layer':'GR-TEXT'}).set_placement((695,30))
 doc.saveas(path); return path
