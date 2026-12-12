"""Irregular parts in the engine: walls whose panels come explicitly from a verified source
(an approved shop drawing) are drawn, numbered and scheduled exactly as given. Uses synthetic
parts (sample_parts.py) and the synthetic profile projects/SAMPLE_DQ.json."""
import copy
import tempfile
import unittest

import ezdxf

import explicit_parts
from guarded_draftsman import generate
from parts_payload import build_payload, part_elevation
from project_profiles import load_profile
from sample_parts import sample_parts
from test_merge_guard import lookup

PARTS = sample_parts()
SAMPLE = load_profile('SAMPLE_DQ')


def wall(panels, verified=True, source='TEST SHEET', W=2000, H=1000):
    return dict(id='W1', elevation='P1', width=W, height=H, panels=dict(value=panels, verified=verified, source=source))


def small_payload(names=('PART 1', 'PART 2')):
    doc = dict(PARTS, parts=[p for p in PARTS['parts'] if p['part'] in names])
    raw, excluded = build_payload(doc, SAMPLE, material_code='EWMB-01', thickness_mm=20)
    return raw, excluded


class Validate(unittest.TestCase):
    def test_good_panels(self):
        panels, errors, warnings = explicit_parts.validate(wall([dict(id='a', bbox_mm=[0, 0, 1000, 600]),
                                                                 dict(id='b', bbox_mm=[1000, 0, 2000, 600])]))
        self.assertEqual((len(panels), errors, warnings), (2, [], []))

    def test_unverified_or_unsourced_refused(self):
        self.assertTrue(explicit_parts.validate(wall([dict(id='a', bbox_mm=[0, 0, 10, 10])], verified=False))[1])
        self.assertTrue(explicit_parts.validate(wall([dict(id='a', bbox_mm=[0, 0, 10, 10])], source=' '))[1])

    def test_bad_geometry_refused(self):
        for p in (dict(id='a', bbox_mm=[0, 0, 3000, 10]),          # outside the part
                  dict(id='a', bbox_mm=[0, 0, 0, 10]),             # no size
                  dict(id='a', bbox_mm=[0, 0, float('nan'), 10]),
                  dict(id='a b', bbox_mm=[0, 0, 10, 10])):         # unsafe id
            self.assertTrue(explicit_parts.validate(wall([p]))[1], p)
        self.assertTrue(explicit_parts.validate(wall([dict(id='a', bbox_mm=[0, 0, 10, 10]), dict(id='a', bbox_mm=[20, 0, 30, 10])]))[1])

    def test_overlap_is_an_error(self):
        _, errors, _ = explicit_parts.validate(wall([dict(id='a', bbox_mm=[0, 0, 1000, 600]), dict(id='b', bbox_mm=[900, 0, 1900, 600])]))
        self.assertTrue(any('overlap' in e for e in errors))

    def test_corner_square_and_rounding_are_not_clashes(self):
        # returns crossing at a corner (50 x 50) and a 0.2 mm rounding sliver
        _, errors, warnings = explicit_parts.validate(wall([dict(id='a', bbox_mm=[0, 0, 1000, 500]),
                                                            dict(id='b', bbox_mm=[950, 450, 1000, 500], strip=True),
                                                            dict(id='c', bbox_mm=[999.8, 0, 1050, 500], strip=True)]))
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)

    def test_l_shaped_stone_uses_its_outline(self):
        L = dict(id='L', bbox_mm=[0, 0, 1000, 500], poly_mm=[[0, 500], [1000, 500], [1000, 0], [950, 0], [950, 450], [0, 450]])
        inner = dict(id='r', bbox_mm=[0, 0, 950, 450])
        self.assertEqual(explicit_parts.validate(wall([L, inner]))[1], [])

    def test_over_height_is_a_warning(self):
        _, errors, warnings = explicit_parts.validate(wall([dict(id='a', bbox_mm=[0, 0, 600, 900])]))
        self.assertEqual(errors, [])
        self.assertTrue(warnings)


class Payload(unittest.TestCase):
    def test_sample_payload(self):
        raw, excluded = build_payload(PARTS, SAMPLE, material_code='EWMB-01', thickness_mm=20)
        self.assertEqual([e['part'] for e in excluded], ['PART 3'])        # area RFI: never drawn by guess
        self.assertEqual(sorted(w['elevation'] for w in raw['walls']), ['P1', 'P2'])
        self.assertEqual(raw['levels'], [])                                # no level invented
        for w in raw['walls']:
            self.assertTrue(w['panels']['verified'])
            self.assertIn('DRAWING', w['panels']['source'].upper())
            self.assertEqual(w['substrate'], 'CONCRETE AND AAC BLOCK (MIXED)')   # from the profile
        self.assertIn('WEDGE ANCHOR IN CONCRETE', raw['anchor_rule'])
        self.assertEqual(part_elevation('PART 12'), 'P12')


class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw, _ = small_payload()
        cls.raw = raw
        cls.r = generate(raw, lookup(raw), tempfile.mkdtemp())
        cls.doc = ezdxf.readfile(cls.r['dxf'])

    def test_generated_with_open_items_blocking_release(self):
        r = self.r
        self.assertEqual(r['status'], 'CAD_GENERATED')
        self.assertTrue(r['drafting_audit']['passed'], r['drafting_audit']['findings'])
        self.assertTrue(r['method_audit']['passed'], r['method_audit']['findings'])
        self.assertFalse(r['release_ready'])
        self.assertIn('LEVELS_NOT_PROVIDED', r['blockers'])
        self.assertNotIn('SUBSTRATE_NOT_CONFIRMED', r['blockers'])
        # SAMPLE_DQ states no stone density: weights stay an open question (test_stone_weight.py)
        self.assertEqual([x['id'] for x in r['deferred_rfis']], ['RFI-EWMB-01-DENSITY'])

    def test_substrate_and_anchor_rule_on_notes(self):
        t = [x.dxf.text for x in self.doc.layouts.get('NT-01').query('TEXT')]
        self.assertTrue(any('SUBSTRATE: CONCRETE AND AAC BLOCK (MIXED).' in x for x in t))
        self.assertTrue(any('WEDGE ANCHOR IN CONCRETE' in x for x in t))

    def test_unknown_substrate_stays_open_without_stopping_the_drawing(self):
        raw = copy.deepcopy(self.raw)
        for w in raw['walls']:
            w.pop('substrate')
        r = generate(raw, lookup(raw), tempfile.mkdtemp())
        self.assertEqual(r['status'], 'CAD_GENERATED')
        self.assertIn('SUBSTRATE_NOT_CONFIRMED', r['blockers'])
        self.assertEqual(sorted(x['id'] for x in r['deferred_rfis']), ['RFI-EWMB-01-DENSITY', 'RFI-WP1-SUBSTRATE', 'RFI-WP2-SUBSTRATE'])

    def test_exactly_the_given_panels(self):
        self.assertEqual(self.r['geometry_qa']['explicit_walls'], ['WP1', 'WP2'])
        q = {x['part']: x for x in self.r['detail_package']['quantities']}
        self.assertEqual(q['PART 1']['drawn_m2'], 6.0)
        self.assertEqual(q['PART 1']['clips'], 30)                         # 3 columns x 2 channels x 5 joints
        self.assertEqual(q['PART 2']['clips'], 16)                         # 2 columns x 2 channels x 4 joints
        self.assertEqual(q['TOTAL']['stated_m2'], 9.6)
        self.assertAlmostEqual(self.r['detail_package']['parts_schedule']['drawn_area_m2'], 9.6, places=2)

    def test_sheet_set_for_parts(self):
        n = self.r['detail_package']['sheet_numbers']
        names = [l.name for l in self.doc.layouts]
        for s in ('HL-01', 'PL-01', 'PL-02', 'FL-01', 'FL-02', 'NT-01', 'SN-01', 'QT-01'):
            self.assertIn(s, names)
            self.assertIn(s, n)
        self.assertFalse([x for x in names if x.startswith(('SD-', 'CL-'))])
        texts = lambda s: [t.dxf.text for t in self.doc.layouts.get(s).query('TEXT')]
        self.assertIn('PART 1', texts('HL-01'))
        self.assertIn('Elevations', texts('HL-01'))                        # not "Front & Rear"
        self.assertIn('PART 2', texts('PL-02'))
        self.assertIn('PART 2', texts('FL-02'))

    def test_bad_explicit_panels_stop_the_package(self):
        raw = copy.deepcopy(self.raw)
        p = raw['walls'][0]['panels']['value']
        p[1]['bbox_mm'] = list(p[0]['bbox_mm'])
        p[1]['bbox_mm'][0] += 100
        r = generate(raw, lookup(raw), tempfile.mkdtemp())
        self.assertEqual(r['status'], 'RFI_REQUIRED')
        self.assertTrue(any('overlap' in q for q in r['questions']))

    def test_default_style_still_needs_four_facades(self):
        raw = dict(copy.deepcopy(self.raw), drawing_style=None)
        with self.assertRaises(ValueError):
            generate(raw, lookup(raw), tempfile.mkdtemp())


if __name__ == '__main__':
    unittest.main()
