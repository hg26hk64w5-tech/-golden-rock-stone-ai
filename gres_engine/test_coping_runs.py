"""Coping runs (roof parapet and pool coping): pieces along each verified run, marks per
identical piece, running metres, CP sheets in the DQ style and RM on QT-01.
Synthetic data only (sample_parts.py, projects/SAMPLE_DQ.json)."""
import copy
import tempfile
import unittest

import ezdxf

import coping_runs
from guarded_draftsman import generate
from test_explicit_parts import small_payload
from test_merge_guard import fixture, lookup
from visual_check import check_layout


def d(value, unit='mm', source='SYNTHETIC TEST DATA'):
    return dict(value=value, unit=unit, verified=True, source=source)


def coping_set(sid='PC1', kind='PARAPET', layout='EQUAL', runs=(('R1', 10450),), width=300, thickness=30,
               max_piece=1200, joint=5, name='ROOF PARAPET COPING', material='EWMB-01'):
    return dict(id=sid, kind=d(kind, None), name=d(name, None), material_code=d(material, None),
                runs=[dict(id=rid, length_mm=d(L)) for rid, L in runs],
                coping_width_mm=d(width), thickness_mm=d(thickness), max_piece_length_mm=d(max_piece),
                joint_mm=d(joint), piece_layout=d(layout, None))


class RunLayout(unittest.TestCase):
    # hand check, run 10450 mm, pieces up to 1200 mm, joints 5 mm:
    #   EQUAL: 8 pieces need (10450 - 35) / 8 = 1301.9 > 1200, so 9 pieces of (10450 - 40) / 9 = 1156.67
    #   FULL_THEN_CUT: 8 full pieces + 8 joints = 9640, cut piece 10450 - 9640 = 810
    def test_equal(self):
        p = coping_runs.layout_run(10450, 1200, 5, 'EQUAL')
        self.assertEqual(len(p), 9)
        for x in p:
            self.assertAlmostEqual(x['length_mm'], 10410 / 9, places=6)
        self.assertAlmostEqual(p[0]['start_mm'], 0)
        self.assertAlmostEqual(p[-1]['end_mm'], 10450, places=6)
        for a, b in zip(p, p[1:]):
            self.assertAlmostEqual(b['start_mm'] - a['end_mm'], 5, places=6)

    def test_full_then_cut(self):
        p = coping_runs.layout_run(10450, 1200, 5, 'FULL_THEN_CUT')
        self.assertEqual([round(x['length_mm'], 6) for x in p], [1200] * 8 + [810])
        self.assertAlmostEqual(p[-1]['end_mm'], 10450, places=6)

    def test_exact_fit_has_no_cut_piece(self):
        self.assertEqual([x['length_mm'] for x in coping_runs.layout_run(2405, 1200, 5, 'FULL_THEN_CUT')], [1200, 1200])
        self.assertEqual(len(coping_runs.layout_run(2405, 1200, 5, 'EQUAL')), 2)

    def test_short_run_is_one_piece(self):
        self.assertEqual([x['length_mm'] for x in coping_runs.layout_run(700, 1200, 5, 'FULL_THEN_CUT')], [700])

    def test_leftover_smaller_than_a_joint_is_refused(self):
        with self.assertRaises(ValueError):
            coping_runs.layout_run(2408, 1200, 5, 'FULL_THEN_CUT')   # 3 mm left after the joint


class Build(unittest.TestCase):
    def test_rm_and_marks(self):
        pkg = coping_runs.build([coping_set(layout='FULL_THEN_CUT', runs=(('R1', 10450), ('R2', 10450), ('R3', 3610)))])
        s = pkg['sets'][0]
        self.assertEqual(s['status'], 'READY')
        self.assertAlmostEqual(s['run_rm'], 24.51, places=6)            # 10.45 + 10.45 + 3.61
        # R3: 3 x 1200 + 2 joints = 3610 exactly: three full pieces, no cut
        lengths = sorted(round(p['length_mm'], 3) for r in s['runs'] for p in r['pieces'])
        self.assertEqual(lengths, [810, 810] + [1200] * 19)
        rows = {r['mark']: r for r in pkg['schedule']}
        self.assertEqual(sorted((r['length_mm'], r['qty']) for r in rows.values()), [(810, 2), (1200, 19)])
        full = next(r for r in rows.values() if r['length_mm'] == 1200)
        self.assertAlmostEqual(full['rm'], 22.8, places=6)
        self.assertEqual((full['width_mm'], full['thickness_mm']), (300, 30))
        marks = {p['mark'] for r in s['runs'] for p in r['pieces'] if round(p['length_mm']) == 1200}
        self.assertEqual(len(marks), 1)                                 # identical pieces share one mark
        self.assertAlmostEqual(s['stone_m'] + s['joints_m'], s['run_rm'], places=6)

    def test_different_size_is_a_different_mark(self):
        pkg = coping_runs.build([coping_set('PC1', layout='FULL_THEN_CUT', runs=(('R1', 2405),)),
                                 coping_set('PL1', kind='POOL', layout='FULL_THEN_CUT', runs=(('R1', 2405),), width=350,
                                            name='POOL COPING')])
        self.assertEqual(len(pkg['schedule']), 2)
        self.assertEqual(len({r['mark'] for r in pkg['schedule']}), 2)

    def test_missing_or_unverified_field_is_rfi(self):
        bad = coping_set()
        bad.pop('joint_mm')
        unverified = coping_set('PC2')
        unverified['max_piece_length_mm']['verified'] = False
        pkg = coping_runs.build([bad, unverified, coping_set('PC3')])
        st = {s['id']: s for s in pkg['sets']}
        self.assertEqual(st['PC1']['status'], 'RFI_REQUIRED')
        self.assertTrue(any('joint_mm' in q for q in st['PC1']['questions']))
        self.assertTrue(any('max_piece_length_mm' in q for q in st['PC2']['questions']))
        self.assertEqual(st['PC1']['runs'], [])                        # nothing laid out for an RFI set
        self.assertEqual(st['PC3']['status'], 'READY')
        self.assertEqual([w['id'] for w in pkg['withheld']], ['PC1', 'PC2'])

    def test_bad_geometry_is_rfi(self):
        cases = [dict(joint=1200), dict(max_piece=-5), dict(width=float('nan')), dict(runs=(('R 1', 1000),)),
                 dict(runs=(('R1', 1000), ('R1', 2000))), dict(layout='RANDOM'), dict(kind='ROOF'), dict(runs=())]
        for c in cases:
            s = coping_runs.build([coping_set(**c)])['sets'][0]
            self.assertEqual(s['status'], 'RFI_REQUIRED', c)
            self.assertTrue(s['questions'], c)
        s = coping_runs.build([coping_set(sid='P C')])['sets'][0]
        self.assertEqual(s['status'], 'RFI_REQUIRED')
        wrong_unit = coping_set()
        wrong_unit['coping_width_mm']['unit'] = 'cm'
        self.assertEqual(coping_runs.build([wrong_unit])['sets'][0]['status'], 'RFI_REQUIRED')


class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw, _ = small_payload()
        bad = coping_set('PL9', kind='POOL', name='POOL COPING EAST')
        bad.pop('thickness_mm')
        raw['copings'] = [coping_set('PC1', layout='EQUAL', runs=(('R1', 10450), ('R2', 6200))),
                          coping_set('PL1', kind='POOL', layout='FULL_THEN_CUT', name='POOL COPING', width=350,
                                     runs=(('N', 10450), ('S', 10450), ('E', 4200), ('W', 4200))),
                          bad]
        cls.raw = raw
        cls.r = generate(raw, lookup(raw), tempfile.mkdtemp())
        cls.doc = ezdxf.readfile(cls.r['dxf'])
        cls.texts = lambda self, s: [t.dxf.text for t in self.doc.layouts.get(s).query('TEXT')]

    def test_generated_and_audits_pass(self):
        r = self.r
        self.assertEqual(r['status'], 'CAD_GENERATED')
        self.assertTrue(r['drafting_audit']['passed'], r['drafting_audit']['findings'])
        self.assertTrue(r['method_audit']['passed'], r['method_audit']['findings'])
        self.assertIn('COPING_DATA_MISSING', r['blockers'])
        cp = [f for f in r['visual_check']['findings'] if f['sheet'].startswith('CP-')]
        self.assertIn('CP-01', r['visual_check']['sheets_checked'])
        self.assertEqual(cp, [])

    def test_cp_sheets_numbered_in_the_group(self):
        n = self.r['detail_package']['sheet_numbers']
        names = [l.name for l in self.doc.layouts]
        cps = sorted(x for x in names if x.startswith('CP-'))
        self.assertGreaterEqual(len(cps), 3)                            # two sets + the withheld list
        for s in cps:
            self.assertIn(s, n)
            self.assertRegex(n[s], r'^1-\d+$')
        self.assertEqual(sorted(n.values(), key=lambda v: int(v.split('-')[1])),
                         [f'1-{i}' for i in range(1, len(n) + 1)])     # one continuous group numbering
        t = self.texts('CP-01')
        self.assertIn('Coping Layout', t)
        self.assertIn('ROOF PARAPET COPING', t)
        self.assertIn('SHEET NO.:', t)
        self.assertIn(n['CP-01'], t)

    def test_cp_sheet_content(self):
        t = self.texts('CP-01')
        self.assertTrue(any('SCALE 1:' in x for x in t))
        self.assertIn('115.67', t)                                      # 9 equal pieces of 1156.67 mm, in cm
        self.assertIn('1045', t)                                        # the run overall, in cm
        self.assertTrue(any(x.startswith('CG-') for x in t))
        self.assertTrue(any('RM' in x and '16.65' in x for x in t))     # 10.45 + 6.20 run metres
        for e in self.doc.layouts.get('CP-01'):
            if e.dxftype() == 'TEXT':
                self.assertGreaterEqual(e.dxf.height, 1.8 - 1e-9)
        self.assertEqual(check_layout(self.doc.layouts.get('CP-01')), [])

    def test_rfi_set_withheld_and_listed(self):
        cp = self.r['detail_package']['copings']
        self.assertEqual([w['id'] for w in cp['withheld']], ['PL9'])
        all_text = [x for s in (l.name for l in self.doc.layouts if l.name.startswith('CP-')) for x in self.texts(s)]
        self.assertTrue(any('PL9' in x and 'RFI - WITHHELD' in x for x in all_text))
        self.assertTrue(any('thickness_mm' in x for x in all_text))
        self.assertFalse(any('POOL COPING EAST' == x for x in all_text))   # its title strip is not drawn as a set
        drawn = {s['id'] for s in cp['sets'] if s['status'] == 'READY'}
        self.assertEqual(drawn, {'PC1', 'PL1'})

    def test_quantities_include_rm(self):
        q = {r['set']: r for r in self.r['detail_package']['coping_quantities']}
        self.assertAlmostEqual(q['PC1']['rm'], 16.65, places=6)
        self.assertAlmostEqual(q['PL1']['rm'], 29.3, places=6)
        self.assertIsNone(q['PL9']['rm'])
        self.assertAlmostEqual(q['TOTAL']['rm'], 45.95, places=6)
        t = self.texts('QT-01')
        self.assertTrue(any('RUN RM' in x for x in t))
        self.assertIn('45.95', t)
        self.assertIn('RFI - WITHHELD', t)
        self.assertEqual(check_layout(self.doc.layouts.get('QT-01')), [])

    def test_all_rfi_still_generates(self):
        raw = copy.deepcopy(self.raw)
        raw['copings'] = [raw['copings'][2]]
        r = generate(raw, lookup(raw), tempfile.mkdtemp())
        self.assertEqual(r['status'], 'CAD_GENERATED')
        self.assertTrue(r['drafting_audit']['passed'], r['drafting_audit']['findings'])
        doc = ezdxf.readfile(r['dxf'])
        cps = [l.name for l in doc.layouts if l.name.startswith('CP-')]
        self.assertEqual(cps, ['CP-01'])
        self.assertFalse(doc.layouts.get('CP-01').query('LWPOLYLINE[layer=="GR-JOINT"]'))   # nothing drawn

    def test_no_copings_no_cp_sheets(self):
        raw = copy.deepcopy(self.raw)
        raw.pop('copings')
        r = generate(raw, lookup(raw), tempfile.mkdtemp())
        self.assertEqual(r['status'], 'CAD_GENERATED')
        self.assertFalse([k for k in r['layouts'] if k.startswith('CP-')])
        self.assertNotIn('COPING_DATA_MISSING', r['blockers'])


class NonDQ(unittest.TestCase):
    def test_default_style_unaffected(self):
        raw = fixture()
        raw['copings'] = [coping_set()]
        r = generate(raw, lookup(raw), tempfile.mkdtemp())
        self.assertEqual(r['status'], 'CAD_GENERATED')
        self.assertFalse([k for k in r['layouts'] if k.startswith('CP-')])
        self.assertNotIn('copings', r['detail_package'])
        self.assertNotIn('COPING_DATA_MISSING', r['blockers'])


if __name__ == '__main__':
    unittest.main()
