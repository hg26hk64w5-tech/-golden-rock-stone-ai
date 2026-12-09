"""Site survey drawing (SV sheets).

Why (course, survey episodes): before ordering, every dimension the site must measure is marked
'?' on a drawing referenced to the wall, measured more densely at corners; nothing is ordered
until it is returned. The survey lists (1) every missing millimetre value of every detail,
grouped once per wall for shared installation values, and (2) a fixed set of substrate offset
points at the wall corners and mid-span, top and bottom. One SV sheet per wall with numbered
'?' markers and a table. Each test seen failing first.
"""
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from site_survey import build_survey
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


class SiteSurvey(unittest.TestCase):
    def test_standard_points_for_every_wall(self):
        r, doc = run(detailed_fixture())
        items = r['site_survey']['items']
        for wall in ('WA', 'WB', 'WC', 'WD'):
            pts = [i for i in items if i['wall_id'] == wall and i['kind'] == 'SUBSTRATE_OFFSET']
            self.assertEqual(len(pts), 6)
        self.assertEqual([i['no'] for i in items], list(range(1, len(items) + 1)))
        for wall in 'ABCD':
            self.assertIn(f'SV-{wall}', [l.name for l in doc.layouts])

    def test_missing_measurements_become_items(self):
        raw = detailed_fixture()
        del raw['walls'][0]['installation']['cavity_mm']                      # shared by all WA details
        del raw['walls'][1]['openings'][0]['termination']['return_depth_mm']  # one opening of WB
        r, doc = run(raw)
        items = r['site_survey']['items']
        cav = [i for i in items if i['field'] == 'installation.cavity_mm']
        self.assertEqual([i['wall_id'] for i in cav], ['WA'])                 # once per wall, not per detail
        ret = [i for i in items if i['field'] == 'termination.return_depth_mm']
        self.assertEqual({i['wall_id'] for i in ret}, {'WB'})
        self.assertTrue(all(i['detail_id'] for i in ret))
        texts = ' '.join(t.dxf.text for t in doc.layouts.get('SV-B').query('TEXT'))
        self.assertIn('?', texts)
        self.assertIn('termination.return_depth_mm', ' '.join(
            t.text for t in doc.layouts.get('SV-B').query('MTEXT')) + texts)

    def test_specifications_are_not_survey_items(self):
        raw = detailed_fixture()
        del raw['walls'][0]['openings'][0]['termination']['sealant']
        r, _ = run(raw)
        self.assertFalse([i for i in r['site_survey']['items'] if 'sealant' in i['field']])

    def test_unit_build_survey(self):
        raw = detailed_fixture()
        s = build_survey(raw, {'details': []})
        self.assertEqual(len(s['items']), 24)
        self.assertIn('NOT ORDER', s['note'])

    def test_sheet_markers_inside_sheet(self):
        r, doc = run(detailed_fixture())
        for name in ('SV-A', 'SV-D'):
            for e in doc.layouts.get(name).query('TEXT CIRCLE'):
                p = e.dxf.insert if e.dxftype() == 'TEXT' else e.dxf.center
                self.assertTrue(-1 <= p.x <= 401 and -1 <= p.y <= 278, (name, p))
        self.assertEqual(len(doc.audit().errors), 0)


if __name__ == '__main__':
    unittest.main()
