"""Acceptance tests for the slab cutting plan (SLAB_PLAN_SPEC.md). Written first; seen failing."""
import copy
import itertools
import math
import unittest

from cladding import PlanRequest, plan
from test_cladding import BASE
import slab_nesting


def check_geometry(test, slab_plan, slab_w, slab_h, kerf, trim):
    """S3 -- independent of the packer: bounds, overlap and kerf gaps."""
    for slab in slab_plan['slabs']:
        boxes = []
        for p in slab['panels']:
            x, y, w, h = p['x_mm'], p['y_mm'], p['width_mm'], p['height_mm']
            test.assertGreaterEqual(x, trim - 1e-6); test.assertGreaterEqual(y, trim - 1e-6)
            test.assertLessEqual(x + w, slab_w - trim + 1e-6); test.assertLessEqual(y + h, slab_h - trim + 1e-6)
            boxes.append((x, y, x + w, y + h))
        for a, b in itertools.combinations(boxes, 2):
            # separated by at least the kerf on x or on y
            gap_x = max(b[0] - a[2], a[0] - b[2]); gap_y = max(b[1] - a[3], a[1] - b[3])
            test.assertTrue(gap_x >= kerf - 1e-6 or gap_y >= kerf - 1e-6, (a, b))


class S1_RegressionWall(unittest.TestCase):
    def test_one_panel_per_slab_is_reported_with_a_warning(self):
        r = plan(PlanRequest(**copy.deepcopy(BASE)))
        sp = r['slab_plan']
        self.assertEqual(sp['slabs_required'], 6)
        self.assertTrue(all(len(s['panels']) == 1 for s in sp['slabs']))
        self.assertAlmostEqual(sp['yield_pct'], 6 * 1.6 * 0.7 / (6 * 2.5 * 1.4) * 100, places=1)
        self.assertTrue(any('yield' in w.lower() for w in sp['warnings']))
        q = r['quantity_takeoff']
        self.assertEqual(q['slabs_required'], 6)
        self.assertAlmostEqual(q['stone_order_m2'], 21.0, places=3)
        self.assertAlmostEqual(q['slab_waste_m2'], 21.0 - 6.72, places=3)
        check_geometry(self, sp, 2500, 1400, 3, 10)


class S2_GridPacking(unittest.TestCase):
    def test_small_panels_fill_strips_like_the_grid_formula(self):
        panels = [{'id': f'P{i}', 'width_mm': 600, 'height_mm': 400} for i in range(30)]
        sp = slab_nesting.nest(panels, 2500, 1400, kerf_mm=3, trim_mm=10)
        per_slab = math.floor((2480 + 3) / 603) * math.floor((1380 + 3) / 403)  # 4 x 3 = 12
        self.assertEqual(per_slab, 12)
        self.assertEqual(sp['slabs_required'], math.ceil(30 / per_slab))
        self.assertEqual([len(s['panels']) for s in sp['slabs']], [12, 12, 6])
        check_geometry(self, sp, 2500, 1400, 3, 10)


class S3_NoRotation(unittest.TestCase):
    def test_grain_direction_is_kept(self):
        # 1300 x 300 fits only unrotated on a 1400 x 1400 slab... and a 300 x 1300 only unrotated too
        panels = [{'id': 'A', 'width_mm': 1300, 'height_mm': 300}, {'id': 'B', 'width_mm': 300, 'height_mm': 1300}]
        sp = slab_nesting.nest(panels, 1400, 1400, kerf_mm=3, trim_mm=10)
        for s in sp['slabs']:
            for p in s['panels']:
                src = next(x for x in panels if x['id'] == p['id'])
                self.assertEqual((p['width_mm'], p['height_mm']), (src['width_mm'], src['height_mm']))
        check_geometry(self, sp, 1400, 1400, 3, 10)


class S4_TooBig(unittest.TestCase):
    def test_oversize_panel_is_unplaced_not_forced(self):
        sp = slab_nesting.nest([{'id': 'BIG', 'width_mm': 2490, 'height_mm': 500},
                                {'id': 'OK', 'width_mm': 500, 'height_mm': 500}], 2500, 1400, kerf_mm=3, trim_mm=10)
        self.assertEqual([u['id'] for u in sp['unplaced']], ['BIG'])
        self.assertEqual(sp['slabs_required'], 1)


class S5_NoPanels(unittest.TestCase):
    def test_no_panels_means_no_plan(self):
        r = plan(PlanRequest(**{**copy.deepcopy(BASE), 'dimensions_verified': False}))
        self.assertIsNone(r['slab_plan'])
        self.assertIsNone(r['quantity_takeoff']['slabs_required'])
        self.assertIsNone(r['quantity_takeoff']['stone_order_m2'])


class S6_MixedHeights(unittest.TestCase):
    def test_tallest_first_strips(self):
        panels = ([{'id': f'T{i}', 'width_mm': 800, 'height_mm': 700} for i in range(3)] +
                  [{'id': f'S{i}', 'width_mm': 800, 'height_mm': 300} for i in range(6)])
        sp = slab_nesting.nest(panels, 2500, 1400, kerf_mm=3, trim_mm=10)
        # strip 1: three 700-high (2406 wide); strip 2 starts at 10+703: three 300-high; strip 3: three more
        self.assertEqual(sp['slabs_required'], 1)
        self.assertEqual(len(sp['slabs'][0]['panels']), 9)
        self.assertEqual(sp['slabs'][0]['strips'], 3)
        check_geometry(self, sp, 2500, 1400, 3, 10)


class S7_DrawingSheet(unittest.TestCase):
    def test_s04_layers_in_package_and_dxf(self):
        from drawing_engine import to_dxf
        r = plan(PlanRequest(**copy.deepcopy(BASE)))
        layers = {e['layer'] for e in r['drawing_package']['entities'] if e['sheet'] == 'S04'}
        self.assertTrue({'GR_SLAB', 'GR_SLAB_TRIM', 'GR_SLAB_PANEL'} <= layers, layers)
        texts = [e['text'] for e in r['drawing_package']['entities'] if e['sheet'] == 'S04' and e['type'] == 'TEXT']
        self.assertTrue(any('S04 - SLAB CUTTING PLAN' in t for t in texts))
        self.assertIn('GR_SLAB_PANEL', to_dxf(r['drawing_package']))


if __name__ == '__main__':
    unittest.main()
