"""Section data per part in the DQ parts flow (parts_payload.build_payload(..., sections=...)):
verified section data given for a part reaches that part's wall, so its wall details are drawn on
DT sheets; without it, or with an unverified / missing datum, nothing is drawn and the detail is an
RFI, never a default. Synthetic data only: parts from sample_parts.py, profile
projects/SAMPLE_DQ.json, datums written here with source 'synthetic test'."""
import copy
import json
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from parts_payload import SECTION_KEYS, build_payload
from project_profiles import load_profile
from sample_parts import sample_parts
from test_merge_guard import lookup
from test_project_details import detailed_fixture

PROFILE = load_profile('SAMPLE_DQ')
SRC = 'synthetic test'


def datum(v, verified=True):
    return dict(value=v, unit='mm', verified=verified, source=SRC)


def section():
    """Synthetic section input for one part: installation datums and two typical sections."""
    inst = dict(cavity_mm=datum(120), channel_width_mm=datum(41), channel_depth_mm=datum(41),
                channel_gauge_mm=datum(2.5), channel_clearance_mm=datum(35), secondary_frame=False)
    hs = dict(id='HS1', kind='TYPICAL_HORIZONTAL_SECTION', vertical_joint_mm=datum(5), channel_edge_mm=datum(200))
    vs = dict(id='VS1', kind='TYPICAL_VERTICAL_SECTION', horizontal_joint_mm=datum(6), kerf_depth_mm=datum(10),
              kerf_width_mm=datum(4), clip_thickness_mm=datum(3), joint_type=dict(value='OPEN JOINT', verified=True, source=SRC))
    return dict(installation=inst, details=[hs, vs])


def payload(sections=None, **kw):
    if sections is None and not kw:
        return build_payload(sample_parts(), PROFILE, material_code='EWMB-01', thickness_mm=20)
    return build_payload(sample_parts(), PROFILE, material_code='EWMB-01', thickness_mm=20, sections=sections, **kw)


def run(raw):
    out = tempfile.mkdtemp()
    r = generate(raw, lookup(raw), out)
    return r, (ezdxf.readfile(r['dxf']) if r.get('dxf') else None)


def by_name(r):
    return {d['opening_id']: d for d in r['detail_package']['details']}


class WithoutSections(unittest.TestCase):
    """Nothing given: the payload and the package are exactly today's."""

    @classmethod
    def setUpClass(cls):
        cls.raw, cls.excluded = payload()
        cls.r, cls.doc = run(cls.raw)

    def test_none_and_empty_give_the_same_payload(self):
        for s in (None, {}):
            raw, excluded = build_payload(sample_parts(), PROFILE, material_code='EWMB-01', thickness_mm=20, sections=s)
            self.assertEqual(json.dumps(raw, sort_keys=True), json.dumps(self.raw, sort_keys=True))
            self.assertEqual(excluded, self.excluded)

    def test_no_section_key_on_any_wall(self):
        for w in self.raw['walls']:
            self.assertFalse(set(SECTION_KEYS) - {'installation'} & set(w), w['id'])
            self.assertEqual(set(w['installation']), {'fixing_components'})     # from the profile only

    def test_same_sheets_and_open_items_as_today(self):
        r = self.r
        self.assertEqual(r['status'], 'CAD_GENERATED')
        self.assertEqual(sorted(r['detail_package']['sheet_numbers']),
                         sorted(['HL-01', 'PL-01', 'PL-02', 'FL-01', 'FL-02', 'FX-01', 'NT-01', 'GN-01', 'SN-01',
                                 'QT-01', 'SV-P1', 'SV-P2', 'CT-ST-01', 'CT-ST-02']))
        self.assertFalse([lay.name for lay in self.doc.layouts if lay.name.startswith('DT-')])
        self.assertEqual(r['detail_package']['details'], [])
        self.assertEqual(r['coordination']['wall_rfis'], [])
        self.assertEqual(r['deferred_rfis'], [])
        self.assertEqual(r['blockers'], ['PLAN_RECONSTRUCTION_PENDING', 'DETAILS_NOT_PROJECT_APPROVED', 'VISUAL_QA_PENDING',
                                         'AUTOCAD_ACCEPTANCE_PENDING', 'LEVELS_NOT_PROVIDED'])


class WithVerifiedSections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.given = {'PART 1': section()}
        cls.before = copy.deepcopy(cls.given)
        cls.raw, cls.excluded = payload(cls.given)
        cls.r, cls.doc = run(cls.raw)
        cls.d = by_name(cls.r)

    def test_input_not_changed_and_carried_unchanged(self):
        self.assertEqual(self.given, self.before)
        w1, w2 = (next(w for w in self.raw['walls'] if w['name'] == n) for n in ('PART 1', 'PART 2'))
        self.assertEqual(w1['details'], self.before['PART 1']['details'])
        for k, v in self.before['PART 1']['installation'].items():
            self.assertEqual(w1['installation'][k], v)
        self.assertIn('fixing_components', w1['installation'])                 # profile still applied
        self.assertNotIn('details', w2)                                         # other part untouched
        self.assertEqual(set(w2['installation']), {'fixing_components'})

    def test_details_drawn_on_dt_sheets(self):
        self.assertEqual(self.r['status'], 'CAD_GENERATED', self.r.get('drafting_audit'))
        self.assertEqual(sorted(self.d), ['HS1', 'VS1'])
        for k, d in self.d.items():
            self.assertEqual(d['missing'], [], k)
            self.assertEqual(d['wall_id'], 'WP1', k)
            self.assertTrue(d['sheet'].startswith('DT-'), k)
            self.assertIn(d['sheet'], self.r['detail_package']['sheet_numbers'])
            self.assertIn(d['id'], self.doc.blocks, k)
            ins = [i for i in self.doc.layouts.get(d['sheet']).query('INSERT') if i.dxf.name == d['id']]
            self.assertEqual(len(ins), 1, k)
            src = dict(d['sources'])
            self.assertEqual(src.pop('installation.fixing_components'), PROFILE['fixing_components']['source'], k)
            self.assertTrue(src and all(s == SRC for s in src.values()), k)     # every section value from the input
        self.assertEqual(self.r['coordination']['wall_rfis'], [])

    def test_qa_passes(self):
        self.assertTrue(self.r['drafting_audit']['passed'], self.r['drafting_audit']['findings'])
        self.assertTrue(self.r['method_audit']['passed'], self.r['method_audit']['findings'])

        def found(result):
            names = {d['id']: d['opening_id'] for d in result['detail_package']['details']}
            return {(f['code'], names.get(f['detail_id'])) for f in result['visual_check']['findings']
                    if f['sheet'].startswith('DT-')}
        mine = found(self.r)
        self.assertFalse({f for f in mine if f[0] in ('OUTSIDE_FRAME', 'TEXT_OVERLAP')}, mine)
        # the same details in the general (non-parts, mm) style are the reference: a finding there is
        # the detail drawing's own; the DQ parts DT sheets may add none of their own
        ref = detailed_fixture()
        for x in ref['walls']:
            x['stone_thickness_mm'] = 20
        w = ref['walls'][0]
        w['installation'] = copy.deepcopy(self.before['PART 1']['installation'])
        w['details'] = copy.deepcopy(self.before['PART 1']['details'])
        r_ref, _ = run(ref)
        self.assertEqual(r_ref['status'], 'CAD_GENERATED')
        self.assertEqual(mine - found(r_ref), set())

    def test_other_sheets_unchanged(self):
        base, _ = payload()
        r0, _ = run(base)
        old = {k for k in r0['detail_package']['sheet_numbers']}
        new = {k for k in self.r['detail_package']['sheet_numbers']}
        self.assertEqual(old, {k for k in new if not k.startswith('DT-')})

    def test_section_for_an_excluded_part_is_not_used(self):
        raw, excluded = payload({'PART 3': section()})
        self.assertEqual([e['part'] for e in excluded], ['PART 3'])
        self.assertTrue(excluded[0]['section_data_not_used'])
        self.assertFalse(any('details' in w for w in raw['walls']))


class UnverifiedOrMissing(unittest.TestCase):
    def test_unverified_installation_datum_is_rfi(self):
        s = section()
        s['installation']['cavity_mm'] = datum(120, verified=False)
        raw, _ = payload({'PART 1': s})
        w1 = next(w for w in raw['walls'] if w['name'] == 'PART 1')
        self.assertEqual(w1['installation']['cavity_mm'], datum(120, verified=False))   # passed through, not "fixed"
        r, doc = run(raw)
        d = by_name(r)
        for k in ('HS1', 'VS1'):
            self.assertIn('installation.cavity_mm', d[k]['missing'], k)
            self.assertEqual(d[k]['status'], 'RFI_REQUIRED', k)
            self.assertNotIn(d[k]['id'], doc.blocks, k)
            self.assertNotIn('cavity_mm', d[k]['values'], k)
        self.assertEqual(sorted(x['side'] for x in r['coordination']['wall_rfis']),
                         ['TYPICAL_HORIZONTAL_SECTION', 'TYPICAL_VERTICAL_SECTION'])

    def test_unverified_detail_datum_holds_only_that_detail(self):
        s = section()
        s['details'][0]['vertical_joint_mm'] = datum(5, verified=False)
        r, doc = run(payload({'PART 1': s})[0])
        d = by_name(r)
        self.assertIn('section.vertical_joint_mm', d['HS1']['missing'])
        self.assertNotIn(d['HS1']['id'], doc.blocks)
        self.assertEqual(d['VS1']['missing'], [])
        self.assertIn(d['VS1']['id'], doc.blocks)
        self.assertEqual([x['side'] for x in r['coordination']['wall_rfis']], ['TYPICAL_HORIZONTAL_SECTION'])

    def test_missing_datum_is_not_filled(self):
        s = section()
        del s['installation']['cavity_mm']
        raw, _ = payload({'PART 1': s})
        w1 = next(w for w in raw['walls'] if w['name'] == 'PART 1')
        self.assertNotIn('cavity_mm', w1['installation'])
        r, doc = run(raw)
        for d in by_name(r).values():
            self.assertIn('installation.cavity_mm', d['missing'])
            self.assertNotIn(d['id'], doc.blocks)


class BadInput(unittest.TestCase):
    def test_unknown_part_name_refused(self):
        for name in ('PART 9', 'P1', 'part 1'):
            with self.assertRaises(ValueError) as cm:
                payload({name: section()})
            self.assertIn(repr(name), str(cm.exception))

    def test_unknown_key_refused(self):
        s = section()
        s['cavity_mm'] = datum(120)          # belongs under installation, not guessed into place
        with self.assertRaises(ValueError):
            payload({'PART 1': s})

    def test_not_a_mapping_refused(self):
        for bad in (['PART 1'], {'PART 1': ['installation']}):
            with self.assertRaises(ValueError):
                payload(bad)

    def test_default_style_still_refused(self):
        raw, _ = payload({'PART 1': section()})
        raw = dict(raw, drawing_style=None)
        with self.assertRaises(ValueError):
            generate(raw, lookup(raw), tempfile.mkdtemp())


if __name__ == '__main__':
    unittest.main()
