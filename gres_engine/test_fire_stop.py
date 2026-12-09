"""Fire and smoke stop at the slab edge.

Why (course, stone and review episodes): a fire and smoke stop closes the cavity at every slab
edge - rockwool on a galvanised closure sheet, sealed. Vertical section at the slab level:
slab edge, substrate, waterproofing, rockwool fire stop across the cavity on its closure, fire
sealant at the stone, channel passing through. All sizes and specifications from verified
wall.fire_stops data. A floor level inside a wall with no fire stop is a warning.
Each test seen failing first.
"""
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def datum(v):
    return dict(value=v, unit='mm', verified=True, source='SYNTHETIC FIRE STOP TEST ONLY')


def fire_fixture(level=3000, _with_level=True, **over):
    raw = detailed_fixture()
    f = dict(id='FS1', level_mm=datum(level), slab_depth_mm=datum(250), firestop_depth_mm=datum(150),
             closure_thickness_mm=datum(1.5), firestop=datum('ROCKWOOL FIRE STOP PER SPEC'),
             closure=datum('GALVANISED STEEL CLOSURE'), sealant=datum('FIRE SEALANT PER SPEC'),
             waterproofing=datum('PROJECT SPEC REQUIRED'))
    for k, v in over.items():
        if v is None:
            f.pop(k, None)
        else:
            f[k] = datum(v)
    raw['walls'][0]['fire_stops'] = [f]
    if _with_level:
        raw['levels'].append(dict(name='FFL1', value_m=level / 1000, y_mm=level, verified=True, source='synthetic fixture'))
    return raw


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def stops(r):
    return [d for d in r['detail_package']['details'] if d['side'] == 'FIRE_STOP']


class FireStop(unittest.TestCase):
    def test_fire_stop_drawn(self):
        r, doc = run(fire_fixture())
        (d,) = stops(r)
        self.assertEqual(d['missing'], [])
        b = doc.blocks[d['id']]
        hatch = [h.dxf.layer for h in b.query('HATCH')]
        self.assertIn('GR-SECTION-FIRESTOP', hatch)
        self.assertIn('GR-SECTION-CLOSURE', hatch)
        self.assertIn('GR-SECTION-SLAB', hatch)
        texts = [t.dxf.text for t in b.query('TEXT')]
        self.assertIn('SECTION: TYPICAL FIRE STOP AT SLAB EDGE', texts)
        self.assertIn('FIRE STOP: ROCKWOOL FIRE STOP PER SPEC', texts)
        self.assertIn('CLOSURE 1.5 MM: GALVANISED STEEL CLOSURE', texts)
        self.assertIn('FIRE SEALANT: FIRE SEALANT PER SPEC', texts)
        self.assertIn('U-CHANNEL PASSES THROUGH - SEAL AROUND IT', texts)
        m = [round(x.get_measurement(), 1) for x in b.query('DIMENSION')]
        for v in (250, 150, 1.5, 110, 25):
            self.assertIn(v, m)
        self.assertEqual(len(doc.audit().errors), 0)
        self.assertNotIn('FIRE_STOP_MISSING_AT_LEVEL', {w['code'] for w in r['facade_review']['warnings'] if w['wall_id'] == 'WA'})

    def test_missing_value_is_rfi(self):
        r, doc = run(fire_fixture(closure=None))
        (d,) = stops(r)
        self.assertIn('fire_stop.closure', d['missing'])
        self.assertNotIn(d['id'], doc.blocks)
        self.assertIn(d['id'], [x['detail_id'] for x in r['coordination']['wall_rfis']])

    def test_level_outside_wall_is_conflict(self):
        r, _ = run(fire_fixture(level=9000, _with_level=False))
        self.assertIn('FIRE_STOP_LEVEL_OUTSIDE_WALL', stops(r)[0]['missing'])

    def test_closure_must_be_thinner_than_fire_stop(self):
        r, _ = run(fire_fixture(closure_thickness_mm=200))
        self.assertIn('CLOSURE_FIRESTOP_CONFLICT', stops(r)[0]['missing'])

    def test_level_without_fire_stop_warns(self):
        raw = fire_fixture()
        for w in raw['walls'][1:]:
            w.pop('fire_stops', None)
        r, _ = run(raw)
        walls = {w['wall_id'] for w in r['facade_review']['warnings'] if w['code'] == 'FIRE_STOP_MISSING_AT_LEVEL'}
        self.assertEqual(walls, {'WB', 'WC', 'WD'})

    def test_on_sheet_readable(self):
        r, doc = run(fire_fixture())
        (d,) = stops(r)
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
