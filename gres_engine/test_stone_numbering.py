"""Stone numbering drawing + stone schedule (course: every panel with a different size, edge
working or fixing gets its own number; the numbering drawing feeds ordering; nothing is ordered
before the site survey). Written before the feature existed; each test was seen failing first.
"""
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


class StoneNumbering(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.doc = run(detailed_fixture())
        cls.pkg = cls.r['detail_package']

    def test_every_panel_has_a_mark(self):
        self.assertTrue(all(p.get('mark') for p in self.pkg['panels']))

    def test_same_mark_only_for_identical_panels(self):
        by_mark = {}
        for p in self.pkg['panels']:
            key = (p['material'], p['thickness_mm'], round(p['width_mm'], 1), round(p['height_mm'], 1),
                   tuple(sorted(p['edge_work'])))
            by_mark.setdefault(p['mark'], set()).add(key)
        for mark, keys in by_mark.items():
            self.assertEqual(len(keys), 1, mark)
        # and different panels never share a mark
        marks_by_key = {}
        for p in self.pkg['panels']:
            key = (p['material'], p['thickness_mm'], round(p['width_mm'], 1), round(p['height_mm'], 1),
                   tuple(sorted(p['edge_work'])))
            marks_by_key.setdefault(key, set()).add(p['mark'])
        self.assertTrue(all(len(m) == 1 for m in marks_by_key.values()))

    def test_schedule_totals_match_panels(self):
        types = self.pkg['stone_types']
        self.assertEqual(sum(t['quantity'] for t in types), self.pkg['panel_count'])
        self.assertAlmostEqual(sum(t['area_m2'] for t in types), self.pkg['face_area_m2'], 6)
        self.assertEqual(len({t['mark'] for t in types}), len(types))
        # largest quantity first, marks numbered in that order
        q = [t['quantity'] for t in types]
        self.assertEqual(q, sorted(q, reverse=True))

    def test_edge_work_comes_from_details(self):
        p = next(p for p in self.pkg['panels'] if p['detail_ids'])
        sides = {d['side'] for d in self.pkg['details'] if d['id'] in p['detail_ids']}
        self.assertEqual(set(p['edge_work']), sides)

    def test_marks_drawn_on_the_elevation(self):
        m = self.doc.modelspace()
        ids = {t.dxf.text: t for t in m.query('TEXT[layer=="GR-PANEL-ID"]')}
        marks = list(m.query('TEXT[layer=="GR-PANEL-MARK"]'))
        self.assertEqual(len(marks), self.pkg['panel_count'])
        for p in self.pkg['panels'][:10]:
            if p['panel_id'] in ids:
                pos = ids[p['panel_id']].dxf.insert
                near = [t for t in marks if t.dxf.text == p['mark'] and abs(t.dxf.insert.x - pos.x) < 200
                        and abs(t.dxf.insert.y - pos.y) < 300]
                self.assertTrue(near, p['panel_id'])

    def test_schedule_sheet(self):
        names = [l.name for l in self.doc.layouts]
        sheets = [n for n in names if n.startswith('SN-')]
        self.assertTrue(sheets)
        texts = ' '.join(t.dxf.text for n in sheets for t in self.doc.layouts.get(n).query('TEXT'))
        for t in self.pkg['stone_types']:
            self.assertIn(t['mark'], texts)
        self.assertIn('NOT FOR ORDERING - SITE SURVEY AND APPROVAL PENDING', texts)
        self.assertEqual(len(self.doc.audit().errors), 0)


if __name__ == '__main__':
    unittest.main()
