"""Revision comparison between two plan versions (revision_diff.py). Synthetic walls only."""
import copy
import csv
import io
import unittest

import testing_support
from cladding import PlanRequest, plan
from fixing_holes import HolePattern, hole_layout
from revision_diff import diff_csv, diff_stones, diff_svg, input_changes, revision_diff
from stone_set import stones_from_plan
from test_fixing_holes import BACK4, PLAN


def stone(pid, x, y, w=1000, h=600, t=30, mark='ST-01', material='Test Limestone'):
    return dict(panel_id=pid, wall_id='Zone 1', mark=mark, material=material, x_mm=x, y_mm=y, width_mm=w,
                height_mm=h, thickness_mm=t, edge_work=None)


def version(changes=None, holes=None):
    p = copy.deepcopy(PLAN)
    p.update(changes or {})
    request = PlanRequest(**p)
    stones = stones_from_plan(request, plan(request))
    if holes is not None:
        stones = hole_layout(stones, HolePattern(**holes), request)['stones']
    return request, stones


def by_status(diff):
    out = {}
    for r in diff['stones']:
        out.setdefault(r['status'], []).append(((r['before'] or {}).get('panel_id'),
                                                (r['after'] or {}).get('panel_id')))
    return out


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.before = [stone('P1-1', 0, 0), stone('P1-2', 1000, 0), stone('P1-3', 2000, 0),
                       stone('P2-1', 0, 600), stone('P2-2', 1000, 600)]
        self.after = [stone('P1-1', 0, 0),                       # same
                      stone('P1-2', 1000, 0, mark='ST-02'),      # new mark only
                      stone('P1-3', 2000, 0, w=900),             # resized in place
                      stone('P2-2', 1500, 600),                  # moved, same size
                      stone('P3-1', 0, 1200)]                    # new; P2-1 gone

    def test_each_kind_of_change(self):
        d = diff_stones(self.before, self.after)
        s = by_status(d)
        self.assertEqual(s['unchanged'], [('P1-1', 'P1-1')])
        self.assertEqual(s['relabelled'], [('P1-2', 'P1-2')])
        self.assertEqual(s['resized'], [('P1-3', 'P1-3')])
        self.assertEqual(s['moved'], [('P2-2', 'P2-2')])
        self.assertEqual(s['removed'], [('P2-1', None)])
        self.assertEqual(s['added'], [(None, 'P3-1')])
        self.assertEqual(d['counts'], {'added': 1, 'removed': 1, 'resized': 1, 'moved': 1, 'holes_changed': 0,
                                       'relabelled': 1, 'unchanged': 1})

    def test_changes_and_factory_actions(self):
        d = diff_stones(self.before, self.after)
        row = {(r['after'] or r['before'])['panel_id']: r for r in d['stones']}
        self.assertEqual(row['P1-2']['changes'], ['mark'])
        self.assertEqual(row['P1-3']['changes'], ['size'])
        self.assertEqual(row['P2-2']['changes'], ['position'])
        self.assertEqual(d['actions']['cut_new'], ['P3-1', 'P1-3'])
        self.assertEqual(d['actions']['cancel'], ['P2-1'])
        self.assertEqual(d['actions']['move_only'], ['P2-2'])
        self.assertEqual(sorted(d['actions']['relabel']), ['P1-2', 'P2-2'])
        self.assertEqual(d['actions']['redrill'], [])

    def test_renumbered_stone_in_the_same_place_is_the_same_stone(self):
        d = diff_stones([stone('P1-1', 0, 0)], [stone('A-7', 0, 0)])
        self.assertEqual(d['stones'][0]['status'], 'relabelled')
        self.assertEqual(d['stones'][0]['changes'], ['panel_id'])

    def test_thickness_and_material_mean_recut(self):
        d = diff_stones([stone('P1-1', 0, 0), stone('P1-2', 1000, 0)],
                        [stone('P1-1', 0, 0, t=40), stone('P1-2', 1000, 0, material='Other stone')])
        row = {r['after']['panel_id']: r for r in d['stones']}
        self.assertEqual(row['P1-1']['status'], 'resized')
        self.assertEqual(row['P1-1']['changes'], ['thickness'])
        self.assertEqual(row['P1-2']['changes'], ['material'])
        self.assertEqual(sorted(d['actions']['cut_new']), ['P1-1', 'P1-2'])


class PlanVersionTests(unittest.TestCase):
    def test_same_plan_has_no_changes(self):
        r1, s1 = version()
        r2, s2 = version()
        d = revision_diff(s1, s2, [('plan', r1)], [('plan', r2)])
        self.assertEqual(d['stones_changed'], 0)
        self.assertEqual(d['counts']['unchanged'], 6)
        self.assertEqual(d['input_changes'], [])

    def test_taller_wall_adds_a_course_and_resizes_the_rest(self):
        r1, s1 = version()
        r2, s2 = version({'height_mm': 1500})
        d = revision_diff(s1, s2, [('plan', r1)], [('plan', r2)])
        self.assertEqual((d['stones_before'], d['stones_after']), (6, 9))
        self.assertEqual(d['counts']['added'], 3)
        self.assertEqual(d['counts']['resized'], 6)
        self.assertEqual(d['input_changes'], [{'field': 'plan.height_mm', 'before': 1200.0, 'after': 1500.0}])
        upper = next(r for r in d['stones'] if r['after'] and r['after']['panel_id'] == 'P2-1')
        self.assertEqual(upper['changes'], ['size', 'position'])

    def test_holes_change_means_redrill_only(self):
        r1, s1 = version(holes=BACK4)
        r2, s2 = version(holes={**BACK4, 'side_offset_mm': 120})
        d = revision_diff(s1, s2, compare_holes=True)
        self.assertEqual(d['counts']['holes_changed'], 6)
        self.assertEqual(len(d['actions']['redrill']), 6)
        self.assertEqual(d['actions']['cut_new'], [])
        d = revision_diff(s1, s2, compare_holes=False)
        self.assertEqual(d['stones_changed'], 0)

    def test_input_changes_lists_nested_fields(self):
        a = HolePattern(**BACK4)
        b = HolePattern(**{**BACK4, 'depth_mm': 20})
        self.assertEqual(input_changes(a, b, 'holes'), [{'field': 'holes.depth_mm', 'before': 18.0, 'after': 20.0}])


class OutputTests(unittest.TestCase):
    def setUp(self):
        r1, s1 = version()
        r2, s2 = version({'height_mm': 1500})
        self.diff = revision_diff(s1, s2, [('plan', r1)], [('plan', r2)])

    def test_csv_lists_changed_stones_only(self):
        rows = list(csv.DictReader(io.StringIO(diff_csv(self.diff))))
        self.assertEqual(len(rows), 9)
        self.assertEqual({r['status'] for r in rows}, {'added', 'resized'})
        p21 = next(r for r in rows if r['after_panel_id'] == 'P2-1')
        self.assertEqual((p21['before_size_mm'], p21['after_size_mm']), ('1000x600x30', '1000x500x30'))
        self.assertEqual((p21['before_xy_mm'], p21['after_xy_mm']), ('0,600', '0,500'))

    def test_svg_colours_and_legend(self):
        svg = diff_svg(self.diff)
        self.assertIn('9 of 9 stones changed', svg)
        self.assertIn('added: 3', svg)
        self.assertIn('resized: 6', svg)
        self.assertIn('PRELIMINARY', svg)

    def test_removed_stones_are_dashed_red(self):
        d = diff_stones([stone('P1-1', 0, 0), stone('P1-2', 1000, 0)], [stone('P1-1', 0, 0)])
        d.update(stones_before=2, stones_after=1, stones_changed=1)
        svg = diff_svg(d)
        self.assertIn('stroke="#c00000" stroke-width="2.5" stroke-dasharray', svg)
        self.assertIn('removed P1-2', svg)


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
        r = TestClient(self.env.main.app).post('/api/fabrication/revision-diff', json={'before': PLAN, 'after': PLAN})
        self.assertEqual(r.status_code, 401)

    def test_json_csv_svg(self):
        body = {'before': PLAN, 'after': {**PLAN, 'height_mm': 1500}}
        r = self.client.post('/api/fabrication/revision-diff', json=body)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['counts']['added'], 3)
        r = self.client.post('/api/fabrication/revision-diff.csv', json=body)
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/csv', r.headers['content-type'])
        r = self.client.post('/api/fabrication/revision-diff.svg', json=body)
        self.assertEqual(r.status_code, 200)
        self.assertIn('image/svg+xml', r.headers['content-type'])

    def test_holes_need_both_versions(self):
        r = self.client.post('/api/fabrication/revision-diff', json={'before': PLAN, 'after': PLAN, 'holes_before': BACK4})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()['holes_compared'])
        self.assertIn('Holes not compared', r.json()['notes'][0])
        r = self.client.post('/api/fabrication/revision-diff',
                             json={'before': PLAN, 'after': PLAN, 'holes_before': BACK4,
                                   'holes_after': {**BACK4, 'depth_mm': 20}})
        self.assertTrue(r.json()['holes_compared'])
        self.assertEqual(r.json()['input_changes'], [{'field': 'holes.depth_mm', 'before': 18.0, 'after': 20.0}])

    def test_unknown_fields_refused(self):
        r = self.client.post('/api/fabrication/revision-diff', json={'before': PLAN, 'after': PLAN, 'x': 1})
        self.assertEqual(r.status_code, 422)


if __name__ == '__main__':
    unittest.main()
