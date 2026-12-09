"""The five-stage drafting chain, built from one generate() result.

  1 INTAKE             verified project data and site survey complete?
  2 DRAFTSMAN          DXF produced, every detail drawable by the engine?
  3 VISUAL_CHECK       sheets readable as plotted (visual_check.py)?
  4 ENGINEERING_CHECK  reference-video rules, weights; structural items for the engineer of record
  5 RELEASE_CONTROL    package consistent (sheets, panels, schedules); release blockers

A stage reports PASS, RETURNED (someone must fix something), HOLD (waiting on the site, the engineer
of record or a person's plot check) or NOT_REACHED. Every finding names who it goes back to. A
stage never edits an earlier stage's work: the draftsman fixes drawings, the project team fixes
data, nobody else invents a value.
"""
STAGES = ('INTAKE', 'DRAFTSMAN', 'VISUAL_CHECK', 'ENGINEERING_CHECK', 'RELEASE_CONTROL')
TITLES = {
    'INTAKE': ('Project data intake', 'استلام بيانات المشروع'),
    'DRAFTSMAN': ('Drafting', 'الرسم'),
    'VISUAL_CHECK': ('Visual check of the sheets', 'التدقيق البصري للوحات'),
    'ENGINEERING_CHECK': ('Engineering check', 'التدقيق الهندسي'),
    'RELEASE_CONTROL': ('Release control', 'مراقبة الإصدار'),
}
WHO = {
    'PROJECT_TEAM': ('the project team (verified data)', 'فريق المشروع (بيانات معتمدة)'),
    'SITE_SURVEY': ('the site survey team', 'فريق مسح الموقع'),
    'DRAFTSMAN': ('the drafting code', 'كود الرسم'),
    'ENGINEER_OF_RECORD': ('the engineer of record', 'المهندس الإنشائي المسؤول'),
    'OPERATOR': ('the operator', 'المشغّل'),
}
# details whose geometry the engine cannot draw yet: the draftsman's gap, not missing data
DRAFTSMAN_CODES = {'SYSTEM_DETAIL_NOT_IMPLEMENTED', 'CORNER_JOINT_UNSUPPORTED'}
ENGINEER_HOLDS = ('STRUCTURAL_REVIEW_PENDING', 'FIXING_CONNECTION_DESIGN_PENDING', 'ANCHOR_CAPACITY_PENDING',
                  'EDGE_AND_GROOVE_DESIGN_PENDING')


def _f(code, message, return_to, ref=None):
    return dict(code=code, message=message, return_to=return_to, ref=ref)


def _stage(name, findings=(), status=None):
    findings = list(findings)
    if status is None:
        hold_only = {'SITE_SURVEY', 'ENGINEER_OF_RECORD'}
        if not findings:
            status = 'PASS'
        elif all(f['return_to'] in hold_only or f.get('hold') for f in findings):
            status = 'HOLD'
        else:
            status = 'RETURNED'
    en, ar = TITLES[name]
    return dict(stage=name, title_en=en, title_ar=ar, status=status, findings=findings)


def _intake(result):
    st = result.get('status')
    if st == 'RFI_REQUIRED':
        return _stage('INTAKE', [_f('DATA_MISSING', q, 'PROJECT_TEAM') for q in result.get('questions', [])] or
                      [_f('DATA_MISSING', 'Verified project data required', 'PROJECT_TEAM')], 'RETURNED')
    if st == 'INPUT_REJECTED':
        return _stage('INTAKE', [_f('INPUT_REJECTED', result.get('diagnostic_en', 'Input rejected'), 'PROJECT_TEAM')], 'RETURNED')
    out = []
    for rec in result.get('coordination', {}).get('records', []):
        if rec['status'] == 'OPEN':
            out.append(_f('DATA_MISSING', f"{rec['wall_id']} {rec['opening_id']}: " + ', '.join(rec['missing']),
                          'PROJECT_TEAM', rec['id']))
    for d in result.get('detail_package', {}).get('details', []):
        data = [m for m in d['missing'] if m not in DRAFTSMAN_CODES]
        fields = [m for m in data if '.' in m]
        conflicts = [m for m in data if '.' not in m]
        if fields:
            out.append(_f('DATA_MISSING', f"{d['wall_id']} {d['side']} {d['opening_id']}: " + ', '.join(fields), 'PROJECT_TEAM', d['id']))
        if conflicts:
            out.append(_f('DATA_CONFLICT', f"{d['wall_id']} {d['side']} {d['opening_id']}: " + ', '.join(conflicts), 'PROJECT_TEAM', d['id']))
    survey = result.get('site_survey', {}).get('items', [])
    if survey:
        out.append(_f('SITE_SURVEY_OPEN', f'{len(survey)} items on the SV sheets to measure on site', 'SITE_SURVEY'))
    return _stage('INTAKE', out)


def _draftsman(result):
    st = result.get('status')
    if st == 'QA_FAILED':
        msg = (f"DXF audit: {result.get('audit_errors', 0)} errors, {result.get('audit_fixes', 0)} fixes"
               if 'audit_errors' in result else 'Panel geometry QA failed')
        return _stage('DRAFTSMAN', [_f('QA_FAILED', msg, 'DRAFTSMAN')], 'RETURNED')
    if st == 'OUTPUT_EXISTS':
        return _stage('DRAFTSMAN', [_f('OUTPUT_EXISTS', 'Output revision exists; choose a new revision', 'OPERATOR')], 'RETURNED')
    out = []
    for d in result.get('detail_package', {}).get('details', []):
        for m in d['missing']:
            if m in DRAFTSMAN_CODES:
                out.append(_f(m, f"{d['wall_id']} {d['side']} {d['opening_id']}: engine cannot draw this yet", 'DRAFTSMAN', d['id']))
    return _stage('DRAFTSMAN', out)


def _visual(result):
    vc = result.get('visual_check')
    if vc is None:
        return _stage('VISUAL_CHECK', [], 'NOT_REACHED')
    return _stage('VISUAL_CHECK', [_f(f['code'], f"{f['sheet']}: {f['message']}", 'DRAFTSMAN', f['detail_id'])
                                   for f in vc['findings']])


def _engineering(result):
    fr = result.get('facade_review', {})
    out = [_f(w['code'] if w['code'] else w['rule'], f"{w.get('wall_id') or 'PROJECT'}: {w['text']}" +
              (f" ({w['detail']})" if w.get('detail') else ''), 'PROJECT_TEAM', w['rule'])
           for w in fr.get('warnings', [])]
    held = {}
    for d in result.get('detail_package', {}).get('details', []):
        for h in d.get('holds', []):
            if h in ENGINEER_HOLDS:
                held.setdefault(h, []).append(d['id'])
    for h, ids in held.items():
        out.append(_f(h, f'{len(ids)} details need the design by the engineer of record', 'ENGINEER_OF_RECORD'))
    return _stage('ENGINEERING_CHECK', out)


def _release(result, earlier):
    out = []
    pkg = result.get('detail_package', {})
    layouts = result.get('layouts', {})
    panel_ids = {p['panel_id'] for p in pkg.get('panels', [])}
    for d in pkg.get('details', []):
        if d.get('sheet') and d['sheet'] not in layouts:
            out.append(_f('PACKAGE_INCONSISTENT', f"{d['id']} placed on {d['sheet']}, not in the file", 'DRAFTSMAN', d['id']))
        unknown = [i for i in d.get('panel_ids', []) if i not in panel_ids]
        if unknown:
            out.append(_f('PACKAGE_INCONSISTENT', f"{d['id']} refers to panels not in the schedule: {unknown[:3]}", 'DRAFTSMAN', d['id']))
    typed = [i for t in pkg.get('stone_types', []) for i in t['panel_ids']]
    if pkg.get('stone_types') and (len(typed) != len(set(typed)) or set(typed) != panel_ids):
        out.append(_f('PACKAGE_INCONSISTENT', 'stone marks do not cover every panel exactly once', 'DRAFTSMAN'))
    if result.get('site_survey', {}).get('items') and not any(n.startswith('SV-') for n in layouts):
        out.append(_f('PACKAGE_INCONSISTENT', 'site survey items but no SV sheet', 'DRAFTSMAN'))
    if out:
        return _stage('RELEASE_CONTROL', out, 'RETURNED')
    holds = [_f(b, 'release blocker', 'DRAFTSMAN' if b == 'VISUAL_CHECK_RETURNED' else 'PROJECT_TEAM') | {'hold': True}
             for b in result.get('blockers', [])]
    holds += [_f('STAGE_NOT_PASSED', f"{s['stage']} is {s['status']}", 'PROJECT_TEAM') | {'hold': True}
              for s in earlier if s['status'] != 'PASS']
    return _stage('RELEASE_CONTROL', holds, 'HOLD' if holds else 'PASS')


def build_chain(result, language='en'):
    if language not in ('ar', 'en'):
        raise ValueError('Supported interface languages: ar, en')
    st = result.get('status')
    stages = [_intake(result)]
    if st in ('RFI_REQUIRED', 'INPUT_REJECTED'):
        stages += [_stage(n, [], 'NOT_REACHED') for n in STAGES[1:]]
    else:
        stages.append(_draftsman(result))
        if st != 'CAD_GENERATED':
            stages += [_stage(n, [], 'NOT_REACHED') for n in STAGES[2:]]
        else:
            stages += [_visual(result), _engineering(result)]
            stages.append(_release(result, stages))
    current = next((s for s in stages if s['status'] in ('RETURNED',)), None) or \
        next((s for s in stages if s['status'] in ('HOLD', 'NOT_REACHED')), None)
    release_ready = st == 'CAD_GENERATED' and all(s['status'] == 'PASS' for s in stages)
    lang = 1 if language == 'ar' else 0
    if current is None:
        action = ('All five stages passed.', 'المراحل الخمس كلها نجحت.')[lang]
    else:
        who = sorted({f['return_to'] for f in current['findings']}) or ['PROJECT_TEAM']
        names = (', ' if lang == 0 else '، ').join(WHO[w][lang] for w in who)
        title = current['title_ar'] if lang else current['title_en']
        verb = {'RETURNED': ('returned to', 'رجعت إلى'), 'HOLD': ('waiting on', 'بانتظار'),
                'NOT_REACHED': ('not reached; waiting on', 'ما وصلناها؛ بانتظار')}[current['status']][lang]
        n = len(current['findings'])
        action = (f"{title}: {verb} {names} ({n} items)" if lang == 0 else f"{title}: {verb} {names} ({n} بند)")
    return dict(schema='GRES-CHAIN/1', stages=stages, current_stage=current['stage'] if current else None,
                next_action=action, release_ready=release_ready,
                rule='A stage never edits earlier work; each finding goes back to the stage that owns it.')
