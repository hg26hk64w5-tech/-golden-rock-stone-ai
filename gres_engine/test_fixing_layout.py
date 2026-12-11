"""U-channel fixing layout learned from the reference shop drawing DQ-26-801 sheets 1-12..1-15
(drawing_styles/DQ_fixing.json). The PART 5 geometry below is the reference's own (mm): two
122.5 cm panels, a 51 cm corner strip (5 + 41 + 5), two 103.5 cm panels, rows of 50 cm."""
import tempfile
import unittest

import ezdxf

from fixing_layout import assign_slivers, columns, compare, layout, load_rules
from guarded_draftsman import generate
from project_profiles import apply_profile, load_profile
from test_base_detail import base_fixture
from test_merge_guard import lookup

# reference PART 5 faces: x edges as drawn (5 cm returns at the strip), 15 rows (40, 14 x 50, 35 cm)
X = [0, 1225, 2400, 2450, 2500, 2910, 2960, 3010, 3995, 5030]
Y = [0, 400] + [400 + 500 * i for i in range(1, 15)] + [7750]
PART5 = [dict(id=f'P{i}-{j}', bbox_mm=[X[i], Y[j], X[i + 1], Y[j + 1]]) for i in range(len(X) - 1) for j in range(len(Y) - 1)]
REFERENCE_CHANNELS = [200, 1025, 1425, 2250, 2705, 3160, 3795, 4195, 4830]   # measured on sheet 1-15


class Slivers(unittest.TestCase):
    def test_each_stone_keeps_its_own_return(self):
        # 117.5 face + 5 return | 5 + 41 + 5 strip | 5 return + 98.5 face
        self.assertEqual(assign_slivers(X, 100), [0, 1225, 2450, 2960, 3995, 5030])

    def test_single_sliver_joins_the_smaller_piece(self):
        self.assertEqual(assign_slivers([0, 1000, 1050, 1460], 100), [0, 1000, 1460])

    def test_run_at_the_end_joins_the_last_piece(self):
        self.assertEqual(assign_slivers([0, 1000, 1050, 1100], 100), [0, 1100])


class Rule(unittest.TestCase):
    def test_reference_part5_reproduced_exactly(self):
        fl = layout(PART5)
        xs = sorted(c['x'] for c in fl['channels'])
        self.assertEqual(xs, REFERENCE_CHANNELS)
        self.assertEqual(compare(xs, REFERENCE_CHANNELS)['recall_pct'], 100.0)

    def test_columns_and_offsets(self):
        cols = columns(PART5, load_rules())
        self.assertEqual(cols, [(0, 1225), (1225, 2450), (2450, 2960), (2960, 3995), (3995, 5030)])

    def test_channel_length_and_clips(self):
        fl = layout(PART5)
        # 9 channels from 100 below to 100 above the 7750 mm high part (reference: -100 .. 7850)
        self.assertTrue(all(c['y0'] == -100 and c['y1'] == 7850 for c in fl['channels']))
        self.assertAlmostEqual(fl['channel_length_m'], 9 * 7.95)
        # one clip at every horizontal joint (17 incl. top and bottom) on each channel:
        # 9 x 17 = 153, the reference's 153 fixing symbols for PART 5 (one per point; mirrored = orientation)
        self.assertEqual(fl['clips'], 153)

    def test_narrow_column_gets_one_centre_channel(self):
        panels = [dict(id='a', bbox_mm=[0, 0, 430, 1000])]
        self.assertEqual([c['x'] for c in layout(panels)['channels']], [215])
        panels = [dict(id='b', bbox_mm=[0, 0, 550, 1000])]
        self.assertEqual([c['x'] for c in layout(panels)['channels']], [200, 350])


class EnginePackage(unittest.TestCase):
    def test_dq_package_has_fixing_sheets(self):
        raw = apply_profile(base_fixture(), load_profile('D139'))
        r = generate(raw, lookup(raw), tempfile.mkdtemp())
        self.assertEqual(r['status'], 'CAD_GENERATED')
        self.assertTrue(r['drafting_audit']['passed'], r['drafting_audit']['findings'])
        doc = ezdxf.readfile(r['dxf'])
        for i in range(1, 5):
            lay = doc.layouts.get(f'FL-{i:02d}')
            channels = [e for e in lay.query('LWPOLYLINE[layer=="GR-FIXING"]') if len(e) == 4]
            self.assertTrue(channels)
            t = [x.dxf.text for x in lay.query('TEXT')]
            self.assertIn('FIXING LAYOUT', ' '.join(t))
            self.assertTrue(any('CLIPS' in x for x in t))


if __name__ == '__main__':
    unittest.main()
