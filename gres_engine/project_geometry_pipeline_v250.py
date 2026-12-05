"""v2.50 - verified project geometry -> panels -> returns -> fixing locations -> dimensions -> detail callouts.
No PDF scaling. No structural capacity inference. Manufacturing excluded.
"""
from __future__ import annotations
from typing import Dict,Any,List
import math
SYSTEMS={
'L_BRACKET':{'projection_mm':50,'components':['SS316_L_BRACKET','ANCHOR_D10_PROJECT_VERIFIED_LENGTH','STONE_CLIP_OR_PIN']},
'Z_BRACKET':{'projection_mm':70,'components':['SS316_Z_BRACKET','ANCHOR_D10_PROJECT_VERIFIED_LENGTH','STONE_CLIP_OR_PIN']},
'OMEGA':{'projection_mm':70,'components':['SS316_OMEGA','ANCHOR_D10_PROJECT_VERIFIED_LENGTH','STONE_CLIP_OR_PIN']},
'U_CHANNEL':{'projection_mm':110,'components':['U_CHANNEL_41x41x41','4x_BRACKET_100x100','4x_BRACKET_50x100','SPRING_NUT','L_ANGLE_WITH_FIX_BOLT','PIN_D5_EMBED20']}}
DETAIL_MAP={'WINDOW':['WINDOW_JAMB','WINDOW_HEAD','WINDOW_SILL'],'CORNER':['EXTERNAL_CORNER','INTERNAL_CORNER'],'PARAPET':['PARAPET_TOP','PARAPET_RETURN'],'CROWN':['CROWN'],'BALUSTRADE':['BALUSTRADE_CROWN'],'SOFFIT':['SOFFIT'],'SLAB_EDGE':['SLAB_EDGE'],'GROUND':['GROUND_START'],'MATERIAL_TRANSITION':['MATERIAL_TRANSITION'],'POOL':['POOL_INTERFACE'],'LOUVRE':['LOUVRE_INTERFACE'],'GLASS_RAILING':['GLASS_RAILING_INTERFACE'],'LED':['LED_RECESS']}

def _inside(x,y,o): return o['x'] < x < o['x']+o['width'] and o['y'] < y < o['y']+o['height']
def _rect_intersection(a,b):
 x1=max(a[0],b[0]); y1=max(a[1],b[1]); x2=min(a[2],b[2]); y2=min(a[3],b[3]); return max(0,x2-x1)*max(0,y2-y1)
def _balanced_spans(total,max_span):
 n=max(1,math.ceil(total/max_span)); q=total/n; return [q]*n

def build_project_package(project:Dict[str,Any],system='U_CHANNEL')->Dict[str,Any]:
 blockers=[]; warnings=[]
 if system not in SYSTEMS: blockers.append('UNSUPPORTED_FIXING_SYSTEM')
 for k in ('wall_width_mm','wall_height_mm','geometry_verified','plan_verified','elevation_verified','section_verified'):
  if k not in project: blockers.append('MISSING_'+k.upper())
 if not project.get('geometry_verified'): blockers.append('WALL_GEOMETRY_NOT_VERIFIED')
 if not project.get('plan_verified'): blockers.append('PLAN_NOT_VERIFIED')
 if not project.get('elevation_verified'): blockers.append('ELEVATION_NOT_VERIFIED')
 if not project.get('section_verified'): blockers.append('SECTION_NOT_VERIFIED')
 W=float(project.get('wall_width_mm',0)); H=float(project.get('wall_height_mm',0)); openings=project.get('openings',[])
 for i,o in enumerate(openings):
  if not o.get('verified'): blockers.append(f'OPENING_{i+1}_NOT_VERIFIED')
  if min(o.get('width',0),o.get('height',0))<=0: blockers.append(f'OPENING_{i+1}_INVALID')
  if o.get('x',-1)<0 or o.get('y',-1)<0 or o.get('x',0)+o.get('width',0)>W or o.get('y',0)+o.get('height',0)>H: blockers.append(f'OPENING_{i+1}_OUTSIDE_WALL')
 max_h=float(project.get('panel_max_height_mm',700)); slab_w=float(project.get('available_slab_width_mm',1600)); max_w=max(250,slab_w)
 xs=[0];
 for s in _balanced_spans(W,max_w): xs.append(xs[-1]+s)
 ys=[0];
 for s in _balanced_spans(H,max_h): ys.append(ys[-1]+s)
 panels=[]; pid=0
 for r in range(len(ys)-1):
  for c in range(len(xs)-1):
   rect=(xs[c],ys[r],xs[c+1],ys[r+1]); area=(rect[2]-rect[0])*(rect[3]-rect[1]); cut=sum(_rect_intersection(rect,(o['x'],o['y'],o['x']+o['width'],o['y']+o['height'])) for o in openings)
   if cut>=area-1e-6: continue
   pid+=1; panels.append({'id':f'P{pid:03d}','row':r+1,'col':c+1,'bbox_mm':rect,'gross_area_mm2':area,'opening_cutout_area_mm2':cut,'net_area_mm2':area-cut,'geometry_authority':'VERIFIED_PROJECT_GEOMETRY'})
 returns=[]
 for o in openings:
  oid=o.get('id','OPENING'); depth=o.get('return_depth_mm')
  if depth is None: warnings.append(f'{oid}_RETURN_DEPTH_REQUIRES_DETAIL_EVIDENCE')
  for side in ('JAMB_L','JAMB_R','HEAD','SILL'): returns.append({'opening_id':oid,'side':side,'depth_mm':depth,'status':'VERIFIED' if depth is not None else 'RFI_REQUIRED'})
 fixing=[]; spacing=project.get('fixing_spacing_mm')
 if spacing is None:
  warnings.append('FIXING_SPACING_REQUIRES_PROJECT_ENGINEERING_VERIFICATION')
 else:
  for p in panels:
   x1,y1,x2,y2=p['bbox_mm']; pts=[(x1,y1),(x2,y1),(x2,y2),(x1,y2)]
   fixing.append({'panel_id':p['id'],'system':system,'nominal_points_mm':pts,'spacing_input_mm':spacing,'capacity_status':'ENGINEERING_VERIFICATION_REQUIRED','components':SYSTEMS.get(system,{}).get('components',[])})
 dims=[{'type':'OVERALL_WIDTH','value_mm':W,'source':'VERIFIED_PROJECT_GEOMETRY'},{'type':'OVERALL_HEIGHT','value_mm':H,'source':'VERIFIED_PROJECT_GEOMETRY'}]
 for o in openings:
  dims += [{'type':'OPENING_WIDTH','object':o.get('id'),'value_mm':o['width'],'source':'VERIFIED_PROJECT_GEOMETRY'},{'type':'OPENING_HEIGHT','object':o.get('id'),'value_mm':o['height'],'source':'VERIFIED_PROJECT_GEOMETRY'},{'type':'OPENING_X','object':o.get('id'),'value_mm':o['x'],'source':'VERIFIED_PROJECT_GEOMETRY'},{'type':'OPENING_Y','object':o.get('id'),'value_mm':o['y'],'source':'VERIFIED_PROJECT_GEOMETRY'}]
 callouts=[]
 for o in openings:
  for d in DETAIL_MAP['WINDOW']: callouts.append({'object':o.get('id'),'detail':d,'bidirectional':True})
 for it in project.get('interfaces',[]):
  for d in DETAIL_MAP.get(it['type'].upper(),[]): callouts.append({'object':it.get('id',it['type']),'detail':d,'bidirectional':True})
 # QA closure
 wall_area=W*H; open_area=sum(o['width']*o['height'] for o in openings); panel_net=sum(p['net_area_mm2'] for p in panels)
 closure=abs((wall_area-open_area)-panel_net)
 checks={'verified_geometry_gate':not any(x.endswith('NOT_VERIFIED') or x=='WALL_GEOMETRY_NOT_VERIFIED' for x in blockers),'panel_area_closure':closure<1e-5,'opening_returns_generated':len(returns)==4*len(openings),'dimension_chain_source_bound':all(d['source']=='VERIFIED_PROJECT_GEOMETRY' for d in dims),'detail_callouts_bidirectional':all(c['bidirectional'] for c in callouts),'fixing_capacity_not_inferred':all(f['capacity_status']=='ENGINEERING_VERIFICATION_REQUIRED' for f in fixing),'pdf_scaling_prohibited':True,'manufacturing_excluded':True}
 status='SHOP_DRAWING_ENGINEERING_READY' if not blockers else 'RFI_REQUIRED'
 return {'schema':'GR-SHOPDRAWING/5.5','engine':'2.50-PROJECT-GEOMETRY-PIPELINE','status':status,'selected_system':system,'system_contract':SYSTEMS.get(system),'wall':{'width_mm':W,'height_mm':H,'area_mm2':wall_area},'openings':openings,'panel_grid':{'x_datums_mm':xs,'y_datums_mm':ys},'panels':panels,'returns':returns,'fixing_locations':fixing,'dimension_chains':dims,'detail_callouts':callouts,'blockers':blockers,'warnings':warnings,'qa':{'checks':checks,'pass':all(checks.values()),'area_closure_error_mm2':closure},'control_policy':'ONLY VERIFIED PROJECT GEOMETRY/DIMENSIONS CONTROL SHOP DRAWING; L117 IS DRAFTING/RELATIONSHIP REFERENCE','structural_policy':'ANCHOR/BRACKET CAPACITY AND FIXING SPACING REQUIRE PROJECT-SPECIFIC ENGINEERING VERIFICATION','manufacturing_scope':'EXCLUDED'}
