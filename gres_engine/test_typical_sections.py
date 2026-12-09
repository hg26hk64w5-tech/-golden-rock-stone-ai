"""Typical vertical and horizontal sections of a plain wall.

Why: the first sheets of every complete package (supplier concept set: typical vertical and
horizontal sections; course: typical H and V nodes are fixed first, everything else follows).
Panel size is the wall's most common panel from the engine; joints and the channel offset from
the panel edge come from verified wall.typical_sections data. Each stone is supported at its
bottom and restrained at its top (site videos), labelled, sizes design pending.
Each test seen failing first.
"""
import tempfile
import unittest
from collections import Counter

import ezdxf

from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def datum(v):
    return dict(value=v, unit='mm', verified=True, source='SYNTHETIC TYPICAL TEST ONLY')


def typical_fixture(_ins=None, _kerf=None, **over):
    raw = detailed_fixture()
    t = dict(horizontal_joint_mm=datum(5), vertical_joint_mm=datum(3), channel_edge_offset_mm=datum(150),
             waterproofing=datum('PROJECT SPEC REQUIRED'))
    for k, v in over.items():
        if v is None:
            t.pop(k, None)
        else:
            t[k] = datum(v)
    raw['walls'][0]['typical_sections'] = t
    if _ins:
        raw['walls'][0]['installation']['insulation_mm'] = datum(_ins)
    if _kerf is not None:
        for w in raw['walls']:
            w['kerf_mm'] = _kerf
    return raw


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def typicals(r):
    return {d['side']: d for d in r['detail_package']['details'] if d['side'].startswith('TYPICAL_')}


def common_panel(r, wall_id='WA'):
    rows = [p for p in r['detail_package']['panels'] if p['wall_id'] == wall_id]
    return Counter((round(p['width_mm'], 1), round(p['height_mm'], 1)) for p in rows).most_common(1)[0][0]


class TypicalSections(unittest.TestCase):
    def test_both_sections_drawn(self):
        r, doc = run(typical_fixture(_ins=50))
        ds = typicals(r)
        self.assertEqual(set(ds), {'TYPICAL_VERTICAL', 'TYPICAL_HORIZONTAL'})
        w, h = common_panel(r)
        for side, d in ds.items():
            self.assertEqual(d['missing'], [], side)
            self.assertTrue(d['panel_ids'])
            b = doc.blocks[d['id']]
            hatch = [x.dxf.layer for x in b.query('HATCH')]
            self.assertGreaterEqual(hatch.count('GR-SECTION-STONE'), 3)      # panel + neighbours
            self.assertIn('GR-SECTION-INSULATION', hatch)
            self.assertIn('GR-SECTION-CHANNEL', [e.dxf.layer for e in b])
            m = [round(x.get_measurement(), 1) for x in b.query('DIMENSION')]
            self.assertIn(25, m)
            self.assertIn(110, m)
            texts = [t.dxf.text for t in b.query('TEXT')]
            self.assertIn('STONE CLADDING 25 MM', texts)
            if side == 'TYPICAL_VERTICAL':
                self.assertIn('SECTION: TYPICAL VERTICAL SECTION', texts)
                self.assertIn(5, m)                                           # horizontal joint
                self.assertIn(round(h - 5, 1), m)                             # stone = module - joint
                self.assertIn('FIXING AT PANEL BOTTOM: SUPPORT - DESIGN PENDING', texts)
                self.assertIn('FIXING AT PANEL TOP: RESTRAINT - DESIGN PENDING', texts)
            else:
                self.assertIn('SECTION: TYPICAL HORIZONTAL SECTION', texts)
                self.assertIn(3, m)
                self.assertIn(round(w - 3, 1), m)
                self.assertIn(150, m)                                         # channel from panel edge
                self.assertEqual(len(b.query('HATCH[layer=="GR-SECTION-CHANNEL"]')), 2)
        self.assertEqual(len(doc.audit().errors), 0)

    def test_kerf_equal_to_joints_draws_panel_at_engine_size(self):
        r, doc = run(typical_fixture(_kerf=5, vertical_joint_mm=5))
        d = typicals(r)['TYPICAL_VERTICAL']
        self.assertEqual(d['missing'], [])
        _, h = common_panel(r)
        m = [round(x.get_measurement(), 1) for x in doc.blocks[d['id']].query('DIMENSION')]
        self.assertIn(round(h, 1), m)

    def test_kerf_different_from_joint_is_conflict(self):
        r, doc = run(typical_fixture(_kerf=4))
        for d in typicals(r).values():
            self.assertIn('JOINT_KERF_CONFLICT', d['missing'])
            self.assertNotIn(d['id'], doc.blocks)

    def test_missing_values_are_rfis(self):
        r, doc = run(typical_fixture(channel_edge_offset_mm=None))
        ds = typicals(r)
        self.assertIn('typical_sections.channel_edge_offset_mm', ds['TYPICAL_HORIZONTAL']['missing'])
        self.assertEqual(ds['TYPICAL_VERTICAL']['missing'], [])
        self.assertIn(ds['TYPICAL_HORIZONTAL']['id'], [x['detail_id'] for x in r['coordination']['wall_rfis']])
        r, _ = run(typical_fixture(horizontal_joint_mm=None))
        self.assertIn('typical_sections.horizontal_joint_mm', typicals(r)['TYPICAL_VERTICAL']['missing'])

    def test_channel_offset_must_fit_panel(self):
        r, _ = run(typical_fixture(channel_edge_offset_mm=10))                # channel past the edge
        self.assertIn('CHANNEL_OFFSET_CONFLICT', typicals(r)['TYPICAL_HORIZONTAL']['missing'])
        r, _ = run(typical_fixture(channel_edge_offset_mm=5000))
        self.assertIn('CHANNEL_OFFSET_CONFLICT', typicals(r)['TYPICAL_HORIZONTAL']['missing'])

    def test_rules_warn_when_typical_sections_missing(self):
        r, _ = run(detailed_fixture())
        self.assertIn('TYPICAL_SECTIONS_MISSING', {w['code'] for w in r['facade_review']['warnings']})
        r, _ = run(typical_fixture())
        walls = {w['wall_id'] for w in r['facade_review']['warnings'] if w['code'] == 'TYPICAL_SECTIONS_MISSING'}
        self.assertNotIn('WA', walls)

    def test_on_sheet_readable(self):
        r, doc = run(typical_fixture(_ins=50))
        for d in typicals(r).values():
            ref = [i for i in doc.layouts.get(d['sheet']).query('INSERT') if i.dxf.name == d['id']][0]
            s = ref.dxf.xscale
            for t in doc.blocks[d['id']].query('TEXT'):
                if t.dxf.layer == 'GR-SECTION-LABEL':
                    self.assertGreaterEqual(t.dxf.height * s, 1.8, t.dxf.text)
                w = len(t.dxf.text) * t.dxf.height * 1.05
                p = t.dxf.align_point if t.dxf.halign else t.dxf.insert
                x0 = p.x - w if t.dxf.halign == 2 else p.x
                self.assertGreaterEqual(ref.dxf.insert.x + x0 * s, 0, t.dxf.text)
                self.assertLessEqual(ref.dxf.insert.x + (x0 + w) * s, 296, t.dxf.text)


if __name__ == '__main__':
    unittest.main()
