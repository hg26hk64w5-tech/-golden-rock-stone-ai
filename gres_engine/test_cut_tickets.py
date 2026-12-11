"""Cut ticket per stone mark: size, thickness, finish, quantity and the work on each edge, from
the details that touch each panel. Written before cut_tickets.py existed; seen failing first."""
import re
import tempfile
import unittest
from datetime import date

import ezdxf

from cut_tickets import EDGES, FINISH_RFI, NO_DETAIL, annotate_cut_tickets, edge_lengths, edge_of, panel_edges, tickets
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


class CutTicketDrawing(unittest.TestCase):
    """The ticket sketch carries what published competitor tickets show and ours did not: real
    dimensions (HS Toolbox), edge work drawn on the edge itself with a legend (HS Toolbox JG), edge
    work in metres (HS Toolbox, DDL) and a title strip with project, revision, sheet n / N and date
    (DDL, faCADes). Written before the change; seen failing first."""

    @classmethod
    def setUpClass(cls):
        raw = two_corner_fixture()
        cls.r = generate(raw, lookup(raw), tempfile.mkdtemp())
        cls.pkg = cls.r['detail_package']
        cls.doc = ezdxf.readfile(cls.r['dxf'])
        cls.tickets = tickets(cls.pkg)

    def layout(self, mark):
        return self.doc.layouts.get(f'CT-{mark}')

    def texts(self, mark):
        return [e.dxf.text for e in self.layout(mark).query('TEXT')]

    def test_real_dimensions_on_the_sketch(self):
        for t in self.tickets:
            lay = self.layout(t['mark'])
            dims = [e.dxf.text for e in lay.query('TEXT[layer=="GR-CT-DIM"]')]
            self.assertIn(f"{t['width_mm']:g}", dims, t['mark'])
            self.assertIn(f"{t['height_mm']:g}", dims, t['mark'])
            self.assertGreaterEqual(len(lay.query('LINE[layer=="GR-CT-DIM"]')), 6)  # 2 dim lines + 4 extension lines

    def test_edge_work_drawn_on_its_edge(self):
        for t in self.tickets:
            v = t['variants'][0]['edges']
            confirmed = [e for e in EDGES if not any('RFI' in w for w in v[e])]
            open_ = [e for e in EDGES if e not in confirmed]
            lay = self.layout(t['mark'])
            bands = lay.query('LWPOLYLINE[layer=="GR-CT-EDGE"]')
            self.assertEqual(len(bands), len(confirmed), t['mark'])
            circles = lay.query('CIRCLE[layer=="GR-CT-EDGE-RFI"]')
            self.assertEqual(bool(circles), bool(open_), t['mark'])
        texts = self.texts(self.tickets[0]['mark'])
        self.assertIn('EDGE WORK FROM DETAILS', texts)
        self.assertIn('NO CONFIRMED FINISH (RFI)', texts)

    def test_band_sits_on_its_own_edge(self):
        checked = set()
        for t in self.tickets:
            v = t['variants'][0]['edges']
            confirmed = [e for e in EDGES if not any('RFI' in w for w in v[e])]
            if len(confirmed) != 1:
                continue
            (edge,) = confirmed
            lay = self.layout(t['mark'])
            pts = lay.query('LWPOLYLINE[layer=="GR-CT-STONE"]')[0].get_points('xy')
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            (band,) = lay.query('LWPOLYLINE[layer=="GR-CT-EDGE"]')
            for x, y in band.get_points('xy'):  # just inside the stone, on that edge
                near = {'BOTTOM': y - min(ys), 'TOP': max(ys) - y, 'LEFT': x - min(xs), 'RIGHT': max(xs) - x}[edge]
                self.assertTrue(0 <= near <= 2, (t['mark'], edge))
            checked.add(edge)
        self.assertEqual(checked, set(EDGES))  # the fixture has a single confirmed edge on each side

    def test_edge_metres(self):
        for t in self.tickets:
            confirmed, open_ = edge_lengths(t)
            expected = sum((t['width_mm'] if e in ('TOP', 'BOTTOM') else t['height_mm']) * v['quantity']
                           for v in t['variants'] for e in EDGES if not any('RFI' in w for w in v['edges'][e])) / 1000
            self.assertAlmostEqual(confirmed, expected, places=6)
            self.assertAlmostEqual(confirmed + open_, 2 * (t['width_mm'] + t['height_mm']) * t['quantity'] / 1000, places=6)
            texts = self.texts(t['mark'])
            self.assertIn(f'{confirmed:.2f}', texts)
            self.assertIn(f'{open_:.2f}', texts)

    def test_title_strip(self):
        n = len(self.tickets)
        for i, t in enumerate(self.tickets, 1):
            texts = self.texts(t['mark'])
            for label in ('PROJECT', 'REVISION', 'SHEET', 'DATE'):
                self.assertIn(label, texts)
            self.assertIn('Synthetic merge test', texts)
            self.assertIn('T293', texts)
            self.assertIn(f'{i} / {n}', texts)
            self.assertTrue(any(re.fullmatch(r'\d{4}-\d{2}-\d{2}', x) for x in texts))

    def test_title_strip_never_guesses(self):
        doc = ezdxf.new()
        annotate_cut_tickets(doc, self.pkg, issued=date(2026, 12, 11))
        texts = [e.dxf.text for e in doc.layouts.get(f"CT-{self.tickets[0]['mark']}").query('TEXT')]
        self.assertIn('RFI - project name not given', texts)
        self.assertIn('RFI - revision not given', texts)
        self.assertIn('2026-12-11', texts)


if __name__ == '__main__':
    unittest.main()
