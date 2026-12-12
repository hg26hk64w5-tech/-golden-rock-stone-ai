"""Stage 3, the visual checker: reads the sheets as plotted and returns problems to the draftsman.

It never edits the drawing. Unit tests on small synthetic sheets for each check, then the whole
chain: generate() reports the check, a RETURNED check blocks release, and the project fixtures
must come out clean (that drove the fixes in the drawing code it found on first run).
"""
import tempfile
import unittest

import ezdxf

from visual_check import check_sheets, render_findings


def sheet():
    doc = ezdxf.new(setup=True)
    lay = doc.layouts.new('DT-001')
    return doc, lay


def codes(rep):
    return sorted(f['code'] for f in rep['findings'])


class Checks(unittest.TestCase):
    def test_clean_sheet_passes(self):
        doc, lay = sheet()
        lay.add_text('STONE CLADDING 25 MM', height=2.5, dxfattribs={'insert': (10, 10)})
        lay.add_text('JOINT 5 MM', height=2.5, dxfattribs={'insert': (10, 20)})
        rep = check_sheets(doc)
        self.assertEqual(rep['status'], 'PASS')
        self.assertEqual(rep['sheets_checked'], ['DT-001'])

    def test_small_text_in_a_scaled_block(self):
        doc, lay = sheet()
        b = doc.blocks.new('D-X')
        b.add_text('LABEL', height=12)
        lay.add_blockref('D-X', (50, 50), dxfattribs={'xscale': .1, 'yscale': .1})   # plots 1.2 mm
        rep = check_sheets(doc)
        self.assertEqual(rep['status'], 'RETURNED')
        f = rep['findings'][0]
        self.assertEqual((f['code'], f['detail_id'], f['owner']), ('TEXT_TOO_SMALL', 'D-X', 'DRAFTSMAN'))

    def test_overlapping_texts_and_dimension_figures(self):
        doc, lay = sheet()
        lay.add_text('ANCHOR 3 MM', height=2.5, dxfattribs={'insert': (10, 10)})
        lay.add_text('GROOVE 7 x 15', height=2.5, dxfattribs={'insert': (12, 10.5)})
        self.assertEqual(codes(check_sheets(doc)), ['TEXT_OVERLAP'])
        doc, lay = sheet()
        lay.add_linear_dim(base=(0, 5), p1=(0, 0), p2=(40, 0), override={'dimtxt': 2.5}).render()
        lay.add_text('NOTE', height=2.5, dxfattribs={'insert': (18, 5)})                # on the figure
        self.assertIn('TEXT_OVERLAP', codes(check_sheets(doc)))

    def test_crossing_leaders(self):
        doc, lay = sheet()
        lay.add_lwpolyline([(0, 0), (20, 20)], dxfattribs={'layer': 'GR-SECTION-LEADER'})
        lay.add_lwpolyline([(0, 20), (20, 0)], dxfattribs={'layer': 'GR-SECTION-LEADER'})
        self.assertEqual(codes(check_sheets(doc)), ['LEADER_CROSSING'])
        doc, lay = sheet()                                                                 # shared end: fine
        lay.add_lwpolyline([(0, 0), (20, 20)], dxfattribs={'layer': 'GR-SECTION-LEADER'})
        lay.add_lwpolyline([(20, 20), (40, 0)], dxfattribs={'layer': 'GR-SECTION-LEADER'})
        self.assertEqual(check_sheets(doc)['status'], 'PASS')

    def test_text_outside_its_frame(self):
        doc, lay = sheet()
        b = doc.blocks.new('D-Y')
        b.add_text('LONG LABEL RUNNING INTO THE SUMMARY', height=3, dxfattribs={'insert': (280, 140)})
        lay.add_blockref('D-Y', (0, 0))
        pkg = {'details': [dict(id='D-Y', sheet='DT-001', view=1)]}
        self.assertEqual(codes(check_sheets(doc, pkg)), ['OUTSIDE_FRAME'])

    def test_render_marks_findings(self):
        doc, lay = sheet()
        lay.add_text('A', height=1, dxfattribs={'insert': (10, 10)})
        rep = check_sheets(doc)
        files = render_findings(doc, rep, tempfile.mkdtemp())
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].endswith('DT-001_visual_check.png'))


class InTheChain(unittest.TestCase):
    def test_project_fixtures_come_out_clean(self):
        from test_project_details import detailed_fixture
        from test_typical_sections import run, typical_fixture
        from test_bracket_sections import bracket_fixture
        import test_crown_detail as c, test_fire_stop as f, test_junction as j
        import test_movement_joint as m, test_corner_detail as cd, test_edge_fixing as e
        for name, raw in (('detailed', detailed_fixture()), ('typical', typical_fixture()),
                          ('L', bracket_fixture()), ('Z', bracket_fixture('Z_BRACKET')),
                          ('crown', c.crown_fixture()), ('balustrade', c.crown_fixture('BALUSTRADE')),
                          ('fire stop', f.fire_fixture()), ('junction', j.junction_fixture()),
                          ('junction H', j.junction_fixture('HORIZONTAL', 2400, 'METAL')),
                          ('joint V', m.joint_fixture()), ('joint H', m.joint_fixture('HORIZONTAL')),
                          ('corner', cd.corner_fixture()), ('butt corner', cd.corner_fixture('BUTT_JOINT')),
                          ('internal', cd.corner_fixture(kind='INTERNAL')), ('edge', e.edge_fixture())):
            r, _ = run(raw)
            rep = r['visual_check']
            self.assertEqual(rep['status'], 'PASS', (name, [(f['sheet'], f['message']) for f in rep['findings']]))
            self.assertNotIn('VISUAL_CHECK_RETURNED', r['blockers'])
            self.assertIn('VISUAL_QA_PENDING', r['blockers'])      # a human still checks the plot

    def test_returned_check_blocks_release(self):
        import visual_check
        from test_project_details import detailed_fixture
        from test_typical_sections import run
        old = visual_check.MIN_TEXT_MM
        visual_check.MIN_TEXT_MM = 50                                  # every text now too small
        try:
            r, _ = run(detailed_fixture())
        finally:
            visual_check.MIN_TEXT_MM = old
        self.assertEqual(r['visual_check']['status'], 'RETURNED')
        self.assertIn('VISUAL_CHECK_RETURNED', r['blockers'])


if __name__ == '__main__':
    unittest.main()
