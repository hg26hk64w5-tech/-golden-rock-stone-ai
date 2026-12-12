"""Brackets / anchors holding the U-channels to the structure on the DQ fixing layout sheets.

All data here is synthetic (source 'synthetic test'): no bracket type, spacing or anchor count of
any real project. The layout method under test (fixing_brackets.layout_channel): first and last
bracket end_distance_mm from the channel ends, the rest at equal gaps not longer than
max_spacing_mm. Expected positions are worked out by hand.
"""
import copy
import tempfile
import unittest

import ezdxf

import fixing_brackets as fb
from fixing_layout import layout as fixing_rule
from guarded_draftsman import generate
from parts_payload import build_payload
from project_profiles import load_profile
from sample_parts import sample_parts
from test_base_detail import base_fixture
from test_merge_guard import lookup

RFI_LINE = 'BRACKETS / ANCHORS: RFI - TYPE AND SPACING NOT GIVEN'


def d(value, unit='mm', verified=True):
    return dict(value=value, unit=unit, verified=verified, source='synthetic test')


def bracket_set(**over):
    s = dict(bracket_type=d('TEST BRACKET A', None), anchor_type=d('TEST ANCHOR B', None),
             max_spacing_mm=d(600), end_distance_mm=d(150), anchors_per_bracket=d(2, None))
    s.update(over)
    return s


def sample_raw(brackets=None):
    raw, _ = build_payload(sample_parts(), load_profile('SAMPLE_DQ'), material_code='EWMB-01', thickness_mm=20)
    if brackets is not None:
        raw['fixing_brackets'] = brackets
    return raw


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def texts(doc, sheet):
    return [t.dxf.text for t in doc.layouts.get(sheet).query('TEXT')]


def bracket_symbols(doc, sheet):
    return list(doc.layouts.get(sheet).query('CIRCLE[layer=="GR-FIXING"]'))


class LayoutMath(unittest.TestCase):
    def test_spacing_not_a_multiple(self):
        # 2000 long, ends 150: 1700 between first and last -> 3 gaps of 566.7 (<= 600)
        ys = fb.layout_channel(2000, 150, 600)
        self.assertEqual(len(ys), 4)
        for a, b in zip(ys, [150, 716.667, 1283.333, 1850]):
            self.assertAlmostEqual(a, b, places=2)

    def test_spacing_an_exact_multiple(self):
        self.assertEqual(fb.layout_channel(1500, 150, 600), [150, 750, 1350])

    def test_two_brackets_when_the_span_fits_one_gap(self):
        self.assertEqual(fb.layout_channel(800, 100, 600), [100, 700])

    def test_zero_end_distance(self):
        self.assertEqual(fb.layout_channel(1200, 0, 600), [0, 600, 1200])

    def test_gaps_never_exceed_the_max_and_are_equal(self):
        for L in (701, 1000, 2200, 3333, 6200):
            ys = fb.layout_channel(L, 150, 600)
            gaps = [b - a for a, b in zip(ys, ys[1:])]
            self.assertAlmostEqual(ys[0], 150)
            self.assertAlmostEqual(ys[-1], L - 150)
            self.assertTrue(all(g <= 600 + 1e-9 for g in gaps), (L, gaps))
            self.assertAlmostEqual(max(gaps), min(gaps))
            # fewest gaps: one gap fewer would exceed the max
            self.assertGreater((L - 300) / (len(gaps) - 1) if len(gaps) > 1 else 601, 600)

    def test_channel_too_short_is_refused_not_guessed(self):
        for L in (300, 250, 0):
            with self.assertRaises(ValueError):
                fb.layout_channel(L, 150, 600)

    def test_invalid_spacing_is_refused(self):
        with self.assertRaises(ValueError):
            fb.layout_channel(2000, 150, 0)


class InputValidation(unittest.TestCase):
    def test_complete_verified_set(self):
        spec, q = fb.read_set(bracket_set(), 'Project')
        self.assertEqual(q, [])
        self.assertEqual(spec, dict(bracket_type='TEST BRACKET A', anchor_type='TEST ANCHOR B', max_spacing_mm=600.0,
                                    end_distance_mm=150.0, anchors_per_bracket=2))

    def test_missing_set(self):
        spec, q = fb.read_set(None, 'Project')
        self.assertIsNone(spec)
        self.assertTrue(q and 'not given' in q[0])

    def test_each_field_missing_or_unverified_is_named(self):
        for field in fb.FIELDS:
            s = bracket_set()
            s.pop(field)
            spec, q = fb.read_set(s, 'Project')
            self.assertIsNone(spec)
            self.assertTrue(any(field in x and 'missing' in x for x in q), (field, q))
            s = bracket_set()
            s[field] = dict(s[field], verified=False)
            spec, q = fb.read_set(s, 'Project')
            self.assertIsNone(spec)
            self.assertTrue(any(field in x and 'not verified' in x for x in q), (field, q))

    def test_bad_values(self):
        bad = dict(max_spacing_mm=d(600, 'cm'), end_distance_mm=d(-5), anchors_per_bracket=d(1.5, None),
                   bracket_type=d('BRACKET é', None), anchor_type=d('', None))
        for field, datum in bad.items():
            spec, q = fb.read_set(bracket_set(**{field: datum}), 'Project')
            self.assertIsNone(spec, field)
            self.assertTrue(any(field in x for x in q), (field, q))
        spec, q = fb.read_set(bracket_set(max_spacing_mm=d(0)), 'Project')
        self.assertIsNone(spec)


class WallLayout(unittest.TestCase):
    PANELS = [dict(id=f'S{i}{j}', bbox_mm=[x, y, x + 1000, y + 500]) for i, x in enumerate((0, 1000)) for j, y in enumerate((0, 500, 1000, 1500))]

    def test_brackets_on_every_channel(self):
        chans = fixing_rule(self.PANELS)['channels']          # 4 channels from -100 to 2100 (2200 mm)
        self.assertEqual(len(chans), 4)
        w = fb.wall_brackets(bracket_set(), chans, 'Wall P1')
        self.assertEqual(w['status'], 'LAID_OUT')
        # 2200 - 2 x 150 = 1900 -> 4 gaps of 475 -> 5 per channel
        self.assertEqual(w['brackets'], 20)
        self.assertEqual(w['anchors'], 40)
        ys = sorted({round(b['y'], 1) for b in w['positions']})
        self.assertEqual(ys, [50.0, 525.0, 1000.0, 1475.0, 1950.0])
        self.assertEqual(sorted({b['x'] for b in w['positions']}), sorted(c['x'] for c in chans))

    def test_missing_set_is_rfi(self):
        chans = fixing_rule(self.PANELS)['channels']
        w = fb.wall_brackets(None, chans, 'Wall P1')
        self.assertEqual(w['status'], 'RFI_REQUIRED')
        self.assertIsNone(w['brackets'])
        self.assertIsNone(w['anchors'])
        self.assertEqual(w['positions'], [])
        self.assertEqual(w['sheet_line'], RFI_LINE)

    def test_short_channel_flags_and_withholds_the_count(self):
        chans = fixing_rule(self.PANELS)['channels']
        w = fb.wall_brackets(bracket_set(end_distance_mm=d(1100)), chans, 'Wall P1')   # 2 x 1100 = 2200 = channel
        self.assertEqual(w['status'], 'RFI_REQUIRED')
        self.assertIsNone(w['brackets'])
        self.assertEqual(len(w['short_channels']), 4)
        self.assertTrue(any('2 x end_distance_mm' in q for q in w['questions']))
        self.assertIn('RFI', w['sheet_line'])


class EngineWithBrackets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.doc = run(sample_raw(bracket_set()))

    def test_status_and_checks(self):
        self.assertEqual(self.r['status'], 'CAD_GENERATED')
        self.assertEqual(self.r['visual_check']['status'], 'PASS', self.r['visual_check']['findings'])
        self.assertTrue(self.r['drafting_audit']['passed'], self.r['drafting_audit']['findings'])
        self.assertEqual(self.r['coordination']['fixing_rfis'], [])

    def test_brackets_drawn_on_each_fl_sheet(self):
        fbk = self.r['detail_package']['fixing_brackets']
        # PART 1: 6 channels of 2200 mm -> 5 each; PART 2: 4 channels of 1700 mm -> 1400 / 600 -> 3 gaps, 4 each
        self.assertEqual((fbk['P1']['brackets'], fbk['P1']['anchors']), (30, 60))
        self.assertEqual((fbk['P2']['brackets'], fbk['P2']['anchors']), (16, 32))
        for sheet, n in (('FL-01', 30), ('FL-02', 16)):
            self.assertEqual(len(bracket_symbols(self.doc, sheet)), n + 1)        # + the legend symbol
            t = ' | '.join(texts(self.doc, sheet))
            self.assertIn(f'BRACKETS: {n} x TEST BRACKET A', t)
            self.assertIn(f'ANCHORS: {2 * n} x TEST ANCHOR B (2 PER BRACKET)', t)
            self.assertIn('SPACING MAX 60 CM, 15 CM FROM CHANNEL ENDS', t)
            self.assertNotIn('RFI', t)

    def test_quantities(self):
        q = {r['part']: r for r in self.r['detail_package']['quantities']}
        self.assertEqual((q['PART 1']['brackets'], q['PART 1']['anchors']), (30, 60))
        self.assertEqual((q['PART 2']['brackets'], q['PART 2']['anchors']), (16, 32))
        self.assertEqual((q['TOTAL']['brackets'], q['TOTAL']['anchors']), (46, 92))
        t = texts(self.doc, 'QT-01')
        self.assertIn('BRACKETS', t)
        self.assertIn('ANCHORS', t)
        self.assertIn('46', t)
        self.assertIn('92', t)


class EngineWithoutBrackets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.doc = run(sample_raw())

    def test_rfi_line_and_nothing_drawn(self):
        self.assertEqual(self.r['status'], 'CAD_GENERATED')
        self.assertEqual(self.r['visual_check']['status'], 'PASS', self.r['visual_check']['findings'])
        for sheet in ('FL-01', 'FL-02'):
            self.assertIn(RFI_LINE, texts(self.doc, sheet))
            self.assertEqual(bracket_symbols(self.doc, sheet), [])

    def test_rfi_in_the_register_and_no_new_blocker(self):
        rfis = self.r['coordination']['fixing_rfis']
        self.assertEqual(sorted(x['elevation'] for x in rfis), ['P1', 'P2'])
        self.assertTrue(all(x['subject'] == 'BRACKETS / ANCHORS' and x['questions'] for x in rfis))
        self.assertEqual(self.r['coordination']['section_rfi_count'], 0)
        self.assertNotIn('SECTION_DETAILS_PENDING', self.r['blockers'])

    def test_quantities_withheld(self):
        q = {r['part']: r for r in self.r['detail_package']['quantities']}
        self.assertIsNone(q['PART 1']['brackets'])
        self.assertIsNone(q['TOTAL']['brackets'])
        self.assertIsNone(q['TOTAL']['anchors'])
        self.assertIn('RFI', texts(self.doc, 'QT-01'))


class EngineUnverifiedAndShort(unittest.TestCase):
    def test_unverified_field_is_rfi(self):
        r, doc = run(sample_raw(bracket_set(max_spacing_mm=d(600, verified=False))))
        rfis = r['coordination']['fixing_rfis']
        self.assertEqual(len(rfis), 2)
        self.assertTrue(all(any('max_spacing_mm' in q for q in x['questions']) for x in rfis))
        self.assertEqual(bracket_symbols(doc, 'FL-01'), [])
        self.assertTrue(any(t.startswith('BRACKETS / ANCHORS: RFI') for t in texts(doc, 'FL-01')))

    def test_wall_override_and_short_channels(self):
        raw = sample_raw(bracket_set())
        wall = next(w for w in raw['walls'] if w['elevation'] == 'P2')
        wall['fixing_brackets'] = bracket_set(end_distance_mm=d(900))        # P2 channels are 1700 mm: 2 x 900 > 1700
        r, doc = run(raw)
        fbk = r['detail_package']['fixing_brackets']
        self.assertEqual(fbk['P1']['status'], 'LAID_OUT')
        self.assertEqual(fbk['P2']['status'], 'RFI_REQUIRED')
        self.assertEqual(len(fbk['P2']['short_channels']), 4)
        self.assertEqual(len(bracket_symbols(doc, 'FL-02')), 0)
        self.assertEqual([x['elevation'] for x in r['coordination']['fixing_rfis']], ['P2'])
        self.assertEqual(r['visual_check']['status'], 'PASS', r['visual_check']['findings'])


class NonDqUnchanged(unittest.TestCase):
    def test_input_ignored_outside_dq(self):
        raw = base_fixture()
        self.assertNotEqual(raw.get('drawing_style'), 'DQ')
        r0, _ = run(copy.deepcopy(raw))
        raw['fixing_brackets'] = bracket_set()
        r1, _ = run(raw)
        self.assertEqual(r0['status'], r1['status'])
        self.assertEqual(r0['layouts'], r1['layouts'])
        self.assertEqual(r0['blockers'], r1['blockers'])
        self.assertNotIn('fixing_brackets', r1['detail_package'])
        self.assertNotIn('fixing_rfis', r1['coordination'])


if __name__ == '__main__':
    unittest.main()
