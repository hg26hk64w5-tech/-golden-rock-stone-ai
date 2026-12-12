"""Start a GRES submission from geometry picked in AutoCAD + a confirmed system template.

Why: the common data (stone, cavity, channel, insulation, panel limits) is the same for every
wall of a project, so the engineer confirms it once instead of typing it per wall; geometry comes
from the picks with its drawing source. What is still missing (opening terminations) is listed,
not guessed. Also: the API model must accept wall corners / base and geometry_source, or the
engine's corner and base details can never be reached through the website.
Written before the feature existed; each test was seen failing first.
"""
import unittest

from testing_support import AuthEnv, gres_submission, logged_in_client


def src(h):
    return {'file': 'VILLA.dwg', 'handle': h, 'layer': 'A-WALL'}


def pick_all(c, skip=None):
    for e in 'ABCD':
        if e == skip:
            continue
        c.post('/api/gres/picks/wall', json={'wall_id': 'W' + e, 'elevation': e, 'width_mm': 4200,
                                              'height_mm': 3200, 'source': src('W' + e)})
        c.post('/api/gres/picks/opening', json={'wall_id': 'W' + e, 'opening_id': e + 'O1', 'kind': 'WINDOW',
                                                 'x_mm': 1200, 'y_mm': 800, 'width_mm': 1800, 'height_mm': 1400,
                                                 'source': src(e + 'O1')})


TEMPLATE = {
    'project_id': 'VILLA-12', 'name': 'Villa 12', 'revision': 'R1', 'confirm': True,
    'material_code': 'TRAV', 'stone_thickness_mm': 25, 'fixing_system': 'U_CHANNEL',
    'substrate': 'BLOCKWORK', 'preferred_panel_width_mm': 600, 'max_panel_height_mm': 700,
    'kerf_mm': 3, 'edge_trim_mm': 10, 'ffl_level_m': 0,
    'installation': {'cavity_mm': 110, 'channel_width_mm': 41, 'channel_depth_mm': 41,
                     'channel_gauge_mm': 2.5, 'channel_clearance_mm': 35, 'insulation_mm': 50},
}


class FromPicks(unittest.TestCase):
    def setUp(self):
        self.env = AuthEnv().__enter__()
        self.c = logged_in_client(self.env)

    def tearDown(self):
        self.env.__exit__(None, None, None)

    def test_submission_built_from_picks_and_template(self):
        pick_all(self.c)
        r = self.c.post('/api/gres/picks/submission', json=TEMPLATE)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        sub = body['submission']
        self.assertEqual([w['elevation'] for w in sub['walls']], ['A', 'B', 'C', 'D'])
        w = sub['walls'][0]
        self.assertEqual((w['width'], w['height'], w['stone_thickness_mm'], w['material_code']), (4200, 3200, 25, 'TRAV'))
        cav = w['installation']['cavity_mm']
        self.assertEqual((cav['value'], cav['unit'], cav['verified']), (110, 'mm', True))
        self.assertIn('SYSTEM TEMPLATE', cav['source'])
        self.assertIn('eng@goldenrock.ae', cav['source'])
        self.assertIn('VILLA.dwg', w['geometry_source'])
        self.assertIn('VILLA.dwg', w['openings'][0]['geometry_source'])
        self.assertTrue(sub['levels'][0]['verified'])
        # what is still open is listed, never filled in
        self.assertTrue(any('AO1' in i and 'termination' in i for i in body['open_items']), body['open_items'])
        # the built submission passes the real API model
        from gres_models import GresProjectSubmission
        GresProjectSubmission(**sub)

    def test_needs_explicit_confirmation(self):
        pick_all(self.c)
        r = self.c.post('/api/gres/picks/submission', json={**TEMPLATE, 'confirm': False})
        self.assertEqual(r.status_code, 422)
        self.assertIn('confirm', r.text)

    def test_missing_elevation_named(self):
        pick_all(self.c, skip='C')
        r = self.c.post('/api/gres/picks/submission', json=TEMPLATE)
        self.assertEqual(r.status_code, 422)
        self.assertIn('C', r.json()['detail'])

    def test_missing_template_value_named(self):
        pick_all(self.c)
        t = {**TEMPLATE, 'installation': {k: v for k, v in TEMPLATE['installation'].items() if k != 'cavity_mm'}}
        r = self.c.post('/api/gres/picks/submission', json=t)
        self.assertEqual(r.status_code, 422)
        self.assertIn('cavity_mm', r.text)

    def test_ffl_level_never_assumed(self):
        # The wall bottoms used to be labelled FFL +-0.000 without anyone entering it.
        pick_all(self.c)
        t = {k: v for k, v in TEMPLATE.items() if k != 'ffl_level_m'}
        r = self.c.post('/api/gres/picks/submission', json=t)
        self.assertEqual(r.status_code, 422)
        self.assertIn('ffl_level_m', r.text)
        r = self.c.post('/api/gres/picks/submission', json={**TEMPLATE, 'ffl_level_m': 0.15})
        self.assertEqual(r.status_code, 422)
        self.assertIn('RFI', r.text)

    def test_cutting_allowances_never_assumed(self):
        pick_all(self.c)
        for k in ('kerf_mm', 'edge_trim_mm'):
            t = {key: v for key, v in TEMPLATE.items() if key != k}
            r = self.c.post('/api/gres/picks/submission', json=t)
            self.assertEqual(r.status_code, 422, k)
            self.assertIn(k, r.text)
        r = self.c.post('/api/gres/picks/submission', json={**TEMPLATE, 'kerf_mm': 0, 'edge_trim_mm': 0})
        self.assertEqual(r.status_code, 200, r.text)
        w = r.json()['submission']['walls'][0]
        self.assertEqual((w['kerf_mm'], w['edge_trim_mm']), (0, 0))

    def test_api_model_accepts_corners_base_and_sources(self):
        from gres_models import GresProjectSubmission
        sub = gres_submission()
        d = {'value': 20, 'unit': 'mm', 'verified': True, 'source': 'X'}
        sub['walls'][0]['corners'] = [{'id': 'C1', 'position': 'RIGHT', 'kind': 'EXTERNAL',
                                       'corner_joint': {**d, 'value': '45_DEGREE_MITRE'},
                                       'waterproofing': {**d, 'value': 'SPEC'}}]
        sub['walls'][0]['base'] = {'ground_clearance_mm': d}
        sub['walls'][0]['geometry_source'] = 'DWG VILLA.dwg handle 1'
        sub['walls'][0]['openings'][0]['geometry_source'] = 'DWG VILLA.dwg handle 2'
        raw = GresProjectSubmission(**sub).to_raw_dict()
        self.assertEqual(raw['walls'][0]['corners'][0]['id'], 'C1')
        self.assertEqual(raw['walls'][0]['base']['ground_clearance_mm']['value'], 20)
        self.assertIn('handle 2', raw['walls'][0]['openings'][0]['geometry_source'])

    def test_picks_page(self):
        pick_all(self.c)
        r = self.c.get('/picks')
        self.assertEqual(r.status_code, 200)
        for text in ('WA', 'AO1', 'VILLA.dwg', 'Create GRES submission', 'cavity_mm'):
            self.assertIn(text, r.text)


if __name__ == '__main__':
    unittest.main()
