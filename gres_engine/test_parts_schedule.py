"""Stone schedule and quantities from parts (parts_schedule.py)."""
import unittest

from parts_schedule import quantities, schedule


def part(name, panels, stated=None, drawn=None):
    return dict(part=name, sheet='1-9', stated_area_m2=stated, drawn_area_m2=drawn, status='UNVERIFIED_REFERENCE',
                panels=[dict(id=f'{name}-{i}', **p) for i, p in enumerate(panels)])


# one row: 1175 face + its 50 return | 50 return + 1175 face  -> two 1225 x 500 stones with one return each
ROW = [dict(bbox_mm=[0, 0, 1175, 500]), dict(bbox_mm=[1175, 0, 1225, 500]),
       dict(bbox_mm=[1225, 0, 1275, 500]), dict(bbox_mm=[1275, 0, 2450, 500])]


class Schedule(unittest.TestCase):
    def test_returns_belong_to_their_stone(self):
        s = schedule([part('PART 5', ROW)])
        self.assertEqual(s['stones'], 2)
        (r,) = s['rows']
        self.assertEqual((r['w_mm'], r['h_mm'], r['returns'], r['qty']), (1225, 500, 1, 2))
        self.assertAlmostEqual(s['scheduled_area_m2'], 1.225)
        self.assertAlmostEqual(s['sliver_area_m2'], 0.0)

    def test_same_mark_only_for_identical_stones(self):
        panels = ROW + [dict(bbox_mm=[0, 500, 1225, 1000]), dict(bbox_mm=[1225, 500, 2450, 1000]),
                        dict(bbox_mm=[0, 1000, 2450, 1230], top_strip=True)]
        s = schedule([part('PART 5', panels), part('PART 6', panels)])
        by = {(r['kind'], r['w_mm'], r['h_mm'], r['returns']): r for r in s['rows']}
        self.assertEqual(by[('FACE', 1225, 500, 1)]['qty'], 4)          # with return edge
        self.assertEqual(by[('FACE', 1225, 500, 0)]['qty'], 4)          # without: another mark
        self.assertEqual(by[('TOP', 2450, 230, 0)]['qty'], 2)
        self.assertEqual(by[('FACE', 1225, 500, 1)]['parts'], {'PART 5': 2, 'PART 6': 2})
        self.assertEqual(len({r['mark'] for r in s['rows']}), 3)

    def test_oversized_stone_flagged(self):
        s = schedule([part('PART 1', [dict(bbox_mm=[0, 0, 960, 2350])])])
        self.assertIn('CHECK', s['rows'][0]['check'])

    def test_quantities_total(self):
        p5 = part('PART 5', ROW, stated=1.23, drawn=1.225)
        s = schedule([p5])
        q = quantities([p5], {'PART 5': dict(channel_length_m=7.95, clips=34)}, s)
        self.assertEqual(q[-1]['part'], 'TOTAL')
        self.assertEqual(q[-1]['stones'], 2)
        self.assertEqual(q[-1]['channel_m'], 7.95)
        self.assertAlmostEqual(q[-1]['difference_pct'], round((1.225 - 1.23) / 1.23 * 100, 2))


if __name__ == '__main__':
    unittest.main()
