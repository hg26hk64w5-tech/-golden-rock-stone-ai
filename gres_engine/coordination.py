"""Source-bound coordination RFIs. Draft annotations, never structural design."""
import hashlib
import math

REQUIREMENTS = {
    'WINDOW': ('joint_mm', 'frame_offset_mm', 'return_depth_mm', 'sealant', 'waterproofing'),
    'DOOR': ('joint_mm', 'frame_offset_mm', 'return_depth_mm', 'threshold_level_mm', 'sealant'),
    'GLASS': ('joint_mm', 'frame_offset_mm', 'movement_mm', 'sealant', 'waterproofing'),
    'MATERIAL_TRANSITION': ('joint_mm', 'adjacent_thickness_mm', 'movement_mm', 'edge_finish'),
}

def _plain(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 160 and all(32 <= ord(c) <= 126 and c not in '\\{}' for c in value)


def _usable(field, datum):
    if not isinstance(datum, dict) or datum.get('verified') is not True or not _plain(datum.get('source')):
        return False
    value = datum.get('value')
    if field.endswith('_mm'):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or datum.get('unit') != 'mm':
            return False
        return value >= 0 or field in ('frame_offset_mm', 'threshold_level_mm')
    return _plain(value)


def build_register(raw):
    """IDs derive from object identity, not list order or revision. Missing values remain missing."""
    records = []
    seen = set()
    offsets = {}
    cursor = 0
    for wall in sorted(raw['walls'], key=lambda w: w['elevation']):
        offsets[wall['id']] = cursor
        cursor += wall['width'] + 2000
        for opening in wall.get('openings', []):
            key = (wall['id'], opening['id'])
            if key in seen:
                raise ValueError('Duplicate coordination object identity')
            seen.add(key)
            kind = opening.get('kind', 'OPENING')
            if not _plain(kind):
                raise ValueError('Opening kind requires plain English/ASCII text')
            kind = kind.upper()
            detail = opening.get('termination', {})
            if not isinstance(detail, dict):
                raise ValueError('termination must be an object')
            fields = REQUIREMENTS.get(kind, ())
            missing = [f for f in fields if not _usable(f, detail.get(f))]
            if not fields:
                missing = ['interface_type']
            token = hashlib.sha256((raw['id']+'\0'+wall['id']+'\0'+opening['id']).encode()).hexdigest()[:12].upper()
            records.append(dict(id='RFI-'+token, wall_id=wall['id'], opening_id=opening['id'],
                kind=kind, fixing_system=wall['fixing_system'], missing=missing,
                status='OPEN' if missing else 'COORDINATED_DRAFT',
                x_mm=offsets[wall['id']]+opening['x']+opening['width']/2,
                y_mm=opening['y']+opening['height']/2,
                values={f:detail[f] for f in fields if _usable(f, detail.get(f))}))
    records.sort(key=lambda r:r['id'])
    return dict(schema='GRES-COORDINATION/1', records=records,
                open_count=sum(r['status']=='OPEN' for r in records),
                note='Opening interfaces only. Coordinated data is not detail or engineering approval.')


def add_section_rfis(register, detail_package):
    """Attach the generated section holds without changing the opening-level RFI status."""
    records = register['records']
    records_by_opening = {(r['wall_id'], r['opening_id']): r for r in records}
    for record in records:
        record['section_rfis'] = []
    register['corner_rfis'] = []
    register['wall_rfis'] = []
    for detail in detail_package['details']:
        if detail['status'] == 'RFI_REQUIRED' and detail['side'] in ('WALL_BASE', 'WALL_CROWN', 'TYPICAL_VERTICAL', 'TYPICAL_HORIZONTAL', 'MOVEMENT_JOINT', 'EDGE_FIXING', 'FIRE_STOP', 'SYSTEM_JUNCTION'):
            register['wall_rfis'].append(dict(detail_id=detail['id'], wall_id=detail['wall_id'],
                side=detail['side'], missing=list(detail['missing'])))
        elif detail['status'] == 'RFI_REQUIRED' and detail['side'] in ('WALL_CORNER', 'INTERNAL_CORNER'):
            register['corner_rfis'].append(dict(detail_id=detail['id'], wall_id=detail['wall_id'],
                corner_id=detail['opening_id'], missing=list(detail['missing'])))
        elif detail['status'] == 'RFI_REQUIRED' and (detail['wall_id'], detail['opening_id']) not in records_by_opening:
            register['wall_rfis'].append(dict(detail_id=detail['id'], wall_id=detail['wall_id'],   # wall-level details
                side=detail['side'], missing=list(detail['missing'])))
        elif detail['status'] == 'RFI_REQUIRED':
            record = records_by_opening[detail['wall_id'], detail['opening_id']]
            record['section_rfis'].append(dict(
                detail_id=detail['id'], side=detail['side'], missing=list(detail['missing']),
            ))
    register['section_rfi_count'] = sum(len(r['section_rfis']) for r in records) + len(register['corner_rfis']) + len(register['wall_rfis'])


def annotate(doc, register, info=None):
    """Actual opening positions in model space; paginated English RFI schedule in paper space."""
    if 'GR-RFI-MISSING' not in doc.layers:
        doc.layers.add('GR-RFI-MISSING', color=6)
    layer = {'layer':'GR-RFI-MISSING'}
    m = doc.modelspace()
    pending = [r for r in register['records'] if r['status']=='OPEN']
    for r in pending:
        x,y=r['x_mm'],r['y_mm']
        m.add_circle((x,y),65,dxfattribs=layer)
        m.add_line((x+65,y),(x+180,y+180),dxfattribs=layer)
        m.add_text(r['id'],dxfattribs={**layer,'height':28,'insert':(x+180,y+180)})
    # 11 rows per A3 page keep the list clear of the title block (bottom right, ISO 7200)
    from project_details import _a3_title_block
    for page,start in enumerate(range(0,len(pending),11),1):
        layout=doc.layouts.new(f'RFI-{page:02d}')
        layout.page_setup(size=(420,297),margins=(10,10,10,10))
        _a3_title_block(layout,{'sheet_info':info or {}},'MISSING COORDINATION DATA (RFI)','-')
        layout.add_text('DRAFT - MISSING COORDINATION DATA',dxfattribs={**layer,'height':5,'insert':(10,265)})
        for row,r in enumerate(pending[start:start+11]):
            y=248-row*19
            label=f"{r['id']} | {r['wall_id']} / {r['opening_id']} | {r['kind']}"
            layout.add_mtext(label,dxfattribs={**layer,'char_height':2.5,'width':380,'insert':(10,y)})
            layout.add_mtext('Required: '+', '.join(r['missing']),dxfattribs={**layer,'char_height':2.5,'width':380,'insert':(10,y-10)})
