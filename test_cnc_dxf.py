"""Clean per-stone DXF for CNC import (cnc_dxf.py). Synthetic walls only."""
import csv
import io
import unittest
import zipfile

import ezdxf

import testing_support
from cladding import PlanRequest, plan
from cnc_dxf import cnc_parts, part_dxf, parts_zip
from fixing_holes import HolePattern, hole_layout
from stone_set import stones_from_plan
from test_fixing_holes import BACK4, PLAN


def layout(**pattern):
    request = PlanRequest(**PLAN)
    return hole_layout(stones_from_plan(request, plan(request)), HolePattern(**pattern), request)


def read(text):
    return ezdxf.read(io.StringIO(text))


class PartTests(unittest.TestCase):
    def test_one_part_per_mark_with_quantity(self):
        parts = cnc_parts(layout(**BACK4))
        self.assertEqual(len(parts), 1)
        self.assertEqual((parts[0]['name'], parts[0]['quantity']), ('ST-01', 6))
        self.assertEqual(len(parts[0]['panel_ids']), 6)

    def test_stones_of_one_mark_with_different_holes_are_split(self):
        lay = layout(**BACK4)
        lay['stones'][2]['holes'] = lay['stones'][2]['holes'][:3]
        names = sorted(p['name'] for p in cnc_parts(lay))
        self.assertEqual(names, ['ST-01', 'ST-01-V2'])

    def test_withheld_holes_are_flagged(self):
        p = dict(BACK4)
        p.pop('depth_mm')
        part = cnc_parts(layout(**p))[0]
        self.assertTrue(part['holes_withheld'])


class DxfTests(unittest.TestCase):
    def test_outline_and_holes_on_fixed_layers_in_mm(self):
        part = cnc_parts(layout(**BACK4))[0]
        doc = read(part_dxf(part, view='back'))
        self.assertEqual(doc.header['$INSUNITS'], 4)
        msp = doc.modelspace()
        outline = msp.query('LWPOLYLINE[layer=="GR_CNC_OUTLINE"]')
        self.assertEqual(len(outline), 1)
        self.assertTrue(outline[0].closed)
        self.assertEqual(sorted((round(x, 3), round(y, 3)) for x, y in outline[0].get_points('xy')),
                         [(0, 0), (0, 600), (1000, 0), (1000, 600)])
        circles = msp.query('CIRCLE')
        self.assertEqual(len(circles), 4)
        self.assertEqual({c.dxf.layer for c in circles}, {'GR_CNC_DRILL_BACK_D11_Z18'})
        self.assertEqual({round(c.dxf.radius, 3) for c in circles}, {5.5})
        # back view: x mirrored against the front-view coordinates
        self.assertEqual(sorted((c.dxf.center.x, c.dxf.center.y) for c in circles),
                         sorted((h['x_back_view_mm'], h['y_mm']) for h in part['holes']))
        # nothing machinable outside the GR_CNC_* layers; notes only on GR_REF_TEXT
        for e in msp:
            self.assertTrue(e.dxf.layer.startswith('GR_CNC_') or e.dxf.layer == 'GR_REF_TEXT', e.dxf.layer)
        self.assertTrue(any('VIEW FROM BACK' in t.dxf.text for t in msp.query('TEXT')))

    def test_front_view_keeps_x(self):
        part = cnc_parts(layout(**BACK4))[0]
        msp = read(part_dxf(part, view='front')).modelspace()
        self.assertEqual(sorted(c.dxf.center.x for c in msp.query('CIRCLE')), [100, 100, 900, 900])

    def test_edge_pins_are_drill_axes_on_their_edges(self):
        part = cnc_parts(layout(hole_type='edge_pin', holes_per_stone=4, side_offset_mm=150, diameter_mm=6,
                                depth_mm=25, edge_hole_from_back_mm=15))[0]
        msp = read(part_dxf(part, view='front')).modelspace()
        lines = msp.query('LINE[layer=="GR_CNC_EDGE_PIN_BOTTOM_D6_Z25_B15"]')
        self.assertEqual(sorted((ln.dxf.start.x, ln.dxf.start.y, ln.dxf.end.y) for ln in lines), [(150, 0, 25), (850, 0, 25)])
        self.assertEqual(len(msp.query('LINE[layer=="GR_CNC_EDGE_PIN_TOP_D6_Z25_B15"]')), 2)
        self.assertEqual(len(msp.query('CIRCLE')), 0)

    def test_file_passes_ezdxf_audit(self):
        doc = read(part_dxf(cnc_parts(layout(**BACK4))[0], view='back'))
        auditor = doc.audit()
        self.assertEqual(len(auditor.errors), 0)

    def test_view_is_required(self):
        with self.assertRaises(ValueError):
            part_dxf(cnc_parts(layout(**BACK4))[0], view=None)


class ZipTests(unittest.TestCase):
    def test_zip_has_one_dxf_per_part_an_index_and_a_readme(self):
        data = parts_zip(layout(**BACK4), view='back')
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = z.namelist()
            self.assertIn('ST-01_x6_1000x600x30_BACK.dxf', names)
            self.assertIn('index.csv', names)
            self.assertIn('README.txt', names)
            rows = list(csv.DictReader(io.StringIO(z.read('index.csv').decode())))
            self.assertEqual(rows[0]['quantity'], '6')
            read(z.read('ST-01_x6_1000x600x30_BACK.dxf').decode())

    def test_withheld_holes_named_in_the_file(self):
        p = dict(BACK4)
        p.pop('depth_mm')
        with zipfile.ZipFile(io.BytesIO(parts_zip(layout(**p), view='back'))) as z:
            self.assertTrue(any(n.endswith('_NO-HOLES-RFI.dxf') for n in z.namelist()))
            self.assertIn('holes.depth_mm', z.read('README.txt').decode())


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = testing_support.AuthEnv().__enter__()
        cls.client = testing_support.logged_in_client(cls.env)

    @classmethod
    def tearDownClass(cls):
        cls.env.__exit__(None, None, None)

    def test_zip_download(self):
        r = self.client.post('/api/fabrication/cnc-dxf.zip', json={'plan': PLAN, 'holes': BACK4, 'view': 'back'})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers['content-type'], 'application/zip')
        self.assertTrue(zipfile.ZipFile(io.BytesIO(r.content)).namelist())

    def test_view_must_be_stated(self):
        r = self.client.post('/api/fabrication/cnc-dxf.zip', json={'plan': PLAN, 'holes': BACK4})
        self.assertEqual(r.status_code, 422)


if __name__ == '__main__':
    unittest.main()
