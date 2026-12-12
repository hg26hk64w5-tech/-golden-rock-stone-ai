"""Stone to glass / metal junction.

Why (course, panel grid episode; supplier set; review checklist 'system junctions'): where stone
meets another facade system the joint is a sealant joint (backer rod + sealant) arranged so
either panel can be replaced without removing the other; the adjacent system is supported by
its own frame (by others). The junction lies on the edge of the stone field: stone on one side
only. All sizes from verified wall.junctions data. Each test seen failing first.
"""
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def datum(v):
    return dict(value=v, unit='mm', verified=True, source='SYNTHETIC JUNCTION TEST ONLY')


def junction_fixture(orientation='VERTICAL', position=4200, kind='GLASS', **over):
    raw = detailed_fixture()
    j = dict(id='J1', orientation=orientation, adjacent_kind=kind, position_mm=datum(position),
             joint_mm=datum(8), backer_rod_mm=datum(10), sealant_depth_mm=datum(6),
             adjacent_thickness_mm=datum(60), adjacent_face_offset_mm=datum(5),
             adjacent=datum('CURTAIN WALL BY OTHERS'), sealant=datum('PROJECT SPEC REQUIRED'),
             waterproofing=datum('PROJECT SPEC REQUIRED'))
    for k, v in over.items():
        if v is None:
            j.pop(k, None)
        else:
            j[k] = datum(v)
    raw['walls'][0]['junctions'] = [j]
    return raw


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def junctions(r):
    return [d for d in r['detail_package']['details'] if d['side'] == 'SYSTEM_JUNCTION']


class Junction(unittest.TestCase):
    def test_glass_junction_at_wall_edge_drawn(self):
        r, doc = run(junction_fixture())
        (d,) = junctions(r)
        self.assertEqual(d['missing'], [])
        self.assertEqual(d['stone_side'], 'BEFORE')                 # stone ends at the right wall edge
        self.assertTrue(d['panel_ids'])
        b = doc.blocks[d['id']]
        hatch = [h.dxf.layer for h in b.query('HATCH')]
        self.assertIn('GR-SECTION-FRAME', hatch)                     # adjacent system by others
        self.assertIn('GR-SECTION-SEALANT', hatch)
        self.assertEqual(len(b.query('CIRCLE[layer=="GR-SECTION-SEALANT"]')), 1)
        texts = [t.dxf.text for t in b.query('TEXT')]
        self.assertIn('SECTION: TYPICAL STONE TO GLASS JUNCTION (VERTICAL)', texts)
        self.assertIn('GLASS: CURTAIN WALL BY OTHERS - OWN SUPPORT', texts)
        self.assertIn('EITHER PANEL REPLACEABLE WITHOUT REMOVING THE OTHER', texts)
        m = [round(x.get_measurement(), 1) for x in b.query('DIMENSION')]
        for v in (8, 6, 5, 25, 110):
            self.assertIn(v, m)
        self.assertEqual(len(doc.audit().errors), 0)

    def test_stone_after_the_junction_and_metal(self):
        r, doc = run(junction_fixture(position=0, kind='METAL'))
        (d,) = junctions(r)
        self.assertEqual(d['missing'], [])
        self.assertEqual(d['stone_side'], 'AFTER')
        texts = [t.dxf.text for t in doc.blocks[d['id']].query('TEXT')]
        self.assertIn('SECTION: TYPICAL STONE TO METAL JUNCTION (VERTICAL)', texts)

    def test_horizontal_junction_at_wall_top(self):
        r, doc = run(junction_fixture('HORIZONTAL', position=3200))
        (d,) = junctions(r)
        self.assertEqual(d['missing'], [])
        self.assertIn('SECTION: TYPICAL STONE TO GLASS JUNCTION (HORIZONTAL)',
                      [t.dxf.text for t in doc.blocks[d['id']].query('TEXT')])

    def test_junction_inside_stone_field_is_conflict(self):
        r, doc = run(junction_fixture(position=600))
        (d,) = junctions(r)
        self.assertIn('JUNCTION_INSIDE_STONE_FIELD', d['missing'])
        self.assertNotIn(d['id'], doc.blocks)
        r, _ = run(junction_fixture(position=700))
        self.assertIn('JUNCTION_NOT_AT_STONE_EDGE', junctions(r)[0]['missing'])

    def test_checks(self):
        r, _ = run(junction_fixture(backer_rod_mm=8))
        self.assertIn('BACKER_ROD_TOO_SMALL', junctions(r)[0]['missing'])
        r, _ = run(junction_fixture(adjacent_face_offset_mm=22))      # 25 - 22 = 3 < 6 mm sealant bond
        self.assertIn('JUNCTION_FACE_OFFSET_CONFLICT', junctions(r)[0]['missing'])
        r, _ = run(junction_fixture(adjacent_face_offset_mm=12))      # 13 mm bond: sealant fits, rod does not
        self.assertIn('BACKER_ROD_DEPTH_CONFLICT', junctions(r)[0]['missing'])
        r, _ = run(junction_fixture(adjacent=None))
        self.assertIn('junction.adjacent', junctions(r)[0]['missing'])
        raw = junction_fixture()
        raw['walls'][0]['junctions'][0]['adjacent_kind'] = 'TIMBER'
        with self.assertRaises(ValueError):
            run(raw)

    def test_on_sheet_readable(self):
        for o, pos in (('VERTICAL', 4200), ('HORIZONTAL', 3200)):
            r, doc = run(junction_fixture(o, position=pos))
            (d,) = junctions(r)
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
