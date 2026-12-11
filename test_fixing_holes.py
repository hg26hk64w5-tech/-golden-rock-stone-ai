"""Fixing hole / pin coordinates per stone (fixing_holes.py). Synthetic walls only."""
import copy
import csv
import io
import math
import re
import unittest

import testing_support
from cladding import PlanRequest, plan
from fixing_holes import HolePattern, hole_layout, holes_csv, holes_sheet_svg
from stone_set import stones_from_plan

# 3000 x 1200 wall, 1000 x 600 stones (3 columns x 2 rows), 30 mm stone.
PLAN = {'system': 'U', 'u_channel_count': 6, 'width_mm': 3000, 'height_mm': 1200, 'dimensions_verified': True,
        'detail_profile': 'project_custom_30mm', 'horizontal_joint_mm': 0, 'vertical_joint_mm': 0,
        'material': {'name': 'Test Limestone', 'thickness_mm': 30, 'slabs': [{'width_mm': 2000, 'height_mm': 1500}],
                     'kerf_mm': 3, 'edge_trim_mm': 10},
        'wall_module': {'preferred_min_mm': 900, 'preferred_max_mm': 1000},
        'survey': {'datum': 'Grid 1', 'wall_offsets_mm': [0, 4]}}
BACK4 = {'hole_type': 'back_anchor', 'holes_per_stone': 4, 'side_offset_mm': 100, 'top_offset_mm': 120,
         'bottom_offset_mm': 150, 'diameter_mm': 11, 'depth_mm': 18, 'source': 'Test detail TD-01'}


def run(plan_changes=None, **pattern):
    p = copy.deepcopy(PLAN)
    p.update(plan_changes or {})
    request = PlanRequest(**p)
    result = plan(request)
    return hole_layout(stones_from_plan(request, result), HolePattern(**pattern), request)


def fields(layout):
    return [r['field'] for r in layout['rfis']]


class StoneSetTests(unittest.TestCase):
    def test_stones_carry_position_and_one_mark_per_size(self):
        p = PlanRequest(**PLAN)
        stones = stones_from_plan(p, plan(p))
        self.assertEqual(len(stones), 6)
        self.assertEqual({(s['width_mm'], s['height_mm'], s['thickness_mm']) for s in stones}, {(1000, 600, 30)})
        self.assertEqual({s['mark'] for s in stones}, {'ST-01'})
        self.assertEqual(sorted((s['x_mm'], s['y_mm']) for s in stones),
                         [(0, 0), (0, 600), (1000, 0), (1000, 600), (2000, 0), (2000, 600)])
        self.assertIsNone(stones[0]['edge_work'])


class BackAnchorTests(unittest.TestCase):
    def test_four_back_anchors_at_the_stated_edge_distances(self):
        lay = run(**BACK4)
        self.assertEqual(lay['status'], 'REVIEW_REQUIRED')
        self.assertEqual(lay['rfis'], [])
        holes = lay['stones'][0]['holes']
        self.assertEqual([(h['id'], h['face'], h['x_mm'], h['y_mm']) for h in holes],
                         [('H1', 'BACK', 100, 150), ('H2', 'BACK', 900, 150), ('H3', 'BACK', 100, 480), ('H4', 'BACK', 900, 480)])
        # Seen from the back (stone face down on the CNC bed) x is mirrored.
        self.assertEqual([h['x_back_view_mm'] for h in holes], [900, 100, 900, 100])
        for h in holes:
            self.assertEqual((h['diameter_mm'], h['depth_mm']), (11, 18))
        self.assertEqual(lay['sources']['side_offset_mm'], 'hole pattern: Test detail TD-01')

    def test_independent_geometry_check_every_hole_inside_and_offsets_measured(self):
        lay = run(**BACK4)
        for s in lay['stones']:
            w, h = s['width_mm'], s['height_mm']
            for hole in s['holes']:
                r = hole['diameter_mm'] / 2
                self.assertTrue(r <= hole['x_mm'] <= w - r and r <= hole['y_mm'] <= h - r)
                self.assertIn(min(hole['x_mm'], w - hole['x_mm']), (100,))
                self.assertIn(hole['y_mm'] if hole['y_mm'] < h / 2 else h - hole['y_mm'], (150, 120))
                self.assertLess(hole['depth_mm'], s['thickness_mm'])

    def test_missing_depth_withholds_every_hole(self):
        p = dict(BACK4)
        p.pop('depth_mm')
        lay = run(**p)
        self.assertEqual(lay['status'], 'RFI_REQUIRED')
        self.assertIn('holes.depth_mm', fields(lay))
        self.assertTrue(all(s['holes'] == [] for s in lay['stones']))

    def test_offsets_and_diameter_fall_back_to_the_plan_fixing_details(self):
        fab = {'fixing_top_offset_mm': 110, 'fixing_bottom_offset_mm': 140, 'fixing_side_offset_mm': 90,
               'hole_diameter_mm': 10}
        lay = run({'fabrication': fab}, hole_type='back_anchor', holes_per_stone=4, depth_mm=18)
        self.assertEqual(lay['rfis'], [])
        h = lay['stones'][0]['holes']
        self.assertEqual([(x['x_mm'], x['y_mm']) for x in h], [(90, 140), (910, 140), (90, 490), (910, 490)])
        self.assertEqual(h[0]['diameter_mm'], 10)
        self.assertEqual(lay['sources']['top_offset_mm'], 'plan fabrication.fixing_top_offset_mm')

    def test_holes_per_stone_from_the_plan(self):
        lay = run({'stone_fixings_per_piece': 4}, **{k: v for k, v in BACK4.items() if k != 'holes_per_stone'})
        self.assertEqual(len(lay['stones'][0]['holes']), 4)
        self.assertEqual(lay['sources']['holes_per_stone'], 'plan stone_fixings_per_piece')

    def test_three_points_need_the_pair_side_and_the_single_position(self):
        lay = run(**{**BACK4, 'holes_per_stone': 3})
        self.assertIn('holes.three_point_side', fields(lay))
        self.assertIn('holes.single_hole_position', fields(lay))
        self.assertTrue(all(s['holes'] == [] for s in lay['stones']))
        lay = run(**{**BACK4, 'holes_per_stone': 3, 'three_point_side': 'top', 'single_hole_position': 'centre'})
        self.assertEqual([(h['x_mm'], h['y_mm']) for h in lay['stones'][0]['holes']], [(500, 150), (100, 480), (900, 480)])

    def test_three_point_side_from_the_plan_bracket_layout(self):
        lay = run({'bracket_layout': {'three_point_side': 'bottom'}},
                  **{**BACK4, 'holes_per_stone': 3, 'single_hole_position': 'left'})
        self.assertEqual([(h['x_mm'], h['y_mm']) for h in lay['stones'][0]['holes']], [(100, 150), (900, 150), (100, 480)])

    def test_depth_through_the_stone_is_a_conflict(self):
        lay = run(**{**BACK4, 'depth_mm': 30})
        self.assertIn('holes.depth_mm', fields(lay))
        self.assertTrue(all(s['holes'] == [] for s in lay['stones']))

    def test_overlapping_offsets_are_refused_per_stone(self):
        lay = run(**{**BACK4, 'side_offset_mm': 500})
        self.assertIn('holes.P1-1', fields(lay))
        self.assertEqual(lay['stones'][0]['holes'], [])
        lay = run(**{**BACK4, 'top_offset_mm': 300, 'bottom_offset_mm': 300})
        self.assertIn('holes.P1-1', fields(lay))

    def test_minimum_edge_distance_and_spacing_are_checked_when_given(self):
        lay = run(**{**BACK4, 'min_edge_distance_mm': 101})
        self.assertIn('holes.P1-1', fields(lay))
        self.assertEqual(lay['stones'][0]['holes'], [])
        self.assertEqual(run(**{**BACK4, 'min_edge_distance_mm': 100})['rfis'], [])
        lay = run(**{**BACK4, 'min_hole_spacing_mm': 400})
        self.assertIn('holes.P1-1', fields(lay))   # 480 - 150 = 330 < 400


class EdgePinTests(unittest.TestCase):
    PIN = {'hole_type': 'edge_pin', 'holes_per_stone': 4, 'side_offset_mm': 150, 'diameter_mm': 6,
           'depth_mm': 25, 'edge_hole_from_back_mm': 15}

    def test_four_pins_in_top_and_bottom_edges(self):
        lay = run(**self.PIN)
        self.assertEqual(lay['rfis'], [])
        h = lay['stones'][0]['holes']
        self.assertEqual([(x['face'], x['x_mm'], x['y_mm'], x['from_back_mm']) for x in h],
                         [('BOTTOM_EDGE', 150, 0, 15), ('BOTTOM_EDGE', 850, 0, 15), ('TOP_EDGE', 150, 600, 15), ('TOP_EDGE', 850, 600, 15)])

    def test_pin_position_in_the_thickness_is_required(self):
        p = dict(self.PIN)
        p.pop('edge_hole_from_back_mm')
        self.assertIn('holes.edge_hole_from_back_mm', fields(run(**p)))

    def test_pin_breaking_out_of_a_face_is_a_conflict(self):
        self.assertIn('holes.edge_hole_from_back_mm', fields(run(**{**self.PIN, 'edge_hole_from_back_mm': 27})))
        self.assertIn('holes.diameter_mm', fields(run(**{**self.PIN, 'diameter_mm': 30})))

    def test_pin_deeper_than_the_stone_is_tall_is_a_conflict(self):
        self.assertIn('holes.P1-1', fields(run(**{**self.PIN, 'depth_mm': 300})))


class ExportTests(unittest.TestCase):
    def test_csv_has_one_row_per_hole_with_both_views(self):
        text = holes_csv(run(**BACK4))
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual(len(rows), 24)
        self.assertEqual(rows[1]['panel_id'], 'P1-1')
        self.assertEqual((float(rows[1]['x_mm']), float(rows[1]['x_back_view_mm'])), (900.0, 100.0))
        self.assertEqual(rows[0]['mark'], 'ST-01')

    def test_sheet_draws_each_hole_once_per_mark_at_true_size(self):
        svg = holes_sheet_svg(run(**BACK4))
        self.assertTrue(svg.startswith('<svg'))
        self.assertEqual(len(re.findall(r'class="hole"', svg)), 4)   # one mark, 4 holes
        radii = {float(r) for r in re.findall(r'class="hole"[^>]* r="([0-9.]+)"', svg)}
        self.assertEqual(len(radii), 1)
        self.assertIn('ST-01', svg)
        self.assertIn('x 6', svg)    # quantity of the mark
        self.assertIn('PRELIMINARY', svg)

    def test_sheet_shows_withheld_holes_as_rfi(self):
        p = dict(BACK4)
        p.pop('depth_mm')
        svg = holes_sheet_svg(run(**p))
        self.assertEqual(len(re.findall(r'class="hole"', svg)), 0)
        self.assertIn('RFI', svg)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = testing_support.AuthEnv().__enter__()
        cls.client = testing_support.logged_in_client(cls.env)

    @classmethod
    def tearDownClass(cls):
        cls.env.__exit__(None, None, None)

    def test_api_needs_login(self):
        from fastapi.testclient import TestClient
        r = TestClient(self.env.main.app).post('/api/fabrication/fixing-holes', json={'plan': PLAN, 'holes': BACK4})
        self.assertEqual(r.status_code, 401)

    def test_json_csv_and_svg(self):
        body = {'plan': PLAN, 'holes': BACK4}
        r = self.client.post('/api/fabrication/fixing-holes', json=body)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()['stones']), 6)
        r = self.client.post('/api/fabrication/fixing-holes.csv', json=body)
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/csv', r.headers['content-type'])
        self.assertEqual(len(r.text.strip().splitlines()), 25)
        r = self.client.post('/api/fabrication/fixing-holes.svg', json=body)
        self.assertEqual(r.status_code, 200)
        self.assertIn('image/svg+xml', r.headers['content-type'])

    def test_unknown_fields_are_refused(self):
        r = self.client.post('/api/fabrication/fixing-holes', json={'plan': PLAN, 'holes': {**BACK4, 'guess': 1}})
        self.assertEqual(r.status_code, 422)


if __name__ == '__main__':
    unittest.main()
