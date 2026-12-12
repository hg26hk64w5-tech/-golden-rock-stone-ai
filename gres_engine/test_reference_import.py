"""Reading a reference shop drawing (DQ structure) and redrawing its parts in the DQ style.

A small synthetic reference is built here with the same structure as a real reference file: A3 frame on
layer 'Layout' with the sheet number inside, panel grid as lines on layer '0' (metres), the
engineer's dimensions, 'PART n' and '<area> SQM' labels.
"""
import os
import tempfile
import unittest

import ezdxf

from house_style_dq import _merge_small
from reference_import import extract_parts, redraw_dq


def reference(path, stated='4', extra_dim=True):
    doc = ezdxf.new('R2018')
    m = doc.modelspace()
    doc.layers.add('Layout')
    W, H = 21.0, 21.0 / 2 ** .5                       # A3 frame at 1:50, metres
    m.add_lwpolyline([(0, 0), (W, 0), (W, H), (0, H)], close=True, dxfattribs={'layer': 'Layout'})
    m.add_text('1-6', height=0.2, dxfattribs={'layer': 'Layout', 'insert': (18, 1)})
    x0, y0 = 6.0, 5.0                                 # 2 x 2 panels of 1.00 x 1.00 m with a 2 m wide wall
    for i in range(3):
        m.add_line((x0 + i, y0), (x0 + i, y0 + 2), dxfattribs={'layer': '0'})
        m.add_line((x0, y0 + i), (x0 + 2, y0 + i), dxfattribs={'layer': '0'})
    m.add_text('PART 1', height=0.2, dxfattribs={'layer': '0', 'insert': (x0 + 0.6, y0 - 1.0)})
    m.add_text(f'{stated} SQM', height=0.2, dxfattribs={'layer': '0', 'insert': (x0 + 0.6, y0 - 1.4)})
    for a, b in ((0, 1), (1, 2)):
        m.add_linear_dim(base=(x0, y0 + 2.4), p1=(x0 + a, y0 + 2), p2=(x0 + b, y0 + 2)).render()
    if extra_dim:
        m.add_linear_dim(base=(x0, y0 + 2.8), p1=(x0, y0 + 2), p2=(x0 + 2, y0 + 2)).render()
    m.add_linear_dim(base=(x0 - 0.4, y0), p1=(x0, y0), p2=(x0, y0 + 2), angle=90).render()
    doc.saveas(path)


class Extraction(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'ref.dxf')

    def test_part_panels_area_and_dimensions(self):
        reference(self.path)
        (p,) = extract_parts(self.path, sheets=('1-6',))
        self.assertEqual(p['part'], 'PART 1')
        self.assertEqual(p['status'], 'UNVERIFIED_REFERENCE')
        self.assertEqual(len(p['panels']), 4)
        self.assertAlmostEqual(p['drawn_area_m2'], 4.0)
        self.assertEqual(p['size_mm'], [2000.0, 2000.0])
        values = sorted(v for r in p['dim_rows'] for v in r['values_cm'])
        self.assertEqual(values, [100.0, 100.0, 200.0, 200.0])
        self.assertEqual(p['dims_on_panel_edges_pct'], 100.0)

    def test_area_mismatch_is_an_rfi(self):
        reference(self.path, stated='5')
        (p,) = extract_parts(self.path, sheets=('1-6',))
        self.assertEqual(p['status'], 'RFI_REQUIRED')
        self.assertIn('AREA_MISMATCH', p['missing'][0])

    def test_missing_sheet(self):
        reference(self.path)
        (p,) = extract_parts(self.path, sheets=('9-9',))
        self.assertEqual(p['missing'], ['SHEET_NOT_FOUND'])

    def test_redraw_uses_the_engineers_values(self):
        reference(self.path)
        parts = extract_parts(self.path, sheets=('1-6',))
        out = os.path.join(self.dir, 'out.dxf')
        r = redraw_dq(parts, out, dict(owner='SAMPLE CO', project='TEST', project_no='DQ-1', status='S0 WIP - NOT FOR CONSTRUCTION'))
        self.assertTrue(r['drafting_audit']['passed'], r['drafting_audit']['findings'])
        doc = ezdxf.readfile(out)
        dims = sorted(t.dxf.text for t in doc.layouts.get('PL-01').query('TEXT[layer=="GR-DIMS"]'))
        self.assertEqual(dims, ['100', '100', '200', '200'])
        texts = [t.dxf.text for t in doc.layouts.get('PL-01').query('TEXT')]
        self.assertIn('SHEET NO.:', texts)
        self.assertIn('1-6', texts)


class MergeSmall(unittest.TestCase):
    def test_slivers_join_their_neighbour(self):
        # a 35 cm column drawn as 5 + 25 + 5 next to 71 cm panels -> 71, 71, 35, 93.5
        d = [0, 710, 1420, 1470, 1720, 1770, 2705]
        self.assertEqual(_merge_small(d), [0, 710, 1420, 1770, 2705])

    def test_exact_edges_kept(self):
        d = [0, 995, 1990, 3000]
        self.assertEqual(_merge_small(d), d)


if __name__ == '__main__':
    unittest.main()
