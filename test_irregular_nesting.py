"""Irregular parts on slabs with rotation only for no-grain parts (irregular_nesting.py)."""
import itertools
import unittest

from pydantic import ValidationError
from shapely import affinity
from shapely.geometry import Polygon, box

import testing_support
from irregular_nesting import MAX_INSTANCES, IrregularRequest, nest_irregular, nesting_svg
from slab_nesting import nest as guillotine_nest

TRI = [(0, 0), (1000, 0), (0, 600)]
TRAP = [(0, 0), (1200, 0), (900, 500), (300, 500)]
SLAB = {'width_mm': 2500, 'height_mm': 1500, 'kerf_mm': 4, 'edge_trim_mm': 15}


def run(parts, slab=None, step=90):
    return nest_irregular(IrregularRequest(parts=parts, slab=slab or SLAB, rotation_step_deg=step))


def placed(result):
    return [p for s in result['slabs'] for p in s['parts']]


class GeometryCheck(unittest.TestCase):
    """Independent check of every slab: inside the trim, kerf apart, shape kept."""

    def check(self, result, parts, slab=SLAB):
        usable = box(slab['edge_trim_mm'], slab['edge_trim_mm'], slab['width_mm'] - slab['edge_trim_mm'],
                     slab['height_mm'] - slab['edge_trim_mm'])
        by_id = {p['id']: p for p in parts}
        for s in result['slabs']:
            polys = [Polygon(p['outline_mm']) for p in s['parts']]
            for p, poly in zip(s['parts'], polys):
                self.assertTrue(usable.buffer(0.01).covers(poly), p)
                src = Polygon(by_id[p['id']]['outline_mm'])
                if not by_id[p['id']].get('no_grain'):
                    self.assertEqual(p['rotation_deg'], 0, p)
                rot = affinity.rotate(src, p['rotation_deg'], origin=(0, 0))
                minx, miny, _, _ = rot.bounds
                expect = affinity.translate(rot, p['x_mm'] - minx, p['y_mm'] - miny)
                self.assertLess(expect.symmetric_difference(poly).area, 50, p)   # rounding to 0.01 mm only
            for a, b in itertools.combinations(polys, 2):
                self.assertGreaterEqual(a.distance(b), slab['kerf_mm'] - 0.02)


class NestingTests(GeometryCheck):
    def test_grain_parts_are_never_rotated(self):
        parts = [{'id': 'T', 'outline_mm': TRI, 'quantity': 6}]
        r = run(parts, step=15)
        self.assertEqual(r['rotated_parts'], 0)
        self.assertEqual({p['rotation_deg'] for p in placed(r)}, {0})
        self.check(r, parts)

    def test_no_grain_triangles_interlock_and_save_a_slab(self):
        grain = run([{'id': 'T', 'outline_mm': TRI, 'quantity': 6}])
        free = run([{'id': 'T', 'outline_mm': TRI, 'quantity': 6, 'no_grain': True}])
        self.assertEqual(grain['irregular']['slabs_required'], 2)
        self.assertEqual(free['irregular']['slabs_required'], 1)
        self.assertGreater(free['rotated_parts'], 0)
        self.assertEqual(free['current_method']['slabs_required'], 2)
        self.assertEqual(free['slabs_saved'], 1)
        self.check(free, [{'id': 'T', 'outline_mm': TRI, 'no_grain': True}])

    def test_mixed_job_rotates_only_flagged_parts(self):
        parts = [{'id': 'T', 'outline_mm': TRI, 'quantity': 6, 'no_grain': True},
                 {'id': 'Z', 'outline_mm': TRAP, 'quantity': 4}]
        r = run(parts)
        self.assertEqual({p['rotation_deg'] for p in placed(r) if p['id'] == 'Z'}, {0})
        self.assertEqual(len(placed(r)), 10)
        self.assertIn('Only parts flagged no_grain were rotated', r['warnings'][0])
        self.check(r, parts)

    def test_part_that_fits_only_turned(self):
        tall = [(0, 0), (1400, 0), (1400, 2000), (0, 2000)]       # taller than the 1470 mm usable height
        r = run([{'id': 'L', 'outline_mm': tall}])
        self.assertEqual(r['unplaced'][0]['id'], 'L')
        self.assertIn('every allowed orientation', r['unplaced'][0]['reason'])
        r = run([{'id': 'L', 'outline_mm': tall, 'no_grain': True}])
        self.assertEqual(r['unplaced'], [])
        self.assertIn(placed(r)[0]['rotation_deg'], (90, 270))

    def test_kerf_zero_lets_parts_touch(self):
        sq = [(0, 0), (500, 0), (500, 500), (0, 500)]
        slab = {**SLAB, 'kerf_mm': 0, 'edge_trim_mm': 0, 'width_mm': 1000, 'height_mm': 500}
        r = run([{'id': 'S', 'outline_mm': sq, 'quantity': 2}], slab=slab)
        self.assertEqual(r['irregular']['slabs_required'], 1)
        self.assertEqual(r['irregular']['yield_pct'], 100.0)
        self.check(r, [{'id': 'S', 'outline_mm': sq}], slab)

    def test_current_method_is_the_guillotine_plan_of_the_bounding_rectangles(self):
        r = run([{'id': 'Z', 'outline_mm': TRAP, 'quantity': 5}])
        g = guillotine_nest([{'id': f'Z#{n}', 'width_mm': 1200, 'height_mm': 500} for n in range(5)],
                            2500, 1500, 4, 15)
        self.assertEqual(r['current_method']['slabs_required'], g['slabs_required'])
        self.assertEqual(r['current_method']['stone_order_m2'], g['stone_order_m2'])

    def test_bad_outlines_and_too_many_parts_are_refused(self):
        with self.assertRaisesRegex(ValidationError, 'simple polygon'):
            IrregularRequest(parts=[{'id': 'X', 'outline_mm': [(0, 0), (100, 100), (100, 0), (0, 100)]}], slab=SLAB)
        with self.assertRaises(ValidationError):
            IrregularRequest(parts=[{'id': 'X', 'outline_mm': [(0, 0), (100, 0)]}], slab=SLAB)
        req = IrregularRequest(parts=[{'id': 'A', 'outline_mm': TRI, 'quantity': MAX_INSTANCES},
                                      {'id': 'B', 'outline_mm': TRI}], slab=SLAB)
        with self.assertRaisesRegex(ValueError, 'limit'):
            nest_irregular(req)

    def test_turned_part_drops_into_the_notch_beside_a_sloping_one(self):
        # Trimmed slab 920 x 620: a grain-kept triangle takes the lower-left half; the no-grain one
        # fits only turned 180 degrees into the upper-right half, reached by dropping in from the top.
        tri = [(0, 0), (900, 0), (0, 600)]
        slab = {'width_mm': 960, 'height_mm': 660, 'kerf_mm': 4, 'edge_trim_mm': 20}
        parts = [{'id': 'A', 'outline_mm': tri}, {'id': 'B', 'outline_mm': tri, 'no_grain': True}]
        r = nest_irregular(IrregularRequest(parts=parts, slab=slab))
        self.assertEqual(r['irregular']['slabs_required'], 1)
        self.assertEqual({p['id']: p['rotation_deg'] for p in r['slabs'][0]['parts']}, {'A': 0, 'B': 180})
        self.check(r, parts, slab)

    def test_fine_rotation_steps_take_fewer_parts(self):
        fine = IrregularRequest(parts=[{'id': 'T', 'outline_mm': TRI, 'quantity': 61, 'no_grain': True}],
                                slab=SLAB, rotation_step_deg=15)
        with self.assertRaisesRegex(ValueError, '15 degree.*limit is 60'):
            nest_irregular(fine)
        # The step only matters when a part may turn: the same count with grain kept is accepted.
        kept = IrregularRequest(parts=[{'id': 'T', 'outline_mm': TRI, 'quantity': 61}], slab=SLAB,
                                rotation_step_deg=15)
        self.assertEqual(nest_irregular(kept)['rotated_parts'], 0)

    def test_svg_shows_both_plans(self):
        r = run([{'id': 'T', 'outline_mm': TRI, 'quantity': 6, 'no_grain': True}])
        svg = nesting_svg(r)
        self.assertIn('1 slab, yield', svg)
        self.assertIn('current way (rectangles, no rotation): 2 slabs', svg)
        self.assertIn('T 180°', svg)
        self.assertEqual(svg.count('<polygon'), 6)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = testing_support.AuthEnv().__enter__()
        cls.client = testing_support.logged_in_client(cls.env)

    @classmethod
    def tearDownClass(cls):
        cls.env.__exit__(None, None, None)

    BODY = {'parts': [{'id': 'T', 'outline_mm': TRI, 'quantity': 4, 'no_grain': True}], 'slab': SLAB}

    def test_api_needs_login(self):
        from fastapi.testclient import TestClient
        r = TestClient(self.env.main.app).post('/api/fabrication/irregular-nesting', json=self.BODY)
        self.assertEqual(r.status_code, 401)

    def test_json_and_svg(self):
        r = self.client.post('/api/fabrication/irregular-nesting', json=self.BODY)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['irregular']['slabs_required'], 1)
        r = self.client.post('/api/fabrication/irregular-nesting.svg', json=self.BODY)
        self.assertEqual(r.status_code, 200)
        self.assertIn('image/svg+xml', r.headers['content-type'])

    def test_refusals(self):
        bad = {**self.BODY, 'parts': [{'id': 'X', 'outline_mm': [(0, 0), (100, 100), (100, 0), (0, 100)]}]}
        self.assertEqual(self.client.post('/api/fabrication/irregular-nesting', json=bad).status_code, 422)
        many = {**self.BODY, 'parts': [{'id': 'A', 'outline_mm': TRI, 'quantity': MAX_INSTANCES},
                                       {'id': 'B', 'outline_mm': TRI}]}
        r = self.client.post('/api/fabrication/irregular-nesting', json=many)
        self.assertEqual(r.status_code, 422)
        self.assertIn('limit', r.text)
        r = self.client.post('/api/fabrication/irregular-nesting', json={**self.BODY, 'rotation_step_deg': 30})
        self.assertEqual(r.status_code, 422)


if __name__ == '__main__':
    unittest.main()
