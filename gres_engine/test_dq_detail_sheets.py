"""DQ drawing style: a typical detail too tall for a half-sheet DQ band gets a DT sheet of its own
(the full drawing height above the DQ title strip) and is drawn at a standard detail scale, never
at 1:20; details that fit still share a DT sheet two per sheet. Synthetic data only: parts from
sample_parts.py, profile projects/SAMPLE_DQ.json, verified section data from the test fixtures."""
import copy
import tempfile
import unittest

import ezdxf

from drafting_standards import load as load_standards
from guarded_draftsman import generate
from parts_payload import build_payload
from project_profiles import load_profile
from sample_parts import sample_parts
from test_merge_guard import lookup
from test_project_details import detailed_fixture
from test_wall_details import ALL, fixture

TALL = ('VS1', 'FS1', 'MH1', 'COL2', 'BM1')     # do not fit 83 mm of a DQ band at 1:10
SHORT = ('AN1', 'AN2', 'HS1', 'MV1')
ORDER = ('AN1', 'VS1', 'AN2', 'FS1', 'HS1', 'MH1', 'MV1', 'COL2', 'BM1')


def dq_payload(ids=ORDER):
    raw, _ = build_payload(sample_parts(), load_profile('SAMPLE_DQ'), material_code='EWMB-01', thickness_mm=20)
    assert raw['drawing_style'] == 'DQ'
    w = raw['walls'][0]
    w['installation'] = copy.deepcopy(detailed_fixture()['walls'][0]['installation'])
    entries = {e['id']: e for e in ALL}
    w['details'] = []
    for i in ids:
        d = copy.deepcopy(entries[i])
        d.pop('x_mm', None)
        d.pop('y_mm', None)
        w['details'].append(d)
    return raw


class TallDetailsInDQ(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = dq_payload()
        cls.out = tempfile.TemporaryDirectory()
        cls.r = generate(cls.raw, lookup(cls.raw), cls.out.name)
        cls.doc = ezdxf.readfile(cls.r['dxf']) if cls.r.get('dxf') else None
        cls.details = {d['opening_id']: d for d in cls.r.get('detail_package', {}).get('details', [])}

    @classmethod
    def tearDownClass(cls):
        cls.out.cleanup()

    def test_package_generated_and_audit_passes(self):
        self.assertEqual(self.r['status'], 'CAD_GENERATED', self.r.get('drafting_audit'))
        self.assertTrue(self.r['drafting_audit']['passed'], self.r['drafting_audit']['findings'])
        self.assertTrue(self.r['method_audit']['passed'], self.r['method_audit']['findings'])

    def test_tall_details_at_a_standard_detail_scale(self):
        allowed = load_standards(style='DQ')['scales']['by_view']['DETAIL']['allowed']
        self.assertIsNotNone(self.doc)
        for k in TALL:
            d = self.details[k]
            self.assertFalse(d['missing'], k)
            ins = [i for i in self.doc.layouts.get(d['sheet']).query('INSERT') if i.dxf.name == d['id']]
            self.assertEqual(len(ins), 1, k)
            n = 1 / ins[0].dxf.xscale
            self.assertAlmostEqual(n, round(n), 6, k)
            self.assertIn(round(n), allowed, k)
            self.assertLessEqual(round(n), 10, k)

    def test_tall_detail_has_its_own_sheet_above_the_title_strip(self):
        for k in TALL:
            d = self.details[k]
            mates = [x for x in self.details.values() if x['sheet'] == d['sheet']]
            self.assertEqual(len(mates), 1, k)
            self.assertEqual(d['view'], 1, k)
            x, y, W, H = d['cell']
            self.assertGreater(H, 110, k)                  # taller than one DQ band
            # DQ title strip top: paper y 40 = sheet y 30 before the 10 mm move to paper
            self.assertGreaterEqual(y + 10, 40, k)
            self.assertLessEqual(y + H + 10, 288, k)       # inside the DQ drawing area

    def test_short_details_still_share_two_per_sheet(self):
        sheets = {}
        for k in SHORT:
            sheets.setdefault(self.details[k]['sheet'], []).append(self.details[k]['view'])
        self.assertEqual(len(sheets), 2)
        for views in sheets.values():
            self.assertEqual(sorted(views), [1, 2])

    def test_sheet_register_matches_the_dt_sheets(self):
        numbers = self.r['detail_package']['sheet_numbers']
        dt = sorted(lay.name for lay in self.doc.layouts if lay.name.startswith('DT-'))
        self.assertEqual(dt, sorted(n for n in numbers if n.startswith('DT-')))
        self.assertEqual(len(dt), len(TALL) + 2)
        for d in self.details.values():
            self.assertIn(d['sheet'], numbers)
        values = list(numbers.values())
        self.assertEqual(len(values), len(set(values)))   # every printed number used once
        group = values[0].rsplit('-', 1)[0]
        self.assertEqual(values, [f'{group}-{n}' for n in range(1, len(values) + 1)])

    def test_visual_check_adds_nothing_on_dt_sheets(self):
        # The same details in the general (mm) style, two per sheet at the same scales, are the
        # reference: a finding inside a detail drawing there is the detail's own (e.g. its label
        # leaders), not the DQ sheet layout. The DQ DT sheets may add no finding of their own.
        ref = fixture([{e['id']: e for e in ALL}[k] for k in ORDER])
        with tempfile.TemporaryDirectory() as out:
            r = generate(ref, lookup(ref), out)
        self.assertEqual(r['status'], 'CAD_GENERATED')

        def found(result):
            names = {d['id']: d['opening_id'] for d in result['detail_package']['details']}
            return {(f['code'], names.get(f['detail_id'])) for f in result['visual_check']['findings']
                    if f['sheet'].startswith('DT-')}
        self.assertEqual(found(self.r) - found(r), set())
        for k in TALL:   # nothing of a tall detail leaves its frame or collides with sheet text
            self.assertNotIn(('OUTSIDE_FRAME', k), found(self.r))
            self.assertNotIn(('TEXT_OVERLAP', k), found(self.r))


if __name__ == '__main__':
    unittest.main()
