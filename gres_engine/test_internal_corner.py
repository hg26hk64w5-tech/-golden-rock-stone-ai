"""Typical internal wall corner (plan section).

Why: the supplier set and the course both list internal and external corners as separate
typical details; the internal corner was an RFI only. Joints: 45 degree mitre, or a butt joint
where one leg runs through and the other stops against its face with a sealed joint. Which leg
runs through is a real choice with no safe default, so it is stated explicitly
(running_leg THIS_WALL | ADJACENT_WALL), like the 3-point bracket arrangement.
Each test seen failing first.
"""
import unittest

from test_corner_detail import corner_fixture, datum, run


def corners(r):
    # internal corners are their own detail type (INTERNAL_CORNER) since the method database merge
    return [d for d in r['detail_package']['details'] if d['side'] == 'INTERNAL_CORNER']


def internal(joint='BUTT_JOINT', insulation=None, **over):
    raw = corner_fixture(joint, kind='INTERNAL', insulation=insulation)
    c = raw['walls'][0]['corners'][0]
    if joint == 'BUTT_JOINT':
        c.update(joint_mm=datum(10), sealant=datum('PROJECT SPEC REQUIRED'), running_leg='THIS_WALL')
    for k, v in over.items():
        if v is None:
            c.pop(k, None)
        else:
            c[k] = v
    return raw


class InternalCorner(unittest.TestCase):
    def test_butt_joint_drawn(self):
        r, doc = run(internal(insulation=50))
        (d,) = corners(r)
        self.assertEqual(d['missing'], [])
        b = doc.blocks[d['id']]
        hatch = [h.dxf.layer for h in b.query('HATCH')]
        self.assertEqual(hatch.count('GR-SECTION-STONE'), 2)
        self.assertEqual(hatch.count('GR-SECTION-CHANNEL'), 2)
        self.assertIn('GR-SECTION-INSULATION', hatch)
        texts = [t.dxf.text for t in b.query('TEXT')]
        self.assertIn('SECTION: TYPICAL INTERNAL CORNER DETAIL', texts)
        self.assertIn('CORNER JOINT: BUTT JOINT 10 MM, THIS WALL RUNS THROUGH', texts)
        self.assertIn('SEALANT: PROJECT SPEC REQUIRED', texts)
        m = [round(x.get_measurement(), 2) for x in b.query('DIMENSION')]
        for v in (25, 110, 10, 41):
            self.assertIn(v, m)
        self.assertEqual(len(doc.audit().errors), 0)

    def test_running_leg_changes_geometry(self):
        _, d1 = run(internal())
        r2, d2 = run(internal(running_leg='ADJACENT_WALL'))
        (d,) = corners(r2)
        self.assertEqual(d['missing'], [])
        texts = [t.dxf.text for t in d2.blocks[d['id']].query('TEXT')]
        self.assertIn('CORNER JOINT: BUTT JOINT 10 MM, ADJACENT WALL RUNS THROUGH', texts)
        ext = lambda doc: sorted(round(p[0], 3) for h in doc.blocks[d['id']].query('LWPOLYLINE[layer=="GR-SECTION-STONE"]') for p in h.get_points())
        self.assertNotEqual(ext(d1), ext(d2))

    def test_butt_joint_needs_its_choices(self):
        for field, code in (('running_leg', 'corner.running_leg'), ('joint_mm', 'corner.joint_mm'),
                            ('sealant', 'corner.sealant')):
            r, doc = run(internal(**{field: None}))
            (d,) = corners(r)
            self.assertIn(code, d['missing'])
            self.assertNotIn(d['id'], doc.blocks)
        r, _ = run(internal(running_leg='GUESS'))
        self.assertIn('corner.running_leg', corners(r)[0]['missing'])

    def test_internal_mitre(self):
        r, doc = run(internal('45_DEGREE_MITRE'))
        (d,) = corners(r)
        self.assertEqual(d['missing'], [])
        texts = [t.dxf.text for t in doc.blocks[d['id']].query('TEXT')]
        self.assertIn('CORNER JOINT: 45 DEGREE MITRE', texts)

    def test_readable_and_inside(self):
        for joint in ('BUTT_JOINT', '45_DEGREE_MITRE'):
            r, doc = run(internal(joint, insulation=50))
            (d,) = corners(r)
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
