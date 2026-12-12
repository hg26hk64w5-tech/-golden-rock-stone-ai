"""Movement joints (vertical and horizontal).

Why: the supplier set lists horizontal and vertical movement joints (sealant + backer rod,
size from the design intent) as typical details, and the course's review checklist requires
movement/settlement joints. The joint must sit on a panel joint line, the backer rod must be
larger than the joint (it is compressed into it) and fit behind the sealant within the stone,
and no channel or fixing bridges the joint. All sizes from verified data. Each test seen
failing first.
"""
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def datum(v):
    return dict(value=v, unit='mm', verified=True, source='SYNTHETIC MOVEMENT JOINT TEST ONLY')


def joint_fixture(orientation='VERTICAL', position=None, _ins=None, **over):
    raw = detailed_fixture()
    j = dict(id='MJ1', orientation=orientation, joint_mm=datum(10), backer_rod_mm=datum(13),
             sealant_depth_mm=datum(6), sealant=datum('PROJECT SPEC REQUIRED'),
             waterproofing=datum('PROJECT SPEC REQUIRED'))
    j['position_mm'] = datum(position if position is not None else (600 if orientation == 'VERTICAL' else 550))
    for k, v in over.items():
        if v is None:
            j.pop(k, None)
        else:
            j[k] = datum(v)
    raw['walls'][0]['movement_joints'] = [j]
    if _ins:
        raw['walls'][0]['installation']['insulation_mm'] = datum(_ins)
    return raw


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def joints(r):
    return [d for d in r['detail_package']['details'] if d['side'] == 'MOVEMENT_JOINT']


class MovementJoint(unittest.TestCase):
    def test_fixture_positions_are_panel_lines(self):
        r, _ = run(detailed_fixture())
        rows = [p for p in r['detail_package']['panels'] if p['wall_id'] == 'WA']
        self.assertTrue(any(abs(p['width_mm'] - 600) < .01 for p in rows))
        self.assertTrue(any(abs(p['height_mm'] - 550) < .01 for p in rows))

    def test_vertical_joint_drawn(self):
        r, doc = run(joint_fixture(_ins=50))
        (d,) = joints(r)
        self.assertEqual(d['missing'], [])
        self.assertEqual(len(d['panel_ids']), 2 * len(set(p for p in d['panel_ids'])) // 2)
        self.assertGreaterEqual(len(d['panel_ids']), 2)
        b = doc.blocks[d['id']]
        layers = [e.dxf.layer for e in b]
        self.assertIn('GR-SECTION-SEALANT', [h.dxf.layer for h in b.query('HATCH')])
        self.assertEqual(len(b.query('CIRCLE[layer=="GR-SECTION-SEALANT"]')), 1)   # backer rod
        self.assertIn('GR-SECTION-INSULATION', layers)
        texts = [t.dxf.text for t in b.query('TEXT')]
        self.assertIn('SECTION: TYPICAL VERTICAL MOVEMENT JOINT', texts)
        self.assertIn('SEALANT: PROJECT SPEC REQUIRED', texts)
        self.assertIn('BACKER ROD 13 MM', texts)
        self.assertIn('NO CHANNEL OR FIXING BRIDGES THE JOINT', texts)
        m = [round(x.get_measurement(), 1) for x in b.query('DIMENSION')]
        for v in (10, 6, 25, 110):
            self.assertIn(v, m)
        self.assertEqual(len(doc.audit().errors), 0)
        self.assertNotIn(d['id'], [x['detail_id'] for x in r['coordination']['wall_rfis']])

    def test_horizontal_joint_drawn(self):
        r, doc = run(joint_fixture('HORIZONTAL'))
        (d,) = joints(r)
        self.assertEqual(d['missing'], [])
        texts = [t.dxf.text for t in doc.blocks[d['id']].query('TEXT')]
        self.assertIn('SECTION: TYPICAL HORIZONTAL MOVEMENT JOINT', texts)

    def test_joint_off_panel_line_is_conflict(self):
        r, doc = run(joint_fixture(position=700))
        (d,) = joints(r)
        self.assertIn('MOVEMENT_JOINT_NOT_ON_PANEL_JOINT', d['missing'])
        self.assertNotIn(d['id'], doc.blocks)
        self.assertIn(d['id'], [x['detail_id'] for x in r['coordination']['wall_rfis']])

    def test_backer_rod_checks(self):
        r, _ = run(joint_fixture(backer_rod_mm=8))          # not compressed into a 10 mm joint
        self.assertIn('BACKER_ROD_TOO_SMALL', joints(r)[0]['missing'])
        r, _ = run(joint_fixture(sealant_depth_mm=15))      # 15 + 13 > 25 mm stone
        self.assertIn('BACKER_ROD_DEPTH_CONFLICT', joints(r)[0]['missing'])

    def test_missing_values_and_bad_shape(self):
        r, _ = run(joint_fixture(sealant=None))
        self.assertIn('movement_joint.sealant', joints(r)[0]['missing'])
        r, _ = run(joint_fixture(backer_rod_mm=None))
        self.assertIn('movement_joint.backer_rod_mm', joints(r)[0]['missing'])
        raw = joint_fixture()
        raw['walls'][0]['movement_joints'][0]['orientation'] = 'DIAGONAL'
        with self.assertRaises(ValueError):
            run(raw)

    def test_on_sheet_readable(self):
        for o in ('VERTICAL', 'HORIZONTAL'):
            r, doc = run(joint_fixture(o, _ins=50))
            (d,) = joints(r)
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
