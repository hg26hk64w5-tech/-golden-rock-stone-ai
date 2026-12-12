"""External wall planning rules. Millimetres throughout; never infer fabrication details."""
import math
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from connection_rules import Connection, resolve_connection

WORKFLOW = ['Scope', 'Internal/External', 'Area/Element', 'Installation System', 'Material', 'Panelization', 'Fixing Details', 'Shop Drawing', 'Cutting List', 'Quantity Takeoff', 'RFI']
SYSTEMS = {
    'L': {'label': 'L-Bracket SS316 50mm', 'nominal_mm': 50},
    'Z': {'label': 'Z-Bracket SS316 70mm', 'nominal_mm': 70},
    'OMEGA': {'label': 'Omega SS316 70mm', 'nominal_mm': 70},
    'U': {'label': 'U-Channel 41×41×41mm', 'channel_mm': [41,41,41], 'support_face_from_wall_mm': 110},
}

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)

class Slab(Strict):
    width_mm: float = Field(gt=0)
    height_mm: float = Field(gt=0)

class MaterialSelection(Strict):
    name: str = Field(min_length=1)
    slabs: list[Slab] = Field(default_factory=list, max_length=100)
    # Required: no assumed 20mm. Missing -> RFI 'material.thickness_mm' and no panels/drawing.
    thickness_mm: float | None = Field(default=None, gt=0)
    min_panel_width_mm: float | None = Field(default=None, gt=0)
    max_panel_width_mm: float | None = Field(default=None, gt=0)
    kerf_mm: float | None = Field(default=None, ge=0)
    edge_trim_mm: float | None = Field(default=None, ge=0)

class Survey(Strict):
    # Signed coordinates on one outward normal, relative to a common datum.
    wall_offsets_mm: list[float] = Field(default_factory=list, max_length=10000)
    datum: str | None = None
    cavity_mm: float | None = Field(default=None, gt=0)
    cavity_reference: Literal['waterproofing_face', 'insulation_face'] | None = None
    final_stone_face_mm: float | None = None
    bracket_projection_mm: float | None = Field(default=None, gt=0)
    projection_approved: bool = False
    adjustment_capacity_mm: float | None = Field(default=None, ge=0)

class ChannelLayout(Strict):
    x_positions_mm: list[float] = Field(max_length=1000)
    base_y_mm: float = 0
    large_bracket_levels_mm: list[float] = Field(max_length=4)
    small_bracket_levels_mm: list[float] = Field(max_length=4)

class BracketLayout(Strict):
    # L/Z/Omega point-fixing systems attach at each panel's corners using the offsets
    # already collected in Fixing Details (fixing_top/bottom/side_offset_mm) -- no new
    # coordinates are needed for the usual 4-point case. A 3-point arrangement drops one
    # corner, and which side keeps the pair is a real engineering choice with no safe
    # default, so it must be stated explicitly, the same way channel_layout never
    # infers quarter-point channel positions.
    three_point_side: Literal['top','bottom'] | None = None

class WallModule(Strict):
    preferred_min_mm: float = Field(default=800, gt=0)
    preferred_max_mm: float = Field(default=1000, gt=0)
    preferred_columns: int | None = Field(default=None, gt=0, le=1000)
    channel_edge_offset_mm: float | None = Field(default=None, gt=0)
    start_boundary: Literal['corner','door','window','wall_end'] = 'corner'
    end_boundary: Literal['corner','door','window','wall_end'] = 'wall_end'
    opening_return_mm: float | None = Field(default=None, gt=0)

class PlanRequest(Strict):
    connection: Connection = Field(default_factory=Connection)
    channel_layout: ChannelLayout | None = None
    bracket_layout: BracketLayout | None = None
    wall_module: WallModule | None = None
    scope: str = 'Stone Works'
    environment: Literal['External','Internal'] = 'External'
    element: str = 'Wall Cladding'
    zone: str = 'Zone 1'
    system: Literal['L','Z','OMEGA','U'] | None = None
    u_channel_count: int | None = Field(default=None, gt=0, le=1000000, strict=True)
    width_mm: float | None = Field(default=None, gt=0, le=1000000)
    height_mm: float | None = Field(default=None, gt=0, le=1000000)
    dimensions_verified: bool = False
    material: MaterialSelection | None = None
    material_type: Literal['Travertine','Limestone'] | None = None
    material_weight_kg_m2: float | None = Field(default=None, gt=0)
    stone_density_kg_m3: float | None = Field(default=None, gt=0)
    building_height_m: float | None = Field(default=None, gt=0)
    wind_pressure_kpa: float | None = Field(default=None, gt=0)
    building_irregular: bool = False
    wind_tunnel_completed: bool = False
    substrate_type: str | None = None
    anchor_capacity_kn: float | None = Field(default=None, gt=0)
    fixing_spacing_mm: float | None = Field(default=None, gt=0)
    allowable_deflection_mm: float | None = Field(default=None, gt=0)
    rock_wool: bool = False
    waterproofing: Literal['MasterSeal 550','Sika','approved equivalent'] = 'MasterSeal 550'
    joints_requested: bool = False
    joint_mm: float | None = Field(default=None, ge=0)
    corner: Literal['45° mitre','5mm then 45° Bird’s Mouth'] = '45° mitre'
    stone_fixings_per_piece: Literal[3,4] | None = None
    stone_fixing_type: Literal['flat_bolt','L_angle','pin','L_bracket','Z_bracket','Omega_bracket','U_channel'] | None = None
    detail_profile: Literal['external_standard_20mm','project_option2_25mm','project_custom_30mm'] = 'external_standard_20mm'
    horizontal_joint_mm: float | None = Field(default=None, ge=0)
    vertical_joint_mm: float | None = Field(default=None, ge=0)
    parapet_groove_width_mm: float | None = Field(default=None, gt=0)
    parapet_groove_depth_mm: float | None = Field(default=None, gt=0)
    corner_machine_cut_mm: float | None = Field(default=None, gt=0)
    groove_width_mm: float | None = Field(default=None, gt=0)
    groove_depth_mm: float | None = Field(default=None, gt=0)
    detail_types: list[Literal['elevation','window_side','wall_corner','typical_crown','roof_balustrade_crown']] = Field(default_factory=lambda: ['elevation','window_side','wall_corner','typical_crown','roof_balustrade_crown'], max_length=20)
    survey: Survey = Field(default_factory=Survey)
    fabrication: dict[str, float | None] = Field(default_factory=dict)
    fabrication_approved: bool = False
    conflicts: list[str] = Field(default_factory=list)

FABRICATION_FIELDS = ['bracket_thickness_mm', 'anchor_diameter_mm', 'anchor_embedment_mm', 'hole_diameter_mm', 'pin_length_mm', 'pin_edge_distance_mm', 'fixing_top_offset_mm', 'fixing_bottom_offset_mm', 'fixing_side_offset_mm', 'corner_return_mm']

def plan(p: PlanRequest):
    rfis = []
    def rfi(field, message):
        rfis.append({'id': f'RFI-{len(rfis)+1:03d}', 'field':field, 'status':'RFI_REQUIRED', 'message':message})
    if p.environment != 'External' or p.element != 'Wall Cladding':
        rfi('scope', 'Only External Wall Cladding is implemented in this release.')
    for conflict in p.conflicts:
        rfi('conflicts', conflict)
    if not p.system: rfi('system', 'Client must select the installation system.')
    if not p.width_mm or not p.height_mm or not p.dimensions_verified:
        rfi('dimensions', 'Verified wall width and height are required.')
    if not p.material or not p.material.name.strip() or not p.material.slabs:
        rfi('material', 'Select material and available slab sizes before panelization.')
    if p.material_type is not None and p.material_weight_kg_m2 is None:
        rfi('material_weight_kg_m2', f'Enter the approved stone weight (kg/m²) for {p.material_type}; it is never assumed.')
    if p.material and p.material.thickness_mm is None:
        rfi('material.thickness_mm', 'Enter the stone thickness from the approved material/detail; it is never assumed.')
    elif p.material and p.material.thickness_mm != 20:
        if not ((p.detail_profile == 'project_option2_25mm' and p.material.thickness_mm == 25) or (p.detail_profile == 'project_custom_30mm' and p.material.thickness_mm == 30)):
            rfi('material.thickness_mm', 'Stone thickness conflicts with the selected detail profile.')
    profile = {'external_standard_20mm': {'label':'External standard - 20mm stone','stone_thickness_mm':20,'horizontal_joint_mm':0,'vertical_joint_mm':0}, 'project_option2_25mm': {'label':'Project Option 2 - 25mm stone with grooves','stone_thickness_mm':25,'horizontal_joint_mm':5,'vertical_joint_mm':2}, 'project_custom_30mm': {'label':'Project-specific - 30mm stone','stone_thickness_mm':30,'horizontal_joint_mm':0,'vertical_joint_mm':0}}[p.detail_profile]
    # Echo the profile thickness only once the stone thickness was actually supplied.
    stone_t = profile['stone_thickness_mm'] if p.material is not None and p.material.thickness_mm is not None else None
    if p.detail_profile == 'project_option2_25mm':
        if p.material is None or p.material.thickness_mm != 25: rfi('detail_profile.material', 'Project Option 2 requires 25mm stone.')
        if p.horizontal_joint_mm != 5: rfi('horizontal_joint_mm', 'Project Option 2 requires 5mm horizontal joints.')
        if p.vertical_joint_mm != 2: rfi('vertical_joint_mm', 'Project Option 2 requires 2mm vertical joints.')
        if p.parapet_groove_width_mm not in (20,): rfi('parapet_groove_width_mm', 'Project Option 2 parapet groove width is 20mm.')
        if p.parapet_groove_depth_mm not in (5,10): rfi('parapet_groove_depth_mm', 'Project Option 2 parapet groove depth must be 5mm or 10mm by detail.')
        if p.corner_machine_cut_mm != 5: rfi('corner_machine_cut_mm', 'Project Option 2 corner machine cut is 5mm.')
        if p.groove_width_mm != 10 or p.groove_depth_mm != 10: rfi('groove', 'Project Option 2 groove is 10mm × 10mm and requires approved mockup glue.')
    else:
        if p.horizontal_joint_mm not in (None,0): rfi('horizontal_joint_mm', 'The standard profile defaults to no joints unless the project requests them.')
    if p.detail_profile == 'project_custom_30mm':
        if p.material is None or p.material.thickness_mm != 30: rfi('detail_profile.material', 'The 30mm profile requires 30mm stone.')
        if p.horizontal_joint_mm is None: rfi('horizontal_joint_mm', 'Enter the approved horizontal joint for the 30mm project profile.')
        if p.vertical_joint_mm is None: rfi('vertical_joint_mm', 'Enter the approved vertical joint for the 30mm project profile.')
    if p.material and p.material.min_panel_width_mm is not None and p.material.max_panel_width_mm is not None and p.material.min_panel_width_mm > p.material.max_panel_width_mm:
        rfi('material.panel_width_limits', 'Minimum panel width exceeds material maximum.')
    if p.joints_requested and (p.joint_mm is None or p.joint_mm <= 0):
        rfi('joint_mm', 'Project-requested joints need an explicit positive dimension.')
    if not p.joints_requested and p.joint_mm not in (None,0):
        rfi('joint_mm', 'Joint dimension conflicts with no-joints default.')
    joint = (p.joint_mm or 0) if p.joints_requested else profile['horizontal_joint_mm']
    for field in FABRICATION_FIELDS:
        value = p.fabrication.get(field)
        if field == 'bracket_thickness_mm' and value is None:
            continue  # Confirmed client dimension: 3mm; no guessed anchor geometry.
        if value is None or not math.isfinite(value) or value <= 0:
            rfi('fabrication.'+field, 'Missing or invalid fabrication dimension; obtain approved detail.')
    for field in p.fabrication:
        if field not in FABRICATION_FIELDS: rfi('fabrication.'+field, 'Unrecognized fabrication dimension; clarify its meaning.')
    if not p.fabrication_approved: rfi('fabrication_approved', 'Fixing layout, anchors, corner geometry and structural suitability require approved detail.')
    connection = resolve_connection(p, rfi)
    s = p.survey
    setting = None
    if not s.wall_offsets_mm or not s.datum or not s.datum.strip():
        rfi('survey', 'Survey points and a common datum with positive outward normal are required.')
    if s.cavity_mm is not None or s.cavity_reference is not None:
        rfi('survey.cavity_mm' if s.cavity_mm is not None else 'survey.cavity_reference', 'Legacy cavity input is superseded. Confirm connection dimensions from the structural wall face; insulation is inside that distance.')
    if s.wall_offsets_mm:
        closest = max(s.wall_offsets_mm)
        deviation = closest-min(s.wall_offsets_mm)
        def absolute(value):
            return closest + value if value is not None else None
        face = absolute(connection['final_stone_face_from_wall_mm'])
        setting = {'datum':s.datum, 'closest_wall_point_mm':closest, 'wall_deviation_mm':deviation, 'final_stone_face_mm':face, 'support_face_mm':absolute(connection['support_face_from_wall_mm']), 'stone_back_mm':absolute(connection['stone_back_from_wall_mm']), 'reference':'structural_wall_face', 'uniform_bracket_projection_mm':s.bracket_projection_mm, 'zone':p.zone, 'system':p.system}
        if face is not None and s.final_stone_face_mm is not None and abs(s.final_stone_face_mm-face) > 0.01:
            rfi('survey.final_stone_face_mm', 'Requested final face conflicts with closest wall point and build-up.')
        if s.adjustment_capacity_mm is None or s.adjustment_capacity_mm < deviation:
            rfi('survey.adjustment_capacity_mm', 'Approved adjustment capacity must accommodate wall deviation without varying bracket projection.')
    if s.bracket_projection_mm is None or not s.projection_approved:
        rfi('survey.bracket_projection_mm', 'Approve one uniform bracket projection for this system/zone; do not derive it from nominal bracket size.')
    panels, layout = [], None
    m = p.material
    if m and (m.kerf_mm is None or m.edge_trim_mm is None):
        rfi('material.cutting_allowances', 'Confirm saw kerf and slab edge trim before cutting optimization.')
    can_panelize = (p.environment == 'External' and p.element == 'Wall Cladding' and p.width_mm and p.height_mm and p.dimensions_verified and m and m.slabs and m.thickness_mm is not None and m.kerf_mm is not None and m.edge_trim_mm is not None)
    if can_panelize:
        choices = []
        for index, slab in enumerate(m.slabs):
            usable_w = slab.width_mm-2*m.edge_trim_mm-m.kerf_mm
            usable_h = min(700, slab.height_mm-2*m.edge_trim_mm-m.kerf_mm)
            if m.max_panel_width_mm is not None: usable_w = min(usable_w,m.max_panel_width_mm)
            if p.wall_module:
                usable_w = min(usable_w, p.wall_module.preferred_max_mm)
            if usable_w <= 0 or usable_h <= 0: continue
            cols = max(1,math.ceil((p.width_mm+joint)/(usable_w+joint)))
            if p.wall_module and p.wall_module.preferred_columns:
                cols = p.wall_module.preferred_columns
            rows = max(1,math.ceil((p.height_mm+joint)/(usable_h+joint)))
            w = (p.width_mm-(cols-1)*joint)/cols
            h = (p.height_mm-(rows-1)*joint)/rows
            if w <= 0 or h <= 0 or (m.min_panel_width_mm is not None and w < m.min_panel_width_mm): continue
            if w > usable_w + 0.000001: continue
            if p.wall_module and (p.wall_module.preferred_min_mm > p.wall_module.preferred_max_mm or w < p.wall_module.preferred_min_mm): continue
            # Equal redistribution avoids narrow end strips. No fixed minimum width.
            choices.append((cols*rows,-w,index,cols,rows,w,h))
        if not choices: rfi('panelization', 'No layout fits the material slab sizes and selected material limits.')
        else:
            count,_,index,cols,rows,w,h = min(choices)
            if count > 10000: rfi('panelization', 'More than 10,000 panels; split into smaller zones.')
            else:
                layout = {'columns':cols,'rows':rows,'panel_width_mm':w,'panel_height_mm':h,'slab_index':index,'method':'Equalized grid: minimize panel count, then maximize width; grain direction preserved; no slab nesting claim.'}
                top = p.fabrication.get('fixing_top_offset_mm')
                bottom = p.fabrication.get('fixing_bottom_offset_mm')
                side = p.fabrication.get('fixing_side_offset_mm')
                if top is not None and bottom is not None and top+bottom >= h:
                    rfi('fabrication.fixing_offsets', 'Top and bottom offsets overlap or exceed panel height.')
                if side is not None and 2*side >= w:
                    rfi('fabrication.fixing_side_offset_mm', 'Opposing side offsets overlap or exceed panel width.')
                for row in range(rows):
                    for col in range(cols):
                        panels.append({'id':f'P{row+1}-{col+1}','x_mm':col*(w+joint),'y_mm':row*(h+joint),'width_mm':w,'height_mm':h,'thickness_mm':profile['stone_thickness_mm']})
    fixing = {'pin_diameter_mm':5,'pin_embedment_mm':connection['embedment_mm'],'metal_thickness_mm':3,'screw_projection_mm':connection['screw_projection_mm'],'uniform_projection_per':'system/zone'}
    if p.stone_fixings_per_piece is None:
        rfi('stone_fixings_per_piece', 'Select 3 or 4 flat bolts, L-angles or pins per stone piece.')
    if p.stone_fixing_type is None:
        rfi('stone_fixing_type', 'Select the approved stone fixing type: flat bolt, L-angle or pin.')
    fixing['stone_fixings_per_piece'] = p.stone_fixings_per_piece
    fixing['stone_fixing_type'] = p.stone_fixing_type
    angle_map = {'L_bracket':3,'Z_bracket':4,'Omega_bracket':4,'U_channel':4}
    fixing['angles_per_stone_piece'] = angle_map.get(p.stone_fixing_type)
    if p.stone_fixing_type in angle_map and p.stone_fixings_per_piece is not None and p.stone_fixings_per_piece != angle_map[p.stone_fixing_type]:
        rfi('stone_fixings_per_piece', f'{p.stone_fixing_type} requires {angle_map[p.stone_fixing_type]} angles per stone piece.')
    if p.system == 'U':
        fixing.update({'channels_per_stone_piece':2,'u_channel_length_m':2.8,'u_channel_length_mm':2800,'large_brackets':{'count':4,'size_mm':[100,100],'positions':'2 top + 2 bottom per U-Channel'},'small_reverse_brackets':{'count':4,'size_mm':[50,100],'positions':'between large brackets per U-Channel'}})
        fixing['large_brackets_per_stone_piece'] = 8
        fixing['small_reverse_brackets_per_stone_piece'] = 8
        fixing['anchors_per_bracket'] = 4
        fixing['anchor_system'] = 'Fischer anchor with epoxy injection to seal/isolate each drilled hole'
        fixing['anchors_per_stone_piece'] = 64
        fixing['u_channel_length_per_stone_piece_m'] = 5.6
        fixing['quantity_basis'] = '2 U-Channel pieces per stone piece, each 2.8m long; each channel uses 4 large and 4 small reverse brackets (8 + 8 per stone piece)'
        if p.u_channel_count is None:
            rfi('u_channel_count', 'Enter verified total U-Channel pieces: each stone piece requires 2 channels, with 4 large and 4 small reverse brackets per channel.')
    elif p.system:
        rfi('fixing.count', 'Confirm bracket quantity and arrangement for the selected L/Z/Omega system.')
    u_channel_detail = None
    if p.system == 'U':
        u_channel_detail = {
            'status': 'PRELIMINARY — NOT FOR FABRICATION',
            'sheet_title': 'Separate U-Channel fixing detail',
            'channel_section': {'profile': 'U-Channel SS316', 'size_mm': [41, 41, 41], 'length_m': 2.8, 'metal_thickness_mm':3, 'support_face_from_wall_mm': connection['support_face_from_wall_mm'], 'stone_thickness_mm': stone_t},
            'insulation': {'type': 'Rock Wool', 'thickness_mm': 50, 'included_when_selected': p.rock_wool},
            'bracket_schedule': [
                {'type': 'Large bracket', 'size_mm': [100,100], 'quantity_per_channel': 4, 'positions': '2 top + 2 bottom'},
                {'type': 'Small reverse bracket', 'size_mm': [50,100], 'quantity_per_channel': 4, 'positions': 'equally distributed between large brackets'},
            ],
            'anchor_detail': {'anchor': 'Fischer', 'anchors_per_bracket': 4, 'hole_sealing': 'Epoxy injection at each drilled hole', 'pin_diameter_mm': 5, 'pin_embedment_mm': connection['embedment_mm']},
            'panel_relation': '2 U-Channels per stone piece; 4 large + 4 small brackets per channel',
            'sections': ['U-channel vertical section', 'top bracket section', 'bottom bracket section', 'reverse bracket section', 'stone-to-channel interface', 'waterproofing and Rock Wool build-up'],
            'corner_intersection': {'projection_mm': 110, 'projection_m': 0.11, 'requirement': 'Required 110mm projection at the meeting point of corner returns.'},
            'notes': ['Keep bracket projection uniform by system/zone.', 'Corner intersection projection is fixed at 110mm (11cm) and must be shown at every applicable corner return.', 'Confirm substrate, anchor capacity, edge distances and final spacing by engineer.', 'This sheet is separate from the stone panel elevation and is not for fabrication.']
        }
    quantities = None
    if p.system == 'U' and p.u_channel_count is not None:
        total_brackets = 8*p.u_channel_count
        quantities = {'u_channel_pieces':p.u_channel_count,'u_channel_length_m':round(2.8*p.u_channel_count,3),'large_brackets':4*p.u_channel_count,'small_reverse_brackets':4*p.u_channel_count,'total_brackets':total_brackets,'fischer_anchors':4*total_brackets,'anchor_system':'Fischer anchor + epoxy injection at each drilled hole'}
    fixing_layout = []
    if p.system == 'U' and p.channel_layout is None:
        rfi('channel_layout', 'Explicit channel and bracket coordinates are required. Quarter-point placement is not an engineered layout.')
    status = 'RFI_REQUIRED' if rfis else 'REVIEW_REQUIRED'
    area = p.width_mm*p.height_mm/1e6 if p.width_mm and p.height_mm and p.dimensions_verified else None
    detail_sheet = {'status':'PRELIMINARY — NOT FOR FABRICATION','profile':profile['label'],'sheet_title':'External cladding pattern drawings','detail_numbers':{name:i+1 for i,name in enumerate(p.detail_types)},'details':p.detail_types,'notes':['Do not scale; use written dimensions only.','All dimensions in millimetres; levels in metres.','Verify site dimensions before production.','Coordinate discrepancies between drawings, specification and BOQ with the designer.','Window side, wall corner, typical crown and roof balustrade crown require approved fixing and waterproofing details.','PRELIMINARY: Engineer to verify applicable Dubai Municipality and authority requirements. Compliance is not certified; not for fabrication.'],'profile_dimensions':{'stone_thickness_mm':stone_t,'horizontal_joint_mm':p.horizontal_joint_mm if p.detail_profile == 'project_option2_25mm' else joint,'vertical_joint_mm':p.vertical_joint_mm,'parapet_groove_width_mm':p.parapet_groove_width_mm,'parapet_groove_depth_mm':p.parapet_groove_depth_mm,'corner_machine_cut_mm':p.corner_machine_cut_mm,'groove_width_mm':p.groove_width_mm,'groove_depth_mm':p.groove_depth_mm,'glue_mockup_required':p.detail_profile == 'project_option2_25mm'}}
    rules = {'detail_profile':p.detail_profile,'stone_thickness_mm':stone_t,'max_panel_height_mm':700,'minimum_panel_width_mm':m.min_panel_width_mm if m else None,'joint_mm':joint,'vertical_joint_mm':p.vertical_joint_mm,'corner':p.corner,'corner_intersection_projection_mm':110,'material_type':p.material_type,'material_weight_kg_m2':p.material_weight_kg_m2,'waterproofing':{'type':'cementitious','product':p.waterproofing,'coats':2,'coat_thickness_mm':2,'total_mm':4},'rock_wool_mm':50 if p.rock_wool else 0,'engineering_notice':'PRELIMINARY: Engineer to verify applicable Dubai Municipality and authority requirements. Compliance is not certified; not for fabrication.'}
    if p.system == 'U':
        rules.update({'u_channels_per_stone_piece':2,'u_channel_length_m':2.8,'u_channel_length_per_stone_piece_m':5.6,'large_brackets_per_stone_piece':8,'small_reverse_brackets_per_stone_piece':8,'fischer_anchors_per_bracket':4,'fischer_anchors_per_stone_piece':64})
    rules['connection_geometry'] = connection
    engineering_checklist = [
        {'id':'ENG-01','item':'Substrate description, strength and anchor zones','status':'RFI_REQUIRED'},
        {'id':'ENG-02','item':'Stone weight, wind load, pull-out, shear and deflection checks','status':'RFI_REQUIRED'},
        {'id':'ENG-03','item':'Building movement, expansion and thermal joint coordination','status':'RFI_REQUIRED'},
        {'id':'ENG-04','item':'Waterproofing continuity, flashings, drips, weeps and drainage','status':'REVIEW_REQUIRED'},
        {'id':'ENG-05','item':'Rock Wool classification, retention and cavity fire barriers','status':'RFI_REQUIRED'},
        {'id':'ENG-06','item':'Window and door head, sill/threshold and jamb terminations','status':'RFI_REQUIRED'},
        {'id':'ENG-07','item':'Stone tolerances, channel alignment and installation tolerances','status':'RFI_REQUIRED'},
        {'id':'ENG-08','item':'Vein/grain direction, bookmatch sequence and extra waste','status':'REVIEW_REQUIRED'},
        {'id':'ENG-09','item':'Material certificates and compatibility of anchors, epoxy and sealants','status':'RFI_REQUIRED'},
        {'id':'ENG-10','item':'Approved mockup, method statement, ITP and hold points','status':'RFI_REQUIRED'},
        {'id':'ENG-11','item':'MEP, glazing, doors, roof, balustrade and lightning protection coordination','status':'RFI_REQUIRED'},
        {'id':'ENG-12','item':'Revision history, engineer comments, as-built and maintenance access','status':'REVIEW_REQUIRED'},
    ]
    result = {'status':status,'fabrication_released':False,'workflow':WORKFLOW,'zone':p.zone,'system':SYSTEMS.get(p.system),'rules':rules,'engineering_checklist':engineering_checklist,'setting_out':setting,'fixing_details':fixing,'fixing_layout':fixing_layout,'layout':layout,'shop_drawing':{'status':'PRELIMINARY — NOT FOR FABRICATION','panels':panels,'detail_sheet':detail_sheet,'fixing_layout':fixing_layout,'engineering_checklist':engineering_checklist,'u_channel_detail':u_channel_detail},'detail_sheet':detail_sheet,'u_channel_detail':u_channel_detail,'cutting_list':{'status':'PRELIMINARY — NOT FOR FABRICATION','items':panels},'quantity_takeoff':{'status':'PRELIMINARY','gross_wall_m2':area,'stone_net_m2':sum(x['width_mm']*x['height_mm'] for x in panels)/1e6 if panels else None,'panel_count':len(panels),'waterproofing_m2':area,'waterproofing_coat_m2':2*area if area is not None else None,'rock_wool_m2':area if p.rock_wool else 0,'bracket_count':quantities,'slabs_required':None,'stone_order_m2':None,'slab_waste_m2':None,'slab_yield_pct':None,'note':'Gross rectangular zone; openings and fixing quantities require project details. Slab quantities come from slab_plan (guillotine cuts, no rotation) and exclude defects and vein matching.'},'rfis':rfis}

    # Slab cutting plan (SLAB_PLAN_SPEC.md): how many slabs to order and how much is waste.
    result['slab_plan'] = None
    if panels and layout is not None:
        from slab_nesting import nest
        slab = m.slabs[layout['slab_index']]
        slab_plan = nest(panels, slab.width_mm, slab.height_mm, kerf_mm=m.kerf_mm, trim_mm=m.edge_trim_mm)
        for u in slab_plan['unplaced']:
            rfi('slab_plan.'+u['id'], f"{u['id']} ({u['width_mm']:g} x {u['height_mm']:g}) does not fit the trimmed slab; confirm slab size or panel module.")
        result['slab_plan'] = slab_plan
        result['quantity_takeoff'].update(slabs_required=slab_plan['slabs_required'], stone_order_m2=slab_plan['stone_order_m2'],
                                          slab_waste_m2=slab_plan['waste_m2'], slab_yield_pct=slab_plan['yield_pct'])

    # Openings are dimensioned from the architectural return, then extended to the
    # finished stone face. Never silently add a 70mm example: the return is a
    # project input and remains RFI_REQUIRED until surveyed.
    boundary = p.wall_module.end_boundary if p.wall_module else None
    if boundary in ('door','window'):
        ret = p.wall_module.opening_return_mm
        if ret is None:
            rfi('termination.opening_return_mm', 'Enter the verified architectural opening return (for example 70mm) before sizing the closure stone.')
        result['termination_detail'] = {'boundary':boundary, 'architectural_return_mm':ret,
            'additional_to_finished_face_mm': connection['final_stone_face_from_wall_mm'],
            'closure_stone_width_rule':'architectural return + distance from return/structural wall to finished stone face',
            'status':'RFI_REQUIRED' if ret is None or connection['final_stone_face_from_wall_mm'] is None else 'REVIEW_REQUIRED',
            'sections':['opening jamb closure','head closure','sill/threshold closure'],
            'note':'Return dimension is taken from the project drawing/survey; verify frame, sealant, drip and waterproofing continuity.'}
    else:
        result['termination_detail'] = None




    result['connection_geometry'] = connection
    from drawing_engine import build_drawings
    drawing = build_drawings(p, result)
    for issue in drawing['rfis']:
        rfi(issue['field'], issue['message'])
    if p.wall_module and layout:
        result['wall_module'] = {
            'start_boundary':p.wall_module.start_boundary, 'end_boundary':p.wall_module.end_boundary,
            'columns':layout['columns'], 'panel_width_mm':layout['panel_width_mm'],
            'channel_lines':2*layout['columns'], 'channel_edge_offset_mm':p.wall_module.channel_edge_offset_mm,
            'note':'Two channel lines per horizontal stone bay. Vertical stock pieces/continuity and openings require separate verification.'}
    else:
        result['wall_module'] = None
    result['drawing_package'] = drawing
    result['status'] = 'RFI_REQUIRED' if rfis else 'REVIEW_REQUIRED'
    return result
