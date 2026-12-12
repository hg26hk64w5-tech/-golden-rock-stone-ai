"""Company house style: dimensions in mm (drawing style DQ: cm), every panel joint dimensioned with the stone area,
material legend, client / location / project no. in the title block, sheets numbered by group
(1-1, 1-2 ...), approved fixing components as project data, the company on the title block per
project. Uses the synthetic profile projects/SAMPLE_DQ.json (not a real project)."""
import tempfile
import unittest

import ezdxf

import drafting_standards as ds
from guarded_draftsman import generate
from project_profiles import apply_profile, load_profile, validate_profile
from test_base_detail import base_fixture
from test_corner_detail import corner_fixture
from test_merge_guard import lookup

SAMPLE = load_profile('SAMPLE_DQ')


def build(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def texts(lay):
    return [t.dxf.text for t in lay.query('TEXT')]


class Units(unittest.TestCase):
    def test_fmt_length_cm_for_dq(self):
        dq = ds.load(style='DQ')
        self.assertEqual([ds.fmt_length(x, dq) for x in (25, 41, 2.5, 110, 995, 1050)], ['2.5', '4.1', '0.25', '11', '99.5', '105'])

    def test_fmt_length_mm_for_every_other_project(self):
        self.assertEqual([ds.fmt_length(x) for x in (25, 41, 2.5, 110, 995, 1050)], ['25', '41', '2.5', '110', '995', '1050'])

    def detail_dimensions(self, raw, rules):
        r, doc = build(raw)
        seen = set()
        for d in r['detail_package']['details']:
            if d['missing']:
                continue
            for dim in doc.blocks[d['id']].query('DIMENSION'):
                shown = [m.text for m in doc.blocks[dim.dxf.geometry].query('MTEXT')]
                self.assertEqual(shown, [ds.fmt_length(dim.get_measurement(), rules)])
                seen.add(shown[0])
        return seen

    def test_detail_dimensions_read_mm_of_the_measured_length(self):
        seen = self.detail_dimensions(corner_fixture(insulation=50), ds.load(style=None))
        self.assertIn('25', seen)    # 25 mm stone
        self.assertIn('110', seen)   # 110 mm cavity

    def test_dq_detail_dimensions_read_cm_of_the_measured_length(self):
        seen = self.detail_dimensions(apply_profile(base_fixture(), SAMPLE), ds.load(style='DQ'))
        self.assertTrue(seen)        # every detail dimension reads the cm value of its measured length

    def test_unit_note_on_sheets(self):
        r, doc = build(base_fixture())
        sd = texts(doc.layouts.get('SD-02'))
        self.assertTrue(any('ALL DIMENSIONS IN MILLIMETRES' in t for t in sd))
        self.assertFalse(any('IN CM' in t for t in sd))
        self.assertIn('W x H mm', texts(doc.layouts.get('SN-01')))


class Elevations(unittest.TestCase):
    """Default (GRES) sheet set with the sample project data."""
    @classmethod
    def setUpClass(cls):
        raw = apply_profile(base_fixture(), dict(SAMPLE, drawing_style=None))
        cls.r, cls.doc = build(raw)

    def test_chain_dimensions_close_on_the_overall(self):
        lay = self.doc.layouts.get('SD-02')
        values = [t.dxf.text for t in lay.query('TEXT[layer=="GR-DIMS"]')]
        horizontal = [float(t.dxf.text) for t in lay.query('TEXT[layer=="GR-DIMS"]') if round(t.dxf.rotation) % 360 == 0]
        overall_w = 4200.0  # base fixture wall A: 4200 mm, written in mm (not a DQ project)
        self.assertIn('4200', values)
        chain = [v for v in horizontal if v != overall_w]
        self.assertAlmostEqual(sum(chain) / 2, overall_w)  # two elevations on the sheet, same width
        self.assertGreater(len(chain), 4)

    def test_title_carries_material_code_and_area(self):
        titles = [t for t in texts(self.doc.layouts.get('SD-02')) if 'ELEVATION - ' in t]
        self.assertEqual(len(titles), 2)
        for t in titles:
            self.assertIn('SCALE 1:', t)
            self.assertIn('TRAV', t)                # the wall's material code
            self.assertRegex(t, r'STONE FACE \d+\.\d\d SQM')

    def test_material_legend(self):
        t = texts(self.doc.layouts.get('SD-02'))
        self.assertIn('LEGEND', t)
        self.assertIn('EWMB-01  -  SAMPLE BEIGE STONE 20 MM', t)
        self.assertIn('EWST-02  -  -', t)           # description not stated: shown as '-'

    def test_title_block_per_project(self):
        for name in ('SD-02', 'DT-001', 'SN-01', 'FX-01'):
            t = texts(self.doc.layouts.get(name))
            joined = ' | '.join(t)
            self.assertIn('SAMPLE CO', joined, name)
            self.assertIn('SMP-00-001', joined, name)
            self.assertIn('SAMPLE CLIENT LLC', joined, name)
            self.assertIn('SAMPLE CITY', joined, name)
        self.assertNotIn('GOLDEN ROCK MARBLE', ' '.join(texts(self.doc.layouts.get('SD-02'))))

    def test_group_sheet_numbers_everywhere(self):
        numbers = self.r['detail_package']['sheet_numbers']
        self.assertEqual(numbers['SD-02'], '1-1')
        self.assertEqual(numbers['SD-03'], '1-2')
        self.assertEqual(sorted(numbers.values(), key=lambda x: int(x.split('-')[1])),
                         [f'1-{i}' for i in range(1, len(numbers) + 1)])
        for lay in self.doc.layouts:
            if lay.name in ('Model', 'Layout1'):
                continue
            self.assertIn(lay.name, numbers)
            self.assertIn(f'SHEET NO: {numbers[lay.name]}', texts(lay))
        bubble = [t for t in texts(self.doc.layouts.get('SD-02')) if t in numbers.values()]
        self.assertIn(numbers['DT-001'], bubble)   # callouts point at the printed sheet number
        self.assertTrue(self.r['drafting_audit']['passed'], self.r['drafting_audit']['findings'])

    def test_fixing_schedule_and_labels(self):
        dp = self.r['detail_package']
        self.assertEqual(dp['fixing_schedule'][0]['components'], SAMPLE['fixing_components']['value'])
        fx = texts(self.doc.layouts.get('FX-01'))
        for c in SAMPLE['fixing_components']['value']:
            self.assertIn(c, fx)
        ready = [d for d in dp['details'] if not d['missing']]
        self.assertTrue(ready)
        for d in ready:
            self.assertNotIn('FIXING_CONNECTION_DESIGN_PENDING', d['holds'])
            labels = [t.dxf.text for t in self.doc.blocks[d['id']].query('TEXT')]
            self.assertIn('SPRING NUT + BOLT - SEE FIXING SCHEDULE', labels)
            self.assertNotIn('SPRING NUT + BOLT - DESIGN PENDING', labels)


class FixingComponentsAreData(unittest.TestCase):
    def test_without_components_design_stays_pending(self):
        r, doc = build(base_fixture())
        d = next(x for x in r['detail_package']['details'] if not x['missing'])
        self.assertIn('FIXING_CONNECTION_DESIGN_PENDING', d['holds'])
        self.assertNotIn('FX-01', [l.name for l in doc.layouts])

    def test_unverified_components_are_an_rfi(self):
        raw = base_fixture()
        raw['walls'][0]['installation']['fixing_components'] = dict(value=['X'], verified=False, source='S')
        r, _ = build(raw)
        wa = [d for d in r['detail_package']['details'] if d['wall_id'] == raw['walls'][0]['id']]
        self.assertTrue(wa and all('installation.fixing_components' in d['missing'] for d in wa))


class Profiles(unittest.TestCase):
    def test_sample_profile(self):
        self.assertEqual(validate_profile(SAMPLE), [])
        self.assertEqual(SAMPLE['owner'], 'SAMPLE CO')
        self.assertEqual(SAMPLE['project_no'], 'SMP-00-001')

    def test_apply_does_not_overwrite_payload(self):
        raw = base_fixture()
        raw['client'] = 'STATED IN PAYLOAD'
        out = apply_profile(raw, SAMPLE)
        self.assertEqual(out['client'], 'STATED IN PAYLOAD')
        self.assertEqual(out['owner'], 'SAMPLE CO')
        self.assertNotIn('owner', raw)              # input untouched
        self.assertTrue(all('fixing_components' in w['installation'] for w in out['walls']))

    def test_bad_profile_rejected(self):
        self.assertTrue(validate_profile(dict(owner='شركة')))   # Arabic on CAD labels
        self.assertTrue(validate_profile(dict(fixing_components=dict(value=['A'], verified=False, source='S'))))
        with self.assertRaises(ValueError):
            load_profile('../etc')


class DQStyle(unittest.TestCase):
    """drawing_style DQ: the DQ sheet set and title strip, drawn from project data."""
    @classmethod
    def setUpClass(cls):
        cls.raw = apply_profile(base_fixture(), SAMPLE)
        cls.r, cls.doc = build(cls.raw)
        cls.numbers = cls.r['detail_package']['sheet_numbers']

    def test_dq_package_order(self):
        self.assertEqual(self.r['status'], 'CAD_GENERATED')
        self.assertTrue(self.r['drafting_audit']['passed'], self.r['drafting_audit']['findings'])
        self.assertTrue(self.r['method_audit']['passed'], self.r['method_audit']['findings'])
        n = self.numbers
        self.assertEqual([n['HL-01'], n['HL-02'], n['PL-01'], n['PL-04']], ['1-1', '1-2', '1-3', '1-6'])
        names = [l.name for l in self.doc.layouts]
        self.assertFalse([x for x in names if x.startswith('SD-')])
        for x in ('HL-01', 'HL-02', 'PL-01', 'PL-02', 'PL-03', 'PL-04', 'NT-01', 'DT-001', 'FX-01', 'SN-01'):
            self.assertIn(x, names)

    def test_title_strip_on_every_sheet(self):
        for lay in self.doc.layouts:
            if lay.name in ('Model', 'Layout1'):
                continue
            self.assertEqual((lay.dxf.paper_width, lay.dxf.paper_height), (420, 297))
            t = texts(lay)
            for label in ('PROJECT TITLE:', 'LOCATION:', 'CLIENT :', 'SHEET TITLE :', 'SHEET NO.:', 'Rev.:', 'Date:', 'Project no.:'):
                self.assertIn(label, t, (lay.name, label))
            self.assertIn('SAMPLE CO', ' '.join(t))   # the company cell wraps before it shrinks
            self.assertIn(self.numbers[lay.name], t)
            self.assertIn('SMP-00-001', t)
            self.assertTrue(any(x.startswith('STATUS: S0 WIP') for x in t), lay.name)
            frames = sorted(tuple(round(c, 1) for p in e.get_points() for c in p[:2])
                            for e in lay.query('LWPOLYLINE[layer=="GR-BORDER"]') if len(e) == 4)
            self.assertIn((5.0, 5.0, 415.0, 5.0, 415.0, 291.7, 5.0, 291.7), frames)

    def test_parts_layout(self):
        lay = self.doc.layouts.get('PL-01')
        t = texts(lay)
        self.assertIn('PART 1', t)
        self.assertTrue(any(x.endswith('SQM') for x in t))
        dims = [float(x.dxf.text) for x in lay.query('TEXT[layer=="GR-DIMS"]') if round(x.dxf.rotation) % 360 == 0]
        overall = max(dims)
        self.assertAlmostEqual(sum(dims) - overall, overall)            # chain closes on the overall (cm)
        marks = [x.dxf.text for x in lay.query('TEXT[layer=="GR-PANEL-MARK"]')]
        self.assertTrue(marks and all(m.startswith('ST-') for m in marks))

    def test_highlighted_elevations(self):
        lay = self.doc.layouts.get('HL-01')
        self.assertIn('FRONT ELEVATION', texts(lay))
        self.assertIn('REAR ELEVATION', texts(lay))
        self.assertIn('LEGEND', texts(lay))
        fills = [h for h in lay.query('HATCH[layer=="GR-MATERIAL"]') if len(h.paths) > 1]
        self.assertEqual(len(fills), 2)                                    # one per elevation, openings left out
        views = self.r['detail_package']['view_transforms']
        for elev in ('A', 'B'):
            x0, y0, x1, y1 = views[elev]['bbox']
            self.assertEqual(views[elev]['sheet'], 'HL-01')
        bubbles = [c.dxf.center for c in lay.query('CIRCLE')]
        expected = [d for d in self.r['detail_package']['details'] if d.get('elevation') in ('A', 'B')]
        self.assertEqual(len(bubbles), len(expected))
        for c in bubbles:                                                  # every bubble outside its facade
            self.assertFalse(any(v['bbox'][0] < c.x < v['bbox'][2] and v['bbox'][1] < c.y < v['bbox'][3]
                                 for e, v in views.items() if v['sheet'] == 'HL-01'))

    def test_default_style_unchanged_without_profile_style(self):
        r, doc = build(base_fixture())
        self.assertIn('SD-02', [l.name for l in doc.layouts])
        self.assertNotIn('HL-01', [l.name for l in doc.layouts])


if __name__ == '__main__':
    unittest.main()
