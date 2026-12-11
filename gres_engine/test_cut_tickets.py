"""Cut ticket per stone mark: size, thickness, finish, quantity and the work on each edge, from
the details that touch each panel. Written before cut_tickets.py existed; seen failing first."""
import tempfile
import unittest

import ezdxf

from cut_tickets import EDGES, FINISH_RFI, NO_DETAIL, edge_of, panel_edges, tickets
from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def datum(v):
    return dict(value=v, unit='mm', verified=True, source='SYNTHETIC CUT TICKET TEST ONLY')


def two_corner_fixture():
    """Elevation A with an external mitred corner at both ends: the end panels are mirror images."""
    raw = detailed_fixture()
    raw['walls'][0]['corners'] = [
        dict(id=f'C{p}', position=p, kind='EXTERNAL', corner_joint=datum('45_DEGREE_MITRE'),
             waterproofing=datum('PROJECT SPEC REQUIRED')) for p in ('LEFT', 'RIGHT')]
    return raw


class CutTickets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = two_corner_fixture()
        cls.r = generate(raw, lookup(raw), tempfile.mkdtemp())
        cls.pkg = cls.r['detail_package']
        cls.doc = ezdxf.readfile(cls.r['dxf'])
        cls.tickets = tickets(cls.pkg)
        cls.edges = panel_edges(cls.pkg)

    def test_one_ticket_per_mark_covering_every_panel(self):
        self.assertEqual([t['mark'] for t in self.tickets], [s['mark'] for s in self.pkg['stone_types']])
        self.assertEqual(sum(t['quantity'] for t in self.tickets), self.pkg['panel_count'])
        for t in self.tickets:
            self.assertEqual(sum(v['quantity'] for v in t['variants']), t['quantity'])

    def test_opening_details_land_on_the_facing_edge(self):
        expected = {'JAMB_LEFT': 'RIGHT', 'JAMB_RIGHT': 'LEFT', 'HEAD': 'BOTTOM', 'SILL': 'TOP'}
        seen = set()
        for d in self.pkg['details']:
            if d['side'] not in expected:
                continue
            for pid in d['panel_ids']:
                self.assertIn(d['id'], [did for _, did in self.edges[pid][expected[d['side']]]], (d['side'], pid))
                others = [e for e in EDGES if e != expected[d['side']]]
                self.assertFalse(any(d['id'] == did for e in others for _, did in self.edges[pid][e]))
                seen.add(d['side'])
        self.assertEqual(seen, set(expected))  # the fixture really exercises each side

    def test_corners_are_handed(self):
        corners = {d['corner_position']: d for d in self.pkg['details'] if d['side'] == 'WALL_CORNER'}
        for pos in ('LEFT', 'RIGHT'):
            for pid in corners[pos]['panel_ids']:
                self.assertIn(('EXTERNAL CORNER, 45 DEGREE MITRE', corners[pos]['id']), self.edges[pid][pos])
        # Mirror panels share a mark (same size, same detail kinds) but not the same edges.
        handed = [t for t in self.tickets if len(t['variants']) > 1]
        self.assertTrue(handed)
        for t in handed:
            self.assertTrue(any('edge layouts' in x for x in t['open_items']))

    def test_same_work_on_different_openings_is_one_variant(self):
        # The fixture has a window head on elevations B, C and D: one edge layout, three details.
        heads = [t for t in self.tickets if any(v['edges']['BOTTOM'] == ['WINDOW HEAD'] for v in t['variants'])]
        self.assertTrue(heads)
        for t in heads:
            (v,) = [v for v in t['variants'] if v['edges']['BOTTOM'] == ['WINDOW HEAD']]
            self.assertEqual(len(v['details']), 3)

    def test_nothing_assumed(self):
        for t in self.tickets:
            self.assertIsNone(t['finish'])
            self.assertIn('Surface finish is not in the input.', t['open_items'])
        plain = [v for t in self.tickets for v in t['variants'] if all(w == [NO_DETAIL] for w in v['edges'].values())]
        self.assertTrue(plain)  # field stones: every edge says it has no detail, none is called "sawn"
        self.assertEqual(tickets(self.pkg, finish='HONED')[0]['finish'], 'HONED')

    def test_unknown_detail_side_is_refused(self):
        with self.assertRaises(ValueError):
            panel_edges(dict(details=[dict(id='D-X', side='CROWN')],
                             panels=[dict(panel_id='P1', detail_ids=['D-X'])]))
        self.assertIsNone(edge_of(dict(side='WALL_CORNER', corner_position=None)))

    def test_dxf_has_one_ticket_layout_per_mark(self):
        names = [l.name for l in self.doc.layouts if l.name.startswith('CT-')]
        self.assertEqual(names, [f"CT-{t['mark']}" for t in self.tickets])
        lay = self.doc.layouts.get(names[0])
        texts = [e.dxf.text for e in lay.query('TEXT')]
        self.assertIn(f"CUT TICKET {self.tickets[0]['mark']}", texts)
        self.assertIn(FINISH_RFI, texts)
        self.assertTrue(any('NOT FOR CUTTING' in x for x in texts))
        self.assertEqual(self.r['audit_errors'], 0)
        self.assertEqual(self.r['audit_fixes'], 0)


if __name__ == '__main__':
    unittest.main()
