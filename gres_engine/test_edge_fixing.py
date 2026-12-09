"""Stone edge groove and anchor (edge fixing).

Why (site videos): the stone is grooved in its edge, the anchor goes about half into the stone
and the groove is filled with the approved adhesive so stone and anchor act as one; the groove
must be narrow and straight (groove cutter, never an angle grinder); one anchor at a joint
holds the stone below and the stone above. Until now every detail carried
EDGE_AND_GROOVE_DESIGN_PENDING with no way to enter the values. wall.edge_fixing takes them
(verified); the typical vertical section then draws grooves, adhesive and the anchor blade at
each horizontal joint. Geometric impossibilities are RFIs; the course's minimums are warnings.
Each test seen failing first.
"""
import unittest

from test_typical_sections import datum, run, typical_fixture, typicals


def edge_fixture(**over):
    raw = typical_fixture()
    e = dict(groove_width_mm=datum(7), groove_depth_mm=datum(15), anchor_thickness_mm=datum(3),
             anchor_engagement_mm=datum(12), adhesive=datum('APPROVED STONE ADHESIVE'))
    for k, v in over.items():
        if v is None:
            e.pop(k, None)
        else:
            e[k] = datum(v)
    raw['walls'][0]['edge_fixing'] = e
    return raw


def vertical(r):
    return typicals(r)['TYPICAL_VERTICAL']


class EdgeFixing(unittest.TestCase):
    def test_groove_and_anchor_drawn(self):
        r, doc = run(edge_fixture())
        d = vertical(r)
        self.assertEqual(d['missing'], [])
        self.assertNotIn('EDGE_AND_GROOVE_DESIGN_PENDING', d['holds'])
        self.assertIn('ANCHOR_CAPACITY_PENDING', d['holds'])
        b = doc.blocks[d['id']]
        hatch = [h.dxf.layer for h in b.query('HATCH')]
        self.assertEqual(hatch.count('GR-SECTION-ADHESIVE'), 4)    # 2 joints x (lower + upper groove)
        self.assertEqual(hatch.count('GR-SECTION-ANCHOR'), 2)      # one blade per joint
        texts = [t.dxf.text for t in b.query('TEXT')]
        self.assertIn('ANCHOR 3 MM, 12 MM INTO EACH STONE - SUPPORT - DESIGN PENDING', texts)
        self.assertIn('ANCHOR 3 MM, 12 MM INTO EACH STONE - RESTRAINT - DESIGN PENDING', texts)
        self.assertIn('GROOVE 7 x 15 MM, FILLED: APPROVED STONE ADHESIVE', texts)
        m = [round(x.get_measurement(), 1) for x in b.query('DIMENSION')]
        for v in (7, 15, 12):
            self.assertIn(v, m)
        self.assertEqual(len(doc.audit().errors), 0)

    def test_enlarged_joint_detail(self):
        r, doc = run(edge_fixture())
        (e,) = [d for d in r['detail_package']['details'] if d['side'] == 'EDGE_FIXING']
        self.assertEqual(e['missing'], [])
        b = doc.blocks[e['id']]
        self.assertEqual(len(b.query('HATCH[layer=="GR-SECTION-ADHESIVE"]')), 2)
        self.assertEqual(len(b.query('HATCH[layer=="GR-SECTION-ANCHOR"]')), 1)
        texts = [t.dxf.text for t in b.query('TEXT')]
        self.assertIn('SECTION: TYPICAL STONE EDGE GROOVE AND ANCHOR (ENLARGED)', texts)
        self.assertIn('GROOVE 7 x 15 MM - GROOVE CUTTER, NOT ANGLE GRINDER', texts)
        m = [round(x.get_measurement(), 1) for x in b.query('DIMENSION')]
        for v in (7, 15, 12, 3, 5, 25):
            self.assertIn(v, m)
        ref = [i for i in doc.layouts.get(e['sheet']).query('INSERT') if i.dxf.name == e['id']][0]
        s = ref.dxf.xscale
        for t in b.query('TEXT'):
            if t.dxf.layer == 'GR-SECTION-LABEL':
                self.assertGreaterEqual(t.dxf.height * s, 1.8, t.dxf.text)
            w = len(t.dxf.text) * t.dxf.height * 1.05
            p = t.dxf.align_point if t.dxf.halign else t.dxf.insert
            x0 = p.x - w if t.dxf.halign == 2 else p.x
            self.assertLessEqual(ref.dxf.insert.x + (x0 + w) * s, 296, t.dxf.text)
        r, _ = run(typical_fixture())
        self.assertNotIn('EDGE_FIXING', [d['side'] for d in r['detail_package']['details']])

    def test_without_edge_fixing_hold_stays(self):
        r, doc = run(typical_fixture())
        d = vertical(r)
        self.assertEqual(d['missing'], [])
        self.assertIn('EDGE_AND_GROOVE_DESIGN_PENDING', d['holds'])
        self.assertEqual(len(doc.blocks[d['id']].query('HATCH[layer=="GR-SECTION-ANCHOR"]')), 0)

    def test_partial_data_is_rfi(self):
        r, doc = run(edge_fixture(adhesive=None))
        d = vertical(r)
        self.assertIn('edge_fixing.adhesive', d['missing'])
        self.assertNotIn(d['id'], doc.blocks)

    def test_geometric_conflicts(self):
        cases = [(dict(anchor_thickness_mm=8), 'ANCHOR_GROOVE_CONFLICT'),      # blade wider than groove
                 (dict(anchor_engagement_mm=20), 'ANCHOR_GROOVE_CONFLICT'),    # deeper than the groove
                 (dict(groove_width_mm=25), 'GROOVE_STONE_CONFLICT'),           # no stone left each side
                 (dict(anchor_thickness_mm=5, groove_width_mm=6), 'ANCHOR_JOINT_CONFLICT')]   # 5 mm joint
        for over, code in cases:
            r, _ = run(edge_fixture(**over))
            self.assertIn(code, vertical(r)['missing'], over)

    def test_course_minimums_are_warnings(self):
        r, _ = run(edge_fixture(groove_depth_mm=12, anchor_engagement_mm=10, anchor_thickness_mm=2))
        self.assertEqual(vertical(r)['missing'], [])
        codes = {w['code'] for w in r['facade_review']['warnings']}
        self.assertIn('GROOVE_SHALLOWER_THAN_15MM', codes)
        self.assertIn('ANCHOR_THINNER_THAN_3MM', codes)
        r, _ = run(edge_fixture())
        codes = {w['code'] for w in r['facade_review']['warnings']}
        self.assertNotIn('GROOVE_SHALLOWER_THAN_15MM', codes)


if __name__ == '__main__':
    unittest.main()
