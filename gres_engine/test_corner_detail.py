"""Typical wall corner detail (reference: Preliminary Details p.8, 'SECTION: TYPICAL WALL CORNER
DETAIL'). Plan section of an external corner: substrate, waterproofing, rockwool, U-channels with
spring nuts on both legs, stone meeting at the approved corner joint. Dimensions from verified
data only; anything missing or unsupported becomes an RFI and no geometry is drawn.
Written before the corner detail existed; each test was seen failing first.
"""
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def datum(v):
    return dict(value=v, unit='mm', verified=True, source='SYNTHETIC CORNER TEST ONLY')


def corner_fixture(joint='45_DEGREE_MITRE', kind='EXTERNAL', insulation=None):
    raw = detailed_fixture()
    w = raw['walls'][0]
    w['corners'] = [dict(id='C1', position='RIGHT', kind=kind, corner_joint=datum(joint),
                         waterproofing=datum('PROJECT SPEC REQUIRED'))]
    if insulation:
        w['installation']['insulation_mm'] = datum(insulation)
    return raw


def run(raw):
    out = tempfile.mkdtemp()
    r = generate(raw, lookup(raw), out)
    return r, ezdxf.readfile(r['dxf'])


def corners(r):
    return [d for d in r['detail_package']['details'] if d['side'] == 'WALL_CORNER']


class CornerDetail(unittest.TestCase):
    def test_external_mitre_corner_is_drawn(self):
        r, doc = run(corner_fixture(insulation=50))
        (d,) = corners(r)
        self.assertEqual(d['missing'], [])
        b = doc.blocks[d['id']]
        hatch_layers = [h.dxf.layer for h in b.query('HATCH')]
        self.assertGreaterEqual(hatch_layers.count('GR-SECTION-STONE'), 2)     # two stone legs
        self.assertIn('GR-SECTION-SUBSTRATE', hatch_layers)
        self.assertEqual(hatch_layers.count('GR-SECTION-CHANNEL'), 2)          # a channel per leg
        self.assertGreaterEqual(hatch_layers.count('GR-SECTION-INSULATION'), 2)
        texts = [t.dxf.text for t in b.query('TEXT')]
        self.assertIn('SECTION: TYPICAL WALL CORNER DETAIL', texts)
        self.assertIn('CORNER JOINT: 45 DEGREE MITRE', texts)
        self.assertIn('ROCKWOOL 50 MM', texts)
        measured = sorted(round(x.get_measurement(), 2) for x in b.query('DIMENSION'))
        for v in (25, 110, 41):                                                  # stone, cavity, channel
            self.assertIn(v, measured)
        self.assertEqual(len(doc.audit().errors), 0)

    def test_corner_sources_recorded(self):
        r, _ = run(corner_fixture())
        (d,) = corners(r)
        self.assertEqual(d['sources']['corner.corner_joint'], 'SYNTHETIC CORNER TEST ONLY')
        self.assertIn('installation.cavity_mm', d['sources'])

    def test_birds_mouth_has_5mm_nose_dimension(self):
        r, doc = run(corner_fixture('5MM_THEN_45_BIRDS_MOUTH'))
        (d,) = corners(r)
        b = doc.blocks[d['id']]
        self.assertIn(5, [round(x.get_measurement(), 2) for x in b.query('DIMENSION')])
        self.assertIn("CORNER JOINT: 5 MM THEN 45 DEGREE BIRD'S MOUTH", [t.dxf.text for t in b.query('TEXT')])

    def test_missing_joint_is_rfi_without_geometry(self):
        raw = corner_fixture()
        del raw['walls'][0]['corners'][0]['corner_joint']
        r, doc = run(raw)
        (d,) = corners(r)
        self.assertIn('corner.corner_joint', d['missing'])
        self.assertNotIn(d['id'], doc.blocks)

    def test_corner_rfi_reaches_the_register(self):
        raw = corner_fixture()
        del raw['walls'][0]['corners'][0]['corner_joint']
        r, _ = run(raw)
        c = r['coordination']
        self.assertEqual([x['corner_id'] for x in c['corner_rfis']], ['C1'])
        self.assertEqual(c['section_rfi_count'], 1)
        self.assertIn('SECTION_DETAILS_PENDING', r['blockers'])

    def test_unsupported_joint_is_rfi(self):
        r, _ = run(corner_fixture('BUTT_JOINT'))
        self.assertIn('CORNER_JOINT_UNSUPPORTED', corners(r)[0]['missing'])

    def test_internal_corner_drawn_as_its_own_type(self):
        r, doc = run(corner_fixture(kind='INTERNAL'))
        (d,) = [x for x in r['detail_package']['details'] if x['side'] == 'INTERNAL_CORNER']
        self.assertEqual(d['missing'], [])
        texts = [t.dxf.text for t in doc.blocks[d['id']].query('TEXT')]
        self.assertIn('SECTION: TYPICAL INTERNAL CORNER DETAIL', texts)

    def test_corner_on_detail_sheet_and_linked_in_model(self):
        r, doc = run(corner_fixture())
        (d,) = corners(r)
        self.assertTrue(d['sheet'].startswith('DT-'))
        self.assertIn(d['id'], [i.dxf.name for i in doc.layouts.get(d['sheet']).query('INSERT')])
        links = [t.dxf.text for t in doc.modelspace().query('TEXT[layer=="GR-SECTION-LINK"]')]
        self.assertIn(f"{d['sheet']}/{d['view']}", links)
        self.assertTrue(d['panel_ids'])

    def test_bad_corner_shape_rejected(self):
        raw = corner_fixture()
        raw['walls'][0]['corners'][0]['position'] = 'TOP'
        with self.assertRaises(ValueError):
            run(raw)


if __name__ == '__main__':
    unittest.main()


class CornerOnSheet(unittest.TestCase):
    """Same plotted-size rules as the opening sections (labels >= 1.8 mm, title >= 2.5 mm,
    AutoCAD-width text inside the cell)."""
    def test_readable_and_inside(self):
        for joint in ('45_DEGREE_MITRE', '5MM_THEN_45_BIRDS_MOUTH'):
            r, doc = run(corner_fixture(joint, insulation=50))
            (d,) = corners(r)
            ref = [i for i in doc.layouts.get(d['sheet']).query('INSERT') if i.dxf.name == d['id']][0]
            s = ref.dxf.xscale
            for t in doc.blocks[d['id']].query('TEXT'):
                if t.dxf.layer == 'GR-SECTION-LABEL':
                    self.assertGreaterEqual(t.dxf.height * s, 1.8, t.dxf.text)
                if t.dxf.text.startswith('SECTION:'):
                    self.assertGreaterEqual(t.dxf.height * s, 2.5)
                w = len(t.dxf.text) * t.dxf.height * 1.05
                p = t.dxf.align_point if t.dxf.halign else t.dxf.insert
                x0 = p.x - w if t.dxf.halign == 2 else p.x
                self.assertGreaterEqual(ref.dxf.insert.x + x0 * s, 0, t.dxf.text)
                self.assertLessEqual(ref.dxf.insert.x + (x0 + w) * s, 296, t.dxf.text)
