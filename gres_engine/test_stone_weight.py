"""Weight of each stone on the DQ stone schedule (SN) and per part on the quantities (QT):
weight = stone area (face + its returns) x thickness x a verified density (facade_rules._density).
No verified density: weight is withheld ('-'), an RFI asks for the supplier's tested density and
the drawing is still generated. All data synthetic (sample_parts.py, projects/SAMPLE_DQ.json);
the densities below are made-up test values, not supplier data."""
import copy
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from parts_payload import build_payload
from parts_schedule import quantities, schedule
from project_profiles import apply_profile, load_profile, validate_profile
from sample_parts import sample_parts
from test_merge_guard import lookup

SAMPLE = load_profile('SAMPLE_DQ')
SYNTH = dict(value=2500, unit='kg/m3', verified=True, source='SYNTHETIC TEST VALUE - NOT SUPPLIER DATA')

# one row: 1175 face + its 50 return | 50 return + 1175 face -> two 1225 x 500 stones with one return each
ROW = [dict(bbox_mm=[0, 0, 1175, 500]), dict(bbox_mm=[1175, 0, 1225, 500]),
       dict(bbox_mm=[1225, 0, 1275, 500]), dict(bbox_mm=[1275, 0, 2450, 500])]


def part(name, panels, density=None, code='EWMB-01'):
    return dict(part=name, sheet='1-9', stated_area_m2=None, drawn_area_m2=None, status='EXPLICIT',
                material_code=code, density_kg_m3=density,
                panels=[dict(id=f'{name}-{i}', **p) for i, p in enumerate(panels)])


def payload(profile):
    doc = sample_parts()
    doc = dict(doc, parts=[p for p in doc['parts'] if p['part'] in ('PART 1', 'PART 2')])
    raw, _ = build_payload(doc, profile, material_code='EWMB-01', thickness_mm=20)
    return raw


def with_density(datum):
    prof = copy.deepcopy(SAMPLE)
    prof['materials'][0]['density_kg_m3'] = datum
    return prof


def texts(doc, name):
    return [t.dxf.text for t in doc.layouts.get(name).query('TEXT')]


class Schedule(unittest.TestCase):
    def test_face_and_return_stone_by_hand(self):
        # stone = 1175 face + 50 return = 1225 x 500 mm = 0.6125 m2; x 0.030 m x 2400 kg/m3 = 44.1 kg
        s = schedule([part('PART 5', ROW, density=2400.0)], thickness_mm=30)
        (r,) = s['rows']
        self.assertEqual((r['w_mm'], r['returns'], r['qty']), (1225, 1, 2))
        self.assertEqual(r['weight_kg'], 44.1)
        self.assertEqual(r['total_weight_kg'], 88.2)
        self.assertEqual(s['part_weight_kg'], {'PART 5': 88.2})
        self.assertEqual(s['total_weight_kg'], 88.2)
        self.assertEqual(s['weight_missing'], [])

    def test_totals_per_part_on_quantities(self):
        p5 = part('PART 5', ROW, density=2400.0)
        p6 = part('PART 6', [dict(bbox_mm=[0, 0, 1000, 500])], density=2400.0)   # 0.5 x 0.03 x 2400 = 36.0
        s = schedule([p5, p6], thickness_mm=30)
        q = {r['part']: r for r in quantities([p5, p6], {}, s)}
        self.assertEqual(q['PART 5']['weight_kg'], 88.2)
        self.assertEqual(q['PART 6']['weight_kg'], 36.0)
        self.assertEqual(q['TOTAL']['weight_kg'], 124.2)

    def test_no_density_no_weight(self):
        p5, p6 = part('PART 5', ROW, density=2400.0), part('PART 6', ROW)
        s = schedule([p5, p6], thickness_mm=30)
        self.assertIsNone(s['rows'][0]['weight_kg'])          # mark shared with a part without density
        self.assertIsNone(s['total_weight_kg'])
        self.assertEqual(s['part_weight_kg'], {'PART 5': 88.2, 'PART 6': None})
        self.assertEqual(s['weight_missing'], [dict(part='PART 6', material_code='EWMB-01')])
        q = {r['part']: r for r in quantities([p5, p6], {}, s)}
        self.assertIsNone(q['PART 6']['weight_kg'])
        self.assertIsNone(q['TOTAL']['weight_kg'])

    def test_no_thickness_no_weight(self):
        s = schedule([part('PART 5', ROW, density=2400.0)])
        self.assertIsNone(s['rows'][0]['weight_kg'])
        self.assertTrue(s['weight_missing'])


class Profile(unittest.TestCase):
    def test_verified_density_reaches_the_walls(self):
        raw = apply_profile(dict(walls=[dict(id='W1', material_code='EWMB-01'), dict(id='W2', material_code='EWST-02')]),
                            with_density(SYNTH))
        self.assertEqual(raw['walls'][0]['stone_density_kg_m3'], SYNTH)
        self.assertNotIn('stone_density_kg_m3', raw['walls'][1])        # other material: nothing borrowed

    def test_malformed_density_refused(self):
        for bad in (2500, dict(SYNTH, unit='kg/m2'), dict(SYNTH, value=-1), dict(SYNTH, value='2500')):
            self.assertTrue(validate_profile(with_density(bad)), bad)
        self.assertEqual(validate_profile(with_density(SYNTH)), [])


class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.known = generate(payload(with_density(SYNTH)), lookup(payload(with_density(SYNTH))), tempfile.mkdtemp())
        cls.known_doc = ezdxf.readfile(cls.known['dxf'])
        raw = payload(SAMPLE)                                          # SAMPLE_DQ states no density
        cls.missing = generate(raw, lookup(raw), tempfile.mkdtemp())
        cls.missing_doc = ezdxf.readfile(cls.missing['dxf'])

    def test_weights_on_sheets(self):
        r = self.known
        self.assertEqual(r['status'], 'CAD_GENERATED')
        rows = {(x['w_mm'], x['h_mm']): x for x in r['detail_package']['parts_schedule']['rows']}
        self.assertEqual(rows[(1000, 500)]['weight_kg'], 25.0)          # 0.5 m2 x 0.020 m x 2500
        self.assertEqual(rows[(1200, 500)]['weight_kg'], 30.0)
        q = {x['part']: x for x in r['detail_package']['quantities']}
        self.assertEqual((q['PART 1']['weight_kg'], q['PART 2']['weight_kg'], q['TOTAL']['weight_kg']), (300.0, 180.0, 480.0))
        sn, qt = texts(self.known_doc, 'SN-01'), texts(self.known_doc, 'QT-01')
        self.assertIn('KG EACH', sn)
        self.assertIn('25.0', sn)
        self.assertIn('480.0', qt)
        self.assertFalse([x for x in sn + qt if 'DENSITY NOT GIVEN' in x])
        self.assertFalse([x for x in r['deferred_rfis'] if x['id'].endswith('-DENSITY')])
        self.assertNotIn('STONE_DENSITY_NOT_CONFIRMED', r['blockers'])
        self.assertTrue(r['drafting_audit']['passed'], r['drafting_audit']['findings'])
        self.assertEqual(r['visual_check']['status'], 'PASS', r['visual_check'])

    def test_missing_density_is_an_rfi_not_a_stop(self):
        r = self.missing
        self.assertEqual(r['status'], 'CAD_GENERATED')
        self.assertTrue(all(x['weight_kg'] is None for x in r['detail_package']['parts_schedule']['rows']))
        (rfi,) = [x for x in r['deferred_rfis'] if x['id'].endswith('-DENSITY')]
        self.assertEqual(rfi['id'], 'RFI-EWMB-01-DENSITY')
        self.assertIn('EWMB-01', rfi['question'])
        self.assertIn('tested density', rfi['question'])
        self.assertEqual(sorted(rfi['affected']), ['WP1', 'WP2'])
        self.assertIn('STONE_DENSITY_NOT_CONFIRMED', r['blockers'])
        sn, qt = texts(self.missing_doc, 'SN-01'), texts(self.missing_doc, 'QT-01')
        self.assertIn('WEIGHT: RFI - STONE DENSITY NOT GIVEN', sn)
        self.assertIn('-', sn)
        self.assertIn('RFI', qt)
        self.assertTrue(r['drafting_audit']['passed'], r['drafting_audit']['findings'])
        self.assertEqual(r['visual_check']['status'], 'PASS', r['visual_check'])

    def test_unverified_or_unsourced_density_ignored(self):
        for datum in (dict(SYNTH, verified=False), dict(SYNTH, source='')):
            raw = payload(with_density(datum))
            r = generate(raw, lookup(raw), tempfile.mkdtemp())
            self.assertEqual(r['status'], 'CAD_GENERATED')
            self.assertTrue(all(x['weight_kg'] is None for x in r['detail_package']['parts_schedule']['rows']), datum)
            self.assertTrue([x for x in r['deferred_rfis'] if x['id'] == 'RFI-EWMB-01-DENSITY'], datum)


if __name__ == '__main__':
    unittest.main()
