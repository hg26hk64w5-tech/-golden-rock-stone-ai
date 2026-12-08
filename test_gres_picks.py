"""Geometry picked in AutoCAD (GRPICKWALL / GRPICKOPENING) -> GRES wall geometry draft.

Why: typing every wall and opening by hand is what makes the platform slow to feed. The add-in
reads the exact rectangle from the architect's drawing and records where it came from (file,
entity handle, layer, who, when), so the number is traceable instead of typed.
Written before the feature existed; each test was seen failing first.
"""
import unittest

from testing_support import AuthEnv, logged_in_client


def src(handle='1A2B'):
    return {'file': 'VILLA-ELEVATIONS.dwg', 'handle': handle, 'layer': 'A-WALL'}


WALL = {'wall_id': 'WA', 'elevation': 'A', 'width_mm': 4200.0, 'height_mm': 3200.0, 'source': src('W1')}


def opening(oid='AO1', x=1200, y=800, w=1800, h=1400, kind='WINDOW', handle='O1'):
    return {'wall_id': 'WA', 'opening_id': oid, 'kind': kind, 'x_mm': x, 'y_mm': y,
            'width_mm': w, 'height_mm': h, 'source': src(handle)}


class Picks(unittest.TestCase):
    def setUp(self):
        self.env = AuthEnv().__enter__()
        self.c = logged_in_client(self.env)

    def tearDown(self):
        self.env.__exit__(None, None, None)

    def test_requires_login(self):
        from fastapi.testclient import TestClient
        r = TestClient(self.env.main.app).post('/api/gres/picks/wall', json=WALL, follow_redirects=False)
        self.assertIn(r.status_code, (303, 401))

    def test_wall_and_opening_build_the_draft_with_sources(self):
        self.assertEqual(self.c.post('/api/gres/picks/wall', json=WALL).status_code, 200)
        self.assertEqual(self.c.post('/api/gres/picks/opening', json=opening()).status_code, 200)
        d = self.c.get('/api/gres/picks').json()
        (w,) = d['walls']
        self.assertEqual((w['id'], w['elevation'], w['width'], w['height']), ('WA', 'A', 4200.0, 3200.0))
        (o,) = w['openings']
        self.assertEqual((o['id'], o['kind'], o['x'], o['y'], o['width'], o['height']),
                         ('AO1', 'WINDOW', 1200, 800, 1800, 1400))
        self.assertIn('VILLA-ELEVATIONS.dwg', w['geometry_source'])
        self.assertIn('handle W1', w['geometry_source'])
        self.assertIn('eng@goldenrock.ae', w['geometry_source'])
        self.assertIn('handle O1', o['geometry_source'])

    def test_opening_must_be_inside_its_wall(self):
        self.c.post('/api/gres/picks/wall', json=WALL)
        r = self.c.post('/api/gres/picks/opening', json=opening(x=3000, w=1800))
        self.assertEqual(r.status_code, 422)
        self.assertIn('inside', r.text)

    def test_openings_must_not_overlap(self):
        self.c.post('/api/gres/picks/wall', json=WALL)
        self.c.post('/api/gres/picks/opening', json=opening())
        r = self.c.post('/api/gres/picks/opening', json=opening(oid='AO2', x=2000, handle='O2'))
        self.assertEqual(r.status_code, 422)
        self.assertIn('overlap', r.text)

    def test_opening_needs_its_wall_first(self):
        r = self.c.post('/api/gres/picks/opening', json=opening())
        self.assertEqual(r.status_code, 422)

    def test_repicking_an_opening_replaces_it(self):
        self.c.post('/api/gres/picks/wall', json=WALL)
        self.c.post('/api/gres/picks/opening', json=opening())
        self.c.post('/api/gres/picks/opening', json=opening(x=1000, handle='O9'))
        (o,) = self.c.get('/api/gres/picks').json()['walls'][0]['openings']
        self.assertEqual(o['x'], 1000)

    def test_shrinking_a_wall_drops_nothing_silently(self):
        self.c.post('/api/gres/picks/wall', json=WALL)
        self.c.post('/api/gres/picks/opening', json=opening())
        r = self.c.post('/api/gres/picks/wall', json={**WALL, 'width_mm': 2500})
        self.assertEqual(r.status_code, 422)
        self.assertIn('AO1', r.text)

    def test_bad_values_rejected(self):
        for bad in ({**WALL, 'elevation': 'E'}, {**WALL, 'width_mm': 0}, {**WALL, 'wall_id': 'W A!'},
                    {**WALL, 'source': {'file': '', 'handle': 'x', 'layer': 'y'}}):
            self.assertEqual(self.c.post('/api/gres/picks/wall', json=bad).status_code, 422, bad)
        self.c.post('/api/gres/picks/wall', json=WALL)
        self.assertEqual(self.c.post('/api/gres/picks/opening', json=opening(kind='HOLE')).status_code, 422)

    def test_each_user_sees_only_their_picks(self):
        self.c.post('/api/gres/picks/wall', json=WALL)
        other = logged_in_client(self.env, 'reviewer')
        self.assertEqual(other.get('/api/gres/picks').json()['walls'], [])

    def test_delete_wall_and_clear(self):
        self.c.post('/api/gres/picks/wall', json=WALL)
        self.c.post('/api/gres/picks/wall', json={**WALL, 'wall_id': 'WB', 'elevation': 'B'})
        self.assertEqual(self.c.delete('/api/gres/picks/wall/WA').status_code, 200)
        self.assertEqual([w['id'] for w in self.c.get('/api/gres/picks').json()['walls']], ['WB'])
        self.assertEqual(self.c.delete('/api/gres/picks').status_code, 200)
        self.assertEqual(self.c.get('/api/gres/picks').json()['walls'], [])

    def test_picks_survive_restart_and_stay_out_of_real_data(self):
        self.c.post('/api/gres/picks/wall', json=WALL)
        import gres_picks
        self.assertTrue(str(gres_picks.PICKS_DIR).startswith(self.env._tmp.name))
        fresh = gres_picks.PickStore(gres_picks.PICKS_DIR)
        self.assertEqual(len(fresh.draft(self.env.store.get_by_email('eng@goldenrock.ae')['id'])['walls']), 1)


if __name__ == '__main__':
    unittest.main()
