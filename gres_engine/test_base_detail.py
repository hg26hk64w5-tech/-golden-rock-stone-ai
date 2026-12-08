"""Typical wall base (first course / starter) detail.

Why: every wall needs one (supplier set: 'Stone Skirting'; course: bottom node; site videos:
first course supported from below, lowest course often backed with mortar against impact,
insulation stops above it). Vertical section: finished ground, clearance, load-bearing start
angle under the first course, restraint U-channel above, substrate + waterproofing, optional
confirmed mortar backfill and rockwool with its termination level.
All dimensions from verified data; missing or conflicting values are RFIs and nothing is drawn.
Written before the base detail existed; each test was seen failing first.
"""
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def datum(v):
    return dict(value=v, unit='mm', verified=True, source='SYNTHETIC BASE TEST ONLY')


def base_fixture(_ins=None, **over):
    raw = detailed_fixture(); ins = _ins
    base = dict(ground_clearance_mm=datum(20), start_angle_leg_mm=datum(25),
                start_angle_thickness_mm=datum(3), waterproofing=datum('PROJECT SPEC REQUIRED'))
    for k, v in over.items():
        if v is None:
            base.pop(k, None)
        else:
            base[k] = datum(v)
    raw['walls'][0]['base'] = base
    if ins:
        raw['walls'][0]['installation']['insulation_mm'] = datum(ins)
    return raw


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def bases(r):
    return [d for d in r['detail_package']['details'] if d['side'] == 'WALL_BASE']


class BaseDetail(unittest.TestCase):
    def test_base_drawn_from_verified_data(self):
        r, doc = run(base_fixture(mortar_backfill_mm=300, insulation_termination_mm=400, _ins=50))
        (d,) = bases(r)
        self.assertEqual(d['missing'], [])
        b = doc.blocks[d['id']]
        hatch = [h.dxf.layer for h in b.query('HATCH')]
        self.assertIn('GR-SECTION-STONE', hatch)
        self.assertIn('GR-SECTION-SUBSTRATE', hatch)
        self.assertIn('GR-SECTION-MORTAR', hatch)
        self.assertIn('GR-SECTION-SUPPORT', hatch)          # load-bearing start angle
        self.assertEqual(hatch.count('GR-SECTION-CHANNEL'), 1)  # restraint channel
        texts = [t.dxf.text for t in b.query('TEXT')]
        self.assertIn('SECTION: TYPICAL WALL BASE DETAIL', texts)
        self.assertIn('START ANGLE L25 x 25 x 3 - LOAD-BEARING', texts)
        self.assertIn('MORTAR BACKFILL 300 MM', texts)
        self.assertIn('FINISHED GROUND LEVEL', texts)
        self.assertTrue(any(t.startswith('ROCKWOOL') and 'TERMINATES +400' in t for t in texts))
        measured = [round(x.get_measurement(), 2) for x in b.query('DIMENSION')]
        for v in (20, 25, 110, 300, 400):        # clearance, stone, cavity, mortar, insulation level
            self.assertIn(v, measured)
        self.assertEqual(len(doc.audit().errors), 0)

    def test_without_optional_items_none_drawn(self):
        r, doc = run(base_fixture())
        (d,) = bases(r)
        self.assertEqual(d['missing'], [])
        layers = {e.dxf.layer for e in doc.blocks[d['id']]}
        self.assertNotIn('GR-SECTION-MORTAR', layers)
        self.assertNotIn('GR-SECTION-INSULATION', layers)

    def test_missing_start_angle_is_rfi(self):
        r, doc = run(base_fixture(start_angle_leg_mm=None))
        (d,) = bases(r)
        self.assertIn('base.start_angle_leg_mm', d['missing'])
        self.assertNotIn(d['id'], doc.blocks)
        self.assertEqual([x['corner_id'] for x in r['coordination']['corner_rfis']], [])
        self.assertIn(d['id'], [x['detail_id'] for x in r['coordination']['wall_rfis']])

    def test_angle_must_reach_under_the_stone(self):
        # bearing (leg - thickness) under the 25 mm stone must be at least t/2
        r, _ = run(base_fixture(start_angle_leg_mm=12))
        self.assertIn('START_ANGLE_TOO_SHORT', bases(r)[0]['missing'])

    def test_insulation_below_mortar_is_conflict(self):
        r, _ = run(base_fixture(mortar_backfill_mm=500, insulation_termination_mm=300))
        self.assertIn('INSULATION_TERMINATION_CONFLICT', bases(r)[0]['missing'])

    def test_on_sheet_readable(self):
        r, doc = run(base_fixture(mortar_backfill_mm=300, insulation_termination_mm=400, _ins=50))
        (d,) = bases(r)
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
