"""Typical crown and roof-at-balustrade crown details.

Why: both are on the client reference sheet (Preliminary Details p.8: 'SECTION: TYPICAL CROWN
DETAIL', 'SECTION: ROOF AT BALUSTRADE CROWN DETAIL'), and the supplier set and the course both
list the top closure as part of a complete package. Shape from the reference: a projecting
band with a top return, a sloped face (optionally split in two with an LED in the joint and a
small groove), a bottom return, carried on a U-channel frame fixed to the substrate with L
angles. Height, both projections, joint, LED and groove come from verified wall.crown data;
missing or conflicting values are RFIs and nothing is drawn. Each test was seen failing first.
"""
import math
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def datum(v):
    return dict(value=v, unit='mm', verified=True, source='SYNTHETIC CROWN TEST ONLY')


def crown_fixture(kind='TYPICAL', _ins=None, **over):
    """Reference p.8 values (drawn in cm there): height 650, top 300, bottom 200 projection."""
    raw = detailed_fixture()
    crown = dict(kind=kind, crown_height_mm=datum(650), top_projection_mm=datum(300),
                 bottom_projection_mm=datum(200), waterproofing=datum('PROJECT SPEC REQUIRED'))
    if kind == 'BALUSTRADE':
        crown['balustrade'] = datum('ARTIFICIAL STONE BALUSTRADE BY OTHERS')
    for k, v in over.items():
        if v is None:
            crown.pop(k, None)
        else:
            crown[k] = datum(v)
    raw['walls'][0]['crown'] = crown
    if _ins:
        raw['walls'][0]['installation']['insulation_mm'] = datum(_ins)
    return raw


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def crowns(r):
    return [d for d in r['detail_package']['details'] if d['side'] == 'WALL_CROWN']


def measured(block):
    return [round(x.get_measurement(), 1) for x in block.query('DIMENSION')]


class CrownDetail(unittest.TestCase):
    def test_typical_crown_drawn_from_verified_data(self):
        r, doc = run(crown_fixture())
        (d,) = crowns(r)
        self.assertEqual(d['missing'], [])
        self.assertEqual(d['status'], 'COORDINATION_DRAFT')
        self.assertTrue(d['panel_ids'])                       # top course panels
        b = doc.blocks[d['id']]
        hatch = [h.dxf.layer for h in b.query('HATCH')]
        self.assertGreaterEqual(hatch.count('GR-SECTION-STONE'), 3)  # top return, face, bottom return
        self.assertIn('GR-SECTION-SUBSTRATE', hatch)
        self.assertIn('GR-SECTION-CHANNEL', hatch)            # U-channel frame
        texts = [t.dxf.text for t in b.query('TEXT')]
        self.assertIn('SECTION: TYPICAL CROWN DETAIL', texts)
        self.assertIn('L ANGLE + FIX BOLT - DESIGN PENDING', texts)
        self.assertIn('SPRING NUT + BOLT - DESIGN PENDING', texts)
        self.assertTrue(any(t.startswith('U-CHANNEL FRAME 41 x 41 x 2.5') for t in texts))
        self.assertIn('STONE CLADDING 25 MM', texts)
        m = measured(b)
        for v in (650, 300, 200, 25, 110):                    # height, projections, stone, cavity
            self.assertIn(v, m)
        self.assertIn(round(math.hypot(600, 100), 1), m)      # sloped face (60.8 on the reference)
        self.assertEqual(len(doc.audit().errors), 0)
        self.assertNotIn(d['id'], [x['detail_id'] for x in r['coordination']['wall_rfis']])

    def test_balustrade_crown_title_and_label(self):
        r, doc = run(crown_fixture('BALUSTRADE'))
        (d,) = crowns(r)
        self.assertEqual(d['missing'], [])
        texts = [t.dxf.text for t in doc.blocks[d['id']].query('TEXT')]
        self.assertIn('SECTION: ROOF AT BALUSTRADE CROWN DETAIL', texts)
        self.assertIn('ARTIFICIAL STONE BALUSTRADE BY OTHERS', texts)

    def test_balustrade_needs_its_specification(self):
        r, doc = run(crown_fixture('BALUSTRADE', balustrade=None))
        (d,) = crowns(r)
        self.assertIn('crown.balustrade', d['missing'])
        self.assertNotIn(d['id'], doc.blocks)

    def test_unknown_kind_refused(self):
        with self.assertRaises(ValueError):
            run(crown_fixture('CORNICE'))

    def test_missing_projection_is_rfi(self):
        r, doc = run(crown_fixture(top_projection_mm=None))
        (d,) = crowns(r)
        self.assertIn('crown.top_projection_mm', d['missing'])
        self.assertNotIn(d['id'], doc.blocks)
        self.assertIn(d['id'], [x['detail_id'] for x in r['coordination']['wall_rfis']])
        self.assertIn('SECTION_DETAILS_PENDING', r['blockers'])

    def test_split_face_with_led_and_groove(self):
        r, doc = run(crown_fixture(face_split_mm=213, face_joint_mm=20, led='LED PROFILE BY OTHERS',
                                   groove_width_mm=10, groove_depth_mm=5, groove_offset_mm=150))
        (d,) = crowns(r)
        self.assertEqual(d['missing'], [])
        b = doc.blocks[d['id']]
        self.assertGreaterEqual([h.dxf.layer for h in b.query('HATCH')].count('GR-SECTION-STONE'), 4)
        texts = [t.dxf.text for t in b.query('TEXT')]
        self.assertIn('LED: LED PROFILE BY OTHERS', texts)
        self.assertIn('GROOVE 10 x 5 MM', texts)
        m = measured(b)
        for v in (213, 20, 10):
            self.assertIn(v, m)

    def test_led_needs_a_face_joint(self):
        r, _ = run(crown_fixture(led='LED PROFILE BY OTHERS'))
        self.assertIn('CROWN_LED_NEEDS_FACE_JOINT', crowns(r)[0]['missing'])

    def test_split_and_groove_are_all_or_none(self):
        r, _ = run(crown_fixture(face_split_mm=213))
        self.assertIn('crown.face_joint_mm', crowns(r)[0]['missing'])
        r, _ = run(crown_fixture(groove_width_mm=10, groove_depth_mm=5))
        self.assertIn('crown.groove_offset_mm', crowns(r)[0]['missing'])

    def test_geometry_conflicts(self):
        cases = [(dict(crown_height_mm=40), 'CROWN_HEIGHT_CONFLICT'),        # < two returns
                 (dict(bottom_projection_mm=20), 'CROWN_PROJECTION_CONFLICT'),  # face would not fit
                 (dict(face_split_mm=600, face_joint_mm=20), 'CROWN_FACE_SPLIT_CONFLICT'),
                 (dict(groove_width_mm=10, groove_depth_mm=25, groove_offset_mm=100), 'CROWN_GROOVE_CONFLICT'),
                 (dict(crown_height_mm=180), 'CROWN_FRAME_CONFLICT')]           # no room for the frame
        for over, code in cases:
            r, doc = run(crown_fixture(**over))
            (d,) = crowns(r)
            self.assertIn(code, d['missing'], over)
            self.assertNotIn(d['id'], doc.blocks)

    def test_on_sheet_readable(self):
        r, doc = run(crown_fixture('BALUSTRADE', _ins=50, face_split_mm=213, face_joint_mm=20,
                                   led='LED PROFILE BY OTHERS'))
        (d,) = crowns(r)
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
