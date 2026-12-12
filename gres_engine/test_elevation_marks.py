"""Elevation sheets (SD-xx) show each stone's mark: the mark under its panel id, a fill colour per
mark and a legend of the marks on that sheet with size and count. faCADes' published elevation
tells piece types apart by fill; ours had only the tiny panel id. Written before elevation_marks.py
existed; seen failing first."""
import collections
import tempfile
import unittest

import ezdxf

from elevation_marks import LEGEND_TITLE, annotate_elevation_marks, mark_colours
from guarded_draftsman import generate
from test_cut_tickets import two_corner_fixture
from test_merge_guard import lookup


def inside(p, poly):
    xs, ys = [q[0] for q in poly], [q[1] for q in poly]
    return min(xs) <= p[0] <= max(xs) and min(ys) <= p[1] <= max(ys)


class ElevationMarks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = two_corner_fixture()
        cls.r = generate(raw, lookup(raw), tempfile.mkdtemp())
        cls.pkg = cls.r['detail_package']
        cls.doc = ezdxf.readfile(cls.r['dxf'])
        cls.mark = {p['panel_id']: p['mark'] for p in cls.pkg['panels']}
        cls.sheets = [l for l in cls.doc.layouts if l.name.startswith('SD-') and l.query('TEXT[layer=="GR-PANEL-ID"]')]

    def test_fixture_has_elevation_sheets(self):
        self.assertGreaterEqual(len(self.sheets), 2)
        self.assertEqual(self.r['audit_errors'], 0)
        self.assertEqual(self.r['audit_fixes'], 0)

    def test_mark_written_under_every_panel_id(self):
        for lay in self.sheets:
            marks = lay.query('TEXT[layer=="GR-PANEL-MARK"]')
            for t in lay.query('TEXT[layer=="GR-PANEL-ID"]'):
                p, h = t.dxf.insert, t.dxf.height
                below = [m.dxf.text for m in marks
                         if abs(m.dxf.insert.x - p.x) < 1e-6 and 0 < p.y - m.dxf.insert.y <= 2 * h]
                self.assertEqual(below, [self.mark[t.dxf.text]], (lay.name, t.dxf.text))

    def test_one_fill_per_panel_coloured_by_mark(self):
        colours = mark_colours(self.pkg)
        self.assertEqual(len(set(colours.values())), len(colours))  # every mark its own colour
        for lay in self.sheets:
            ids = lay.query('TEXT[layer=="GR-PANEL-ID"]')
            fills = lay.query('HATCH[layer=="GR-MARK-FILL"]')
            self.assertEqual(len(fills), len(ids), lay.name)
            for t in ids:
                p = (t.dxf.insert.x, t.dxf.insert.y)
                (fill,) = [f for f in fills if inside(p, f.paths[0].vertices)]
                self.assertEqual(fill.dxf.color, colours[self.mark[t.dxf.text]], (lay.name, t.dxf.text))

    def test_fills_drawn_under_the_lines_and_text(self):
        for lay in self.sheets:
            order = dict(lay.get_redraw_order())
            fill = {f.dxf.handle for f in lay.query('HATCH[layer=="GR-MARK-FILL"]')}
            self.assertTrue(fill)
            text = lay.query('TEXT[layer=="GR-PANEL-ID"]')[0]
            key = lambda h: int(order.get(h, h), 16)
            self.assertTrue(all(key(h) < key(text.dxf.handle) for h in fill), lay.name)

    def test_legend_lists_marks_on_this_sheet_only(self):
        types = {t['mark']: t for t in self.pkg['stone_types']}
        for lay in self.sheets:
            counts = collections.Counter(self.mark[t.dxf.text] for t in lay.query('TEXT[layer=="GR-PANEL-ID"]'))
            legend = [t.dxf.text for t in lay.query('TEXT[layer=="GR-MARK-LEGEND"]')]
            self.assertEqual(legend[0], LEGEND_TITLE)
            rows = legend[1:]
            self.assertEqual([r.split()[0] for r in rows], sorted(counts))
            for r in rows:
                m = r.split()[0]
                t = types[m]
                self.assertEqual(r, f"{m}  {t['width_mm']:g} x {t['height_mm']:g}  x{counts[m]}")
            swatches = lay.query('HATCH[layer=="GR-MARK-LEGEND"]')
            self.assertEqual(len(swatches), len(rows))

    def test_long_legend_is_cut_with_a_pointer_to_the_schedule(self):
        doc = ezdxf.new()
        lay = doc.layouts.new('SD-99')
        panels, types = [], []
        for i in range(60):
            pid, mark = f'P{i}', f'ST-{i + 1:02d}'
            x = i * 20
            lay.add_lwpolyline([(x, 0), (x + 18, 0), (x + 18, 18), (x, 18)], close=True, dxfattribs={'layer': 'GR-JOINT'})
            lay.add_text(pid, height=1, dxfattribs={'insert': (x + 5, 9), 'layer': 'GR-PANEL-ID'})
            panels.append(dict(panel_id=pid, mark=mark))
            types.append(dict(mark=mark, width_mm=600, height_mm=500))
        annotate_elevation_marks(doc, dict(panels=panels, stone_types=types))
        legend = [t.dxf.text for t in lay.query('TEXT[layer=="GR-MARK-LEGEND"]')]
        self.assertTrue(legend[-1].startswith('+'))
        self.assertIn('SN', legend[-1])
        self.assertEqual(len(lay.query('HATCH[layer=="GR-MARK-FILL"]')), 60)
        self.assertEqual(len(doc.audit().errors), 0)


if __name__ == '__main__':
    unittest.main()
