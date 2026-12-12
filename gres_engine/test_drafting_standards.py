"""General drafting rules (drafting_standards/standards.json) applied to the generated drawing.

Seen before this change: every layer printed at the same line width, details sat at 1:4.01 /
1:7.96 (not standard scales) and the corner detail's dimension text plotted at 1.38 mm.
"""
import copy
import tempfile
import unittest

import ezdxf

import drafting_standards as ds
from guarded_draftsman import generate
from test_base_detail import base_fixture
from test_corner_detail import corner_fixture
from test_merge_guard import lookup


def build(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


class Database(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(ds.validate_standards(ds.load()), [])

    def test_validation_catches_errors(self):
        s = copy.deepcopy(ds.load())
        s['line_classes']['THIN']['width_mm'] = 0.2
        s['layer_classes']['GR-X'] = 'NOPE'
        s['lettering']['roles_mm']['label'] = 3
        s['scales']['by_view']['DETAIL']['preferred'] = 3
        errors = ' | '.join(ds.validate_standards(s))
        for part in ('THIN', 'GR-X', 'label', 'DETAIL'):
            self.assertIn(part, errors)


class SmallRules(unittest.TestCase):
    def test_choose_scale(self):
        self.assertEqual(ds.choose_scale(1 / 4.01), 5)
        self.assertEqual(ds.choose_scale(1 / 7.96), 10)
        self.assertEqual(ds.choose_scale(1 / 5), 5)
        self.assertEqual(ds.choose_scale(0.6), 2)
        with self.assertRaises(ValueError):
            ds.choose_scale(0)
        self.assertTrue(ds.scale_allowed(5))
        self.assertFalse(ds.scale_allowed(50))

    def test_text_levels_grids_numbers(self):
        self.assertEqual(ds.text_height('label', 10), 25)
        self.assertEqual(ds.format_level(0), '+/-0.000')
        self.assertEqual(ds.format_level(3.15), '+3.150')
        self.assertEqual(ds.format_level(-0.45), '-0.450')
        g = ds.grid_labels(26)
        self.assertNotIn('I', g)
        self.assertNotIn('O', g)
        self.assertEqual(g[:3], ['A', 'B', 'C'])
        self.assertEqual(g[22], 'AA')
        self.assertEqual(ds.grid_labels(3, 'NUMBERS'), ['1', '2', '3'])
        self.assertEqual(ds.drawing_number('grs', 'grs', 'zz', 'xx', 'DR', 'A', 12), 'GRS-GRS-ZZ-XX-DR-A-0012')
        with self.assertRaises(ValueError):
            ds.drawing_number('GRS', 'GRS', 'ZZ', 'XX', 'XX', 'A', 1)
        self.assertTrue(any('DO NOT SCALE' in n for n in ds.general_notes()))


class GeneratedDrawing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.doc = build(corner_fixture(insulation=50))
        cls.rb, cls.docb = build(base_fixture())

    def test_audit_passes_and_is_reported(self):
        for r in (self.r, self.rb):
            self.assertEqual(r['status'], 'CAD_GENERATED')
            self.assertTrue(r['drafting_audit']['passed'], r['drafting_audit']['findings'])

    def test_line_widths_by_class(self):
        lw = {l.dxf.name: l.dxf.lineweight for l in self.doc.layers}
        self.assertEqual(lw['GR-SECTION-STONE'], 50)
        self.assertEqual(lw['GR-SECTION-SUBSTRATE'], 35)
        self.assertEqual(lw['GR-SECTION-FRAME'], 25)
        self.assertEqual(lw['GR-SECTION-DIM'], 18)
        self.assertEqual(lw['GR-DIM-EXT'], 13)
        self.assertEqual(lw['GR-BORDER'], 70)
        self.assertEqual(self.doc.layers.get('VIEWPORTS').dxf.plot, 0)
        self.assertEqual(self.doc.layers.get('GR-GRID').dxf.linetype, 'GR-CENTER')
        self.assertEqual(self.doc.header['$LWDISPLAY'], 1)

    def test_hatch_lines_thin(self):
        for b in self.doc.blocks:
            for h in b.query('HATCH'):
                if h.dxf.solid_fill == 0:
                    self.assertEqual(h.dxf.lineweight, 13, (b.name, h.dxf.pattern_name))

    def test_details_at_standard_scales_with_label(self):
        scales = {}
        ids = {d['id']: d['side'] for d in self.r['detail_package']['details'] + self.rb['detail_package']['details']}
        for doc in (self.doc, self.docb):
            for lay in doc.layouts:
                if not lay.name.startswith('DT-'):
                    continue
                texts = {t.dxf.text for t in lay.query('TEXT')}
                for i in lay.query('INSERT'):
                    n = 1 / i.dxf.xscale
                    self.assertAlmostEqual(n, round(n))
                    self.assertIn(f'SCALE 1:{round(n)}', texts)
                    scales[ids[i.dxf.name]] = round(n)
        self.assertEqual(scales['JAMB_LEFT'], 5)
        self.assertEqual(scales['WALL_CORNER'], 10)
        self.assertEqual(scales['WALL_BASE'], 10)

    def test_annotation_plots_at_lettering_sizes(self):
        """Labels 2.5 mm, titles 3.5 mm, notes 1.8 mm, dimensions 2.5 mm on paper at every scale."""
        for lay in self.doc.layouts:
            if not lay.name.startswith('DT-'):
                continue
            for i in lay.query('INSERT'):
                k = i.dxf.xscale
                b = self.doc.blocks[i.dxf.name]
                for t in b.query('TEXT'):
                    h = round(t.dxf.height * k, 3)
                    if t.dxf.layer == 'GR-SECTION-LABEL':
                        self.assertEqual(h, 2.5, t.dxf.text)
                    elif t.dxf.text.startswith('SECTION: '):
                        self.assertEqual(h, 3.5, t.dxf.text)
                    else:
                        self.assertEqual(h, 1.8, t.dxf.text)
                for dim in b.query('DIMENSION'):
                    for mt in self.doc.blocks[dim.dxf.geometry].query('MTEXT'):
                        self.assertAlmostEqual(mt.dxf.char_height * k, 2.5, 3)
                        self.assertNotRegex(mt.text, r'\.0+$')

    def test_scale_note_under_each_detail(self):
        for d in self.r['detail_package']['details']:
            if d['missing']:
                continue
            texts = [t.dxf.text for t in self.doc.blocks[d['id']].query('TEXT')]
            self.assertTrue(any(t.startswith('SCALE 1:') and t.endswith('DIMENSIONS FROM VERIFIED PROJECT DATA ONLY') for t in texts))

    def test_audit_catches_breaks(self):
        doc = self.doc
        lay = doc.layouts.get('DT-001')
        ins = next(iter(lay.query('INSERT')))
        old = ins.dxf.xscale
        ins.dxf.xscale = ins.dxf.yscale = 1 / 4.01
        doc.layers.get('GR-SECTION-STONE').dxf.lineweight = 25
        lay.add_text('TOO SMALL', height=1.2)
        try:
            f = ' | '.join(ds.audit(doc, self.r['detail_package'])['findings'])
        finally:
            ins.dxf.xscale = ins.dxf.yscale = old
            doc.layers.get('GR-SECTION-STONE').dxf.lineweight = 50
        for part in ('at 1:4.01, not a standard detail scale', 'GR-SECTION-STONE: line width 0.25 mm', '"TOO SMALL" 1.2 mm < 1.8'):
            self.assertIn(part, f)

    def test_every_sheet_follows_the_rules(self):
        """Seen before: elevation sheets drawn at A1 on an A3 page setup (text printed at ~0.6 mm),
        about 200 texts under 1.8 mm, no title block on detail / schedule sheets."""
        for r in (self.r, self.rb):
            self.assertEqual(r['drafting_audit']['findings'], [])
            self.assertEqual(r['drafting_audit']['legacy_findings'], [])

    def test_title_block_on_every_sheet(self):
        for lay in self.docb.layouts:
            if lay.name in ('Model', 'Layout1'):
                continue
            texts = [t.dxf.text for t in lay.query('TEXT')]
            for field in ('DWG NO: ', 'REV: ', 'DATE: ', 'STATUS: ', 'SCALE: ', 'DRAWN: '):
                self.assertTrue(any(t.startswith(field) for t in texts), (lay.name, field))
            self.assertIn('STATUS: S0 WIP - NOT FOR CONSTRUCTION', texts)
            self.assertTrue(any(t.startswith('CHECKED: -') or 'CHK: -' in t for t in texts), lay.name)  # never invented

    def test_elevation_sheets_a1_at_standard_scale(self):
        for name in ('SD-02', 'SD-03'):
            lay = self.docb.layouts.get(name)
            self.assertEqual((lay.dxf.paper_width, lay.dxf.paper_height), (841, 594))
            titles = [t.dxf.text for t in lay.query('TEXT') if 'ELEVATION' in t.dxf.text and 'SCALE 1:' in t.dxf.text]
            self.assertEqual(len(titles), 2)
            for t in lay.query('TEXT[layer=="GR-PANEL-ID"]'):
                self.assertGreaterEqual(t.dxf.height, 1.8)
        self.assertTrue(any(t.dxf.text.startswith('STONE SETTING-OUT PLAN - SCALE 1:') for t in self.docb.layouts.get('SD-01').query('TEXT')))

    def test_opening_label_inside_opening(self):
        lay = self.docb.layouts.get('SD-02')
        rects = [e for e in lay.query('LWPOLYLINE[layer=="GR-OPENING"]')]
        labels = [t for t in lay.query('TEXT[layer=="GR-CALLOUT"]') if 'JAMB-HEAD-SILL' in t.dxf.text]
        self.assertTrue(labels)
        for t in labels:
            p = t.dxf.insert
            self.assertTrue(any(min(x for x, *_ in r.get_points()) < p.x < max(x for x, *_ in r.get_points()) and
                                min(y for _, y, *_ in r.get_points()) < p.y < max(y for _, y, *_ in r.get_points()) for r in rects))

    def test_detail_callouts_on_elevations(self):
        """Every detail is marked on its elevation: bubble with view number over sheet number."""
        pkg = self.r['detail_package']
        for elev, sheet in (('A', 'SD-02'), ('B', 'SD-02'), ('C', 'SD-03'), ('D', 'SD-03')):
            lay = self.doc.layouts.get(sheet)
            texts = [t.dxf.text for t in lay.query('TEXT') if t.dxf.layer in ('GR-CALLOUT', 'GR-RFI')]
            for d in pkg['details']:
                if d.get('elevation') != elev:
                    continue
                if d['missing']:
                    self.assertIn('RFI', texts)
                else:
                    self.assertIn(pkg['sheet_numbers'][d['sheet']], texts)  # printed sheet number (1-n)
                    self.assertIn(str(d['view']), texts)
        n_bubbles = sum(len(self.doc.layouts.get(x).query('CIRCLE')) for x in ('SD-02', 'SD-03'))
        self.assertEqual(n_bubbles, len(pkg['details']))

    def test_rfi_detail_gets_rfi_bubble(self):
        raw = corner_fixture(insulation=50)
        raw['walls'][0]['openings'][0]['termination'].pop('joint_mm')
        r, doc = build(raw)
        texts = [t.dxf.text for t in doc.layouts.get('SD-02').query('TEXT[layer=="GR-RFI"]')]
        self.assertGreaterEqual(texts.count('RFI'), 1)
        self.assertTrue(r['drafting_audit']['passed'], r['drafting_audit']['findings'])

    def test_one_terminator_style(self):
        for b in self.doc.blocks:
            for dim in b.query('DIMENSION'):
                names = {i.dxf.name for i in self.doc.blocks[dim.dxf.geometry].query('INSERT')}
                self.assertEqual(names, {'_ARCHTICK'})

    def test_overlap_check_catches_text_on_text(self):
        doc = ezdxf.readfile(self.r['dxf'])
        lay = doc.layouts.get('SD-02')
        p = next(iter(lay.query('TEXT[layer=="GR-PANEL-ID"]'))).dxf.insert
        lay.add_text('OVERLAPPING NOTE', height=2.5, dxfattribs={'insert': p})
        f = ds.audit(doc, self.r['detail_package'])['findings']
        self.assertTrue(any('overlaps "OVERLAPPING NOTE"' in x or '"OVERLAPPING NOTE" overlaps' in x for x in f), f)

    def test_snap_text_height(self):
        self.assertEqual([ds.snap_text_height(h) for h in (1.15, 2.2, 2.7, 3.1, 4.5)], [1.8, 2.5, 2.5, 3.5, 5.0])


if __name__ == '__main__':
    unittest.main()
