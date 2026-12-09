"""Typical sections for the L and Z bracket systems.

Why: every GRES detail was U-channel only; L/Z/Omega walls got SYSTEM_DETAIL_NOT_IMPLEMENTED
everywhere. The typical vertical and horizontal sections define a system, so they come first
(the other details follow later). Bracket sizes from verified installation data: leg,
thickness, width, and for Z the clearance of its outer flange from the stone back. One bracket
at each horizontal joint (support at the panel bottom, restraint at its top); in plan, brackets
at the verified offset from each panel edge. The stone fixing uses wall.edge_fixing when given.
Omega stays not implemented (no approved profile yet). Each test seen failing first.
"""
import unittest

from test_typical_sections import datum, run, typicals
from test_project_details import detailed_fixture


def bracket_fixture(system='L_BRACKET', edge=True, **over):
    raw = detailed_fixture()
    for w in raw['walls']:
        w['fixing_system'] = system
        w['installation'] = dict(cavity_mm=datum(110), bracket_leg_mm=datum(80), bracket_thickness_mm=datum(3),
                                 bracket_width_mm=datum(60), secondary_frame=False)
        if system == 'Z_BRACKET':
            w['installation']['bracket_clearance_mm'] = datum(20)
    w = raw['walls'][0]
    w['typical_sections'] = dict(horizontal_joint_mm=datum(5), vertical_joint_mm=datum(3),
                                 bracket_edge_offset_mm=datum(150), waterproofing=datum('PROJECT SPEC REQUIRED'))
    if edge:
        w['edge_fixing'] = dict(groove_width_mm=datum(7), groove_depth_mm=datum(15), anchor_thickness_mm=datum(3),
                                anchor_engagement_mm=datum(12), adhesive=datum('APPROVED STONE ADHESIVE'))
    for k, v in over.items():
        if v is None:
            w['installation'].pop(k, None)
        else:
            w['installation'][k] = datum(v)
    return raw


class BracketSections(unittest.TestCase):
    def test_l_bracket_sections_drawn(self):
        r, doc = run(bracket_fixture())
        ds = typicals(r)
        for side in ('TYPICAL_VERTICAL', 'TYPICAL_HORIZONTAL'):
            d = ds[side]
            self.assertEqual(d['missing'], [], side)
            b = doc.blocks[d['id']]
            self.assertEqual(len(b.query('HATCH[layer=="GR-SECTION-BRACKET"]')), 2, side)
            texts = [t.dxf.text for t in b.query('TEXT')]
            m = [round(x.get_measurement(), 1) for x in b.query('DIMENSION')]
            self.assertIn(110, m)
            if side == 'TYPICAL_VERTICAL':
                self.assertIn('L BRACKET 80 x 3 - SUPPORT - DESIGN PENDING', texts)
                self.assertIn('L BRACKET 80 x 3 - RESTRAINT - DESIGN PENDING', texts)
                self.assertIn('ANCHOR BOLT TO SUBSTRATE - DESIGN PENDING', texts)
                self.assertEqual(len(b.query('HATCH[layer=="GR-SECTION-ANCHOR"]')), 2)
                for v in (80, 3):
                    self.assertIn(v, m)
            else:
                self.assertIn(150, m)
                self.assertIn('SECTION AT A HORIZONTAL JOINT (BRACKET LEVEL)', texts)
        self.assertEqual(len(doc.audit().errors), 0)

    def test_z_bracket_needs_clearance(self):
        r, doc = run(bracket_fixture('Z_BRACKET'))
        d = typicals(r)['TYPICAL_VERTICAL']
        self.assertEqual(d['missing'], [])
        b = doc.blocks[d['id']]
        self.assertIn('Z BRACKET 80 x 3 - SUPPORT - DESIGN PENDING', [t.dxf.text for t in b.query('TEXT')])
        m = [round(x.get_measurement(), 1) for x in b.query('DIMENSION')]
        for x in (80, 3, 20):                       # substrate flange, thickness, flange to stone back
            self.assertIn(x, m)
        self.assertNotIn(157, m)
        r, _ = run(bracket_fixture('Z_BRACKET', bracket_clearance_mm=None))
        self.assertIn('installation.bracket_clearance_mm', typicals(r)['TYPICAL_VERTICAL']['missing'])
        r, _ = run(bracket_fixture('Z_BRACKET', bracket_clearance_mm=200))
        self.assertIn('BRACKET_CAVITY_CONFLICT', typicals(r)['TYPICAL_VERTICAL']['missing'])

    def test_without_edge_fixing_the_stone_fixing_stays_a_hold(self):
        r, doc = run(bracket_fixture(edge=False))
        d = typicals(r)['TYPICAL_VERTICAL']
        self.assertEqual(d['missing'], [])
        self.assertIn('EDGE_AND_GROOVE_DESIGN_PENDING', d['holds'])
        self.assertIn('STONE FIXING AT JOINT - EDGE AND GROOVE DESIGN PENDING',
                      [t.dxf.text for t in doc.blocks[d['id']].query('TEXT')])

    def test_missing_and_conflicting_bracket_data(self):
        r, _ = run(bracket_fixture(bracket_leg_mm=None))
        self.assertIn('installation.bracket_leg_mm', typicals(r)['TYPICAL_VERTICAL']['missing'])
        r, _ = run(bracket_fixture(bracket_thickness_mm=50))
        self.assertIn('BRACKET_THICKNESS_CONFLICT', typicals(r)['TYPICAL_VERTICAL']['missing'])
        raw = bracket_fixture()
        raw['walls'][0]['typical_sections']['bracket_edge_offset_mm'] = datum(20)   # < half bracket width
        r, _ = run(raw)
        self.assertIn('BRACKET_OFFSET_CONFLICT', typicals(r)['TYPICAL_HORIZONTAL']['missing'])

    def test_omega_and_other_bracket_details_stay_rfis(self):
        r, _ = run(bracket_fixture('OMEGA'))
        for d in typicals(r).values():
            self.assertIn('SYSTEM_DETAIL_NOT_IMPLEMENTED', d['missing'])
        r, _ = run(bracket_fixture())
        others = [d for d in r['detail_package']['details'] if not d['side'].startswith('TYPICAL_') and d['side'] != 'EDGE_FIXING']
        self.assertTrue(others)
        self.assertTrue(all('SYSTEM_DETAIL_NOT_IMPLEMENTED' in d['missing'] for d in others))

    def test_on_sheet_readable(self):
        for system in ('L_BRACKET', 'Z_BRACKET'):
            r, doc = run(bracket_fixture(system))
            for d in typicals(r).values():
                ref = [i for i in doc.layouts.get(d['sheet']).query('INSERT') if i.dxf.name == d['id']][0]
                s = ref.dxf.xscale
                for t in doc.blocks[d['id']].query('TEXT'):
                    if t.dxf.layer == 'GR-SECTION-LABEL':
                        self.assertGreaterEqual(t.dxf.height * s, 1.8, t.dxf.text)
                    w = len(t.dxf.text) * t.dxf.height * 1.05
                    p = t.dxf.align_point if t.dxf.halign else t.dxf.insert
                    x0 = p.x - w if t.dxf.halign == 2 else p.x
                    self.assertGreaterEqual(ref.dxf.insert.x + x0 * s, 0, t.dxf.text)
                    self.assertLessEqual(ref.dxf.insert.x + (x0 + w) * s, 296, t.dxf.text)


if __name__ == '__main__':
    unittest.main()
