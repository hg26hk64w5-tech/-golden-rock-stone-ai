import random
import unittest

from pydantic import ValidationError

from profile_cutting import ProfileCuttingRequest, pieces_from_channels, plan_cuts

U = 'U-channel 40x40x3'


def req(lengths, stock=None, kerf=0.0, profile=U):
    body = {'pieces': [{'id': f'P{i}', 'profile': profile, 'length_mm': L} for i, L in enumerate(lengths, 1)],
            'kerf_mm': kerf}
    if stock is not None:
        body['stock'] = [{'profile': profile, 'lengths_mm': stock}]
    return ProfileCuttingRequest(**body)


def only(result):
    (p,) = result['profiles']
    return p


def bar_fits(bar, kerf):
    cuts = [c['length_mm'] for c in bar['cuts']]
    return sum(cuts) + (len(cuts) - 1) * kerf <= bar['stock_mm'] + 1e-9


class NestingTests(unittest.TestCase):
    def test_exact_fit_counts_kerf_between_cuts(self):
        p = only(plan_cuts(req([1000, 1000, 994], [3000], kerf=3)))
        self.assertEqual(p['status'], 'PLANNED')
        self.assertEqual(p['bar_count'], 1)
        self.assertEqual(p['bars'][0]['offcut_mm'], 0)
        self.assertAlmostEqual(p['waste_mm'], 6)

    def test_kerf_can_push_a_cut_onto_another_bar(self):
        self.assertEqual(only(plan_cuts(req([1000, 1000, 1000], [3000], kerf=0)))['bar_count'], 1)
        self.assertEqual(only(plan_cuts(req([1000, 1000, 1000], [3000], kerf=3)))['bar_count'], 2)

    def test_longest_first_beats_input_order(self):
        p = only(plan_cuts(req([1200, 1200, 1800, 1800], [3000])))
        self.assertEqual(p['bar_count'], 2)
        self.assertEqual(p['bar_count_min'], 2)
        for b in p['bars']:
            self.assertEqual(sorted(c['length_mm'] for c in b['cuts']), [1200, 1800])

    def test_picks_the_stock_length_that_buys_least(self):
        p = only(plan_cuts(req([1450] * 4, [2800, 3000])))
        self.assertEqual({b['stock_mm'] for b in p['bars']}, {3000})
        self.assertEqual(p['purchased_mm'], 6000)

    def test_a_short_last_bar_uses_a_shorter_stock_length(self):
        p = only(plan_cuts(req([2500, 900], [1000, 3000])))
        self.assertEqual(sorted(b['stock_mm'] for b in p['bars']), [1000, 3000])
        self.assertEqual(p['purchased_mm'], 4000)

    def test_every_piece_cut_once_and_no_bar_overfilled(self):
        rnd = random.Random(7)
        for _ in range(40):
            lengths = [rnd.randint(150, 2900) for _ in range(rnd.randint(1, 60))]
            kerf = rnd.choice([0, 3, 4.5])
            p = only(plan_cuts(req(lengths, [3000, 6000], kerf=kerf)))
            cut = sorted(c['id'] for b in p['bars'] for c in b['cuts'])
            self.assertEqual(cut, sorted(f'P{i}' for i in range(1, len(lengths) + 1)))
            self.assertTrue(all(bar_fits(b, kerf) for b in p['bars']))
            self.assertGreaterEqual(p['bar_count'], p['bar_count_min'])
            self.assertAlmostEqual(p['purchased_mm'], p['net_mm'] + p['waste_mm'])

    def test_profiles_are_nested_separately(self):
        body = {'pieces': [{'id': 'A', 'profile': 'U-1', 'length_mm': 1000},
                           {'id': 'B', 'profile': 'L-1', 'length_mm': 1000}],
                'stock': [{'profile': 'U-1', 'lengths_mm': [3000]}, {'profile': 'L-1', 'lengths_mm': [3000]}],
                'kerf_mm': 0}
        result = plan_cuts(ProfileCuttingRequest(**body))
        self.assertEqual([(p['profile'], p['bar_count']) for p in result['profiles']], [('L-1', 1), ('U-1', 1)])


class NothingAssumedTests(unittest.TestCase):
    def test_missing_stock_length_is_an_rfi_not_a_default(self):
        result = plan_cuts(req([1000, 1200]))
        p = only(result)
        self.assertEqual(p['status'], 'RFI_REQUIRED')
        self.assertEqual(p['bars'], [])
        self.assertIsNone(p['purchased_mm'])
        self.assertAlmostEqual(p['net_mm'], 2200)
        self.assertTrue(any(r['field'] == f'stock_length:{U}' for r in result['rfis']))

    def test_missing_kerf_is_an_rfi(self):
        body = {'pieces': [{'id': 'A', 'profile': U, 'length_mm': 1000}],
                'stock': [{'profile': U, 'lengths_mm': [3000]}]}
        result = plan_cuts(ProfileCuttingRequest(**body))
        self.assertEqual(only(result)['status'], 'RFI_REQUIRED')
        self.assertEqual(only(result)['bars'], [])
        self.assertTrue(any(r['field'] == 'kerf_mm' for r in result['rfis']))

    def test_a_piece_longer_than_every_stock_length_needs_a_splice_decision(self):
        result = plan_cuts(req([3500, 1000], [3000]))
        p = only(result)
        self.assertEqual(p['status'], 'RFI_REQUIRED')
        self.assertEqual([u['id'] for u in p['unplaced']], ['P1'])
        self.assertEqual([c['id'] for b in p['bars'] for c in b['cuts']], ['P2'])
        self.assertTrue(any('splice' in r['message'] for r in result['rfis']))

    def test_bad_input_is_refused(self):
        dup = {'pieces': [{'id': 'A', 'profile': U, 'length_mm': 10}, {'id': 'A', 'profile': U, 'length_mm': 20}]}
        for body in (dup,
                     {'pieces': [{'id': 'A', 'profile': U, 'length_mm': 0}]},
                     {'pieces': []},
                     {'pieces': [{'id': 'A', 'profile': U, 'length_mm': 10}], 'stock': [{'profile': U, 'lengths_mm': []}]},
                     {'pieces': [{'id': 'A', 'profile': U, 'length_mm': 10}], 'kerf_mm': -1},
                     {'pieces': [{'id': 'A', 'profile': U, 'length_mm': 10, 'extra': 1}]}):
            with self.assertRaises(ValidationError, msg=body):
                ProfileCuttingRequest(**body)


class ChannelAdapterTests(unittest.TestCase):
    def test_channel_runs_become_pieces_at_their_real_length(self):
        pieces = pieces_from_channels([{'x': 0, 'y0': 0, 'y1': 2350.5, 'column': 1},
                                       {'x': 600, 'y0': 2400, 'y1': 400, 'column': 2}], U)
        self.assertEqual([(p.id, p.profile, p.length_mm) for p in pieces], [('CH-001', U, 2350.5), ('CH-002', U, 2000)])


if __name__ == '__main__':
    unittest.main()
