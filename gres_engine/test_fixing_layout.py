"""U-channel fixing layout by the rule in drawing_styles/DQ_fixing.json: two channels 200 mm in
from each panel column's edges, one centre channel under 540 mm, 100 mm past the stone top and
bottom, one clip per channel at every horizontal joint. The part below is synthetic (mm): a 110 cm
panel, a 105 cm panel with a 5 cm return, a 40 cm corner strip with 5 cm returns (5 + 40 + 5), two
100 cm panels (the first with a 5 cm return), rows of 50 cm between a 30 cm and a 20 cm course.
The expected values are worked out by hand from the rule."""
import tempfile
import unittest

import ezdxf

from fixing_layout import assign_slivers, columns, compare, layout, load_rules
from guarded_draftsman import generate
from project_profiles import apply_profile, load_profile
from test_base_detail import base_fixture
from test_merge_guard import lookup

X = [0, 1100, 2150, 2200, 2250, 2650, 2700, 2750, 3700, 4700]
Y = [0, 300] + [300 + 500 * i for i in range(1, 12)] + [6000]          # 13 courses, 14 joints with top and bottom
PART = [dict(id=f'S{i}-{j}', bbox_mm=[X[i], Y[j], X[i + 1], Y[j + 1]]) for i in range(len(X) - 1) for j in range(len(Y) - 1)]
# columns 0-1100, 1100-2200, 2200-2700 (50 cm: one centre channel), 2700-3700, 3700-4700
EXPECTED_CHANNELS = [200, 900, 1300, 2000, 2450, 2900, 3500, 3900, 4500]


class Slivers(unittest.TestCase):
    def test_each_stone_keeps_its_own_return(self):
        # 105 face + 5 return | 5 + 40 + 5 strip | 5 return + 95 face
        self.assertEqual(assign_slivers(X, 100), [0, 1100, 2200, 2700, 3700, 4700])

    def test_single_sliver_joins_the_smaller_piece(self):
        self.assertEqual(assign_slivers([0, 1000, 1050, 1460], 100), [0, 1000, 1460])

    def test_run_at_the_end_joins_the_last_piece(self):
        self.assertEqual(assign_slivers([0, 1000, 1050, 1100], 100), [0, 1100])


class Rule(unittest.TestCase):
    def test_channels_by_the_rule(self):
        fl = layout(PART)
        xs = sorted(c['x'] for c in fl['channels'])
        self.assertEqual(xs, EXPECTED_CHANNELS)
        self.assertEqual(compare(xs, EXPECTED_CHANNELS)['recall_pct'], 100.0)

    def test_columns_and_offsets(self):
        cols = columns(PART, load_rules())
        self.assertEqual(cols, [(0, 1100), (1100, 2200), (2200, 2700), (2700, 3700), (3700, 4700)])

    def test_channel_length_and_clips(self):
        fl = layout(PART)
        # 9 channels from 100 below to 100 above the 6000 mm high part
        self.assertTrue(all(c['y0'] == -100 and c['y1'] == 6100 for c in fl['channels']))
        self.assertAlmostEqual(fl['channel_length_m'], 9 * 6.2)
        # one clip at every horizontal joint (14 incl. top and bottom) on each channel: 9 x 14
        self.assertEqual(fl['clips'], 126)

    def test_narrow_column_gets_one_centre_channel(self):
        panels = [dict(id='a', bbox_mm=[0, 0, 430, 1000])]
        self.assertEqual([c['x'] for c in layout(panels)['channels']], [215])
        panels = [dict(id='b', bbox_mm=[0, 0, 550, 1000])]
        self.assertEqual([c['x'] for c in layout(panels)['channels']], [200, 350])


class EnginePackage(unittest.TestCase):
    def test_dq_package_has_fixing_sheets(self):
        raw = apply_profile(base_fixture(), load_profile('SAMPLE_DQ'))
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
