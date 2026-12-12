"""Drawing methods database (drawing_methods/methods.json) turned into code.

Checks that the database is valid, that its golden-rule resolution and conflict rules give the
same RFIs as the detail engine, that plans follow the house workflow, and that the audit
accepts the engine's drawings and rejects drawings that break the method.
"""
import copy
import tempfile
import unittest

import ezdxf

import drawing_methods as dm
from coordination import _usable
from guarded_draftsman import generate
from test_base_detail import base_fixture
from test_corner_detail import corner_fixture, run
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def datum(v):
    return dict(value=v, unit='mm', verified=True, source='SYNTHETIC METHODS TEST ONLY')


INSTALL = {k: datum(v) for k, v in zip(('cavity_mm', 'channel_width_mm', 'channel_depth_mm', 'channel_gauge_mm',
                                         'channel_clearance_mm'), (110, 41, 41, 2.5, 35))}
OPENING = {k: datum(v) for k, v in zip(('joint_mm', 'frame_offset_mm', 'frame_depth_mm', 'frame_width_mm',
                                         'return_depth_mm'), (10, 110, 40, 45, 180))}
OPENING.update(sealant=datum('PROJECT SPEC REQUIRED'), waterproofing=datum('PROJECT SPEC REQUIRED'), sill_fall_mm=datum(3))
CTX = dict(stone_thickness_mm=25, fixing_system='U_CHANNEL', opening_kind='WINDOW', substrate='RC WALL')


def data_for(raw, d):
    """Rebuild the datum groups the database expects from a compiled detail of the engine."""
    wall = next(w for w in raw['walls'] if w['id'] == d['wall_id'])
    out = dict(installation=wall.get('installation', {}))
    if d['side'] == 'WALL_BASE':
        out['base'] = wall['base']
    elif d['side'] == 'WALL_CORNER':
        out['corner'] = next(c for c in wall['corners'] if c['id'] == d['opening_id'])
    else:
        op = next(o for o in wall['openings'] if o['id'] == d['opening_id'])
        t = op.get('termination', {})
        out['opening'] = {**t, **t.get('sections', {}).get(d['side'], {})}
    ctx = dict(stone_thickness_mm=wall['stone_thickness_mm'], fixing_system=wall['fixing_system'],
               opening_kind=d['opening_kind'], corner_kind=d.get('corner_kind'))
    return out, ctx


class Database(unittest.TestCase):
    def test_database_is_valid(self):
        self.assertEqual(dm.validate_database(dm.load()), [])

    def test_validation_catches_broken_entries(self):
        db = copy.deepcopy(dm.load())
        db['materials']['STONE']['layer'] = 'NOT-A-LAYER'
        db['workflow'][0]['commands'] = ['FORMAT_C']
        db['rule_sets']['OPENING'][0]['fail_if'] = '__import__("os")'
        db['detail_types']['CROWN'].pop('needs')
        errors = ' | '.join(dm.validate_database(db))
        for part in ('unknown layer NOT-A-LAYER', 'FORMAT_C', 'RETURN_DEPTH_CONFLICT', 'CROWN'):
            self.assertIn(part, errors)

    def test_layer_colours_match_engine(self):
        r, doc = run(corner_fixture(insulation=50))
        for name, layer in dm.load()['layers'].items():
            self.assertEqual(doc.layers.get(name).dxf.color, layer['color'], name)

    def test_layer_script_creates_every_layer(self):
        scr = dm.layer_script()
        self.assertTrue(scr.startswith('-LAYER'))
        for name, layer in dm.load()['layers'].items():
            self.assertIn(f'M\n{name}\nC\n{layer["color"]}\n{name}', scr)


class Expressions(unittest.TestCase):
    def test_arithmetic_and_logic(self):
        self.assertTrue(dm.evaluate('2 * g >= min(w, d)', dict(g=21, w=41, d=50)))
        self.assertFalse(dm.evaluate('a < 0 or a + b > c', dict(a=1, b=2, c=5)))
        self.assertTrue(dm.evaluate("j == 'X' and t <= 5", dict(j='X', t=5)))

    def test_rejects_code(self):
        for bad in ('__import__("os")', 'a.b', 'open("x")', '[1][0]', 'lambda: 1', '(1).__class__'):
            with self.assertRaises((ValueError, SyntaxError)):
                dm.evaluate(bad, dict(a=1))


class GoldenRule(unittest.TestCase):
    def test_usable_matches_engine(self):
        cases = [datum(5), datum(-5), dict(value=5, unit='m', verified=True, source='S'),
                 dict(value=5, unit='mm', verified=False, source='S'), dict(value=5, unit='mm', verified=True, source=' '),
                 dict(value=True, unit='mm', verified=True, source='S'), dict(value=float('nan'), unit='mm', verified=True, source='S'),
                 datum('TEXT'), None]
        for f in ('joint_mm', 'frame_offset_mm', 'sealant'):
            for c in cases:
                self.assertEqual(dm.usable(f, c), _usable(f, c), (f, c))

    def test_ready_opening(self):
        d = dm.resolve('SILL', dict(opening=OPENING, installation=INSTALL), CTX)
        self.assertTrue(d.ready, d.missing)
        self.assertEqual(d.values['sill_fall_mm'], 3)
        self.assertEqual(d.sources['termination.joint_mm'], 'SYNTHETIC METHODS TEST ONLY')

    def test_nothing_is_defaulted(self):
        op = dict(OPENING); op.pop('joint_mm'); op['return_depth_mm'] = dict(op['return_depth_mm'], verified=False)
        d = dm.resolve('HEAD', dict(opening=op, installation={}), CTX)
        self.assertFalse(d.ready)
        self.assertIn('termination.joint_mm', d.missing)
        self.assertIn('termination.return_depth_mm', d.missing)
        self.assertIn('installation.cavity_mm', d.missing)
        self.assertNotIn('joint_mm', d.values)
        self.assertIsNone(dm.plan(d))

    def test_conflicts_explained(self):
        d = dm.resolve('JAMB_LEFT', dict(opening=OPENING, installation=dict(INSTALL, cavity_mm=datum(60))), CTX)
        self.assertIn('CHANNEL_CAVITY_CONFLICT', d.missing)
        self.assertIn('cavity', d.explanations['CHANNEL_CAVITY_CONFLICT'])

    def test_unimplemented_detail_lists_needed_data(self):
        d = dm.resolve('CROWN', {}, CTX)
        self.assertEqual(d.status, 'RFI_REQUIRED')
        self.assertIn('CROWN_NOT_IMPLEMENTED', d.missing)
        self.assertTrue(any(m.startswith('NEEDS: crown_height_mm') for m in d.missing))

    def test_wrong_system_and_internal_corner(self):
        d = dm.resolve('WALL_CORNER', dict(corner=dict(corner_joint=datum('45_DEGREE_MITRE'), waterproofing=datum('W')),
                                           installation=INSTALL), dict(CTX, fixing_system='Z_BRACKET', corner_kind='INTERNAL'))
        self.assertIn('SYSTEM_DETAIL_NOT_IMPLEMENTED', d.missing)
        self.assertIn('INTERNAL_CORNER_DETAIL_NOT_IMPLEMENTED', d.missing)

    def test_same_rfis_as_detail_engine(self):
        """The database rules and the engine agree on every implemented detail, ready or not."""
        raws = [detailed_fixture(), corner_fixture('5MM_THEN_45_BIRDS_MOUTH', insulation=50), base_fixture()]
        conflicted = detailed_fixture()
        conflicted['walls'][0]['installation']['cavity_mm'] = datum(60)
        conflicted['walls'][1]['openings'][0]['termination']['return_depth_mm'] = datum(20)
        conflicted['walls'][2]['openings'][0]['termination']['sill_fall_mm'] = datum(170)
        conflicted['walls'][3]['openings'][0]['termination'].pop('joint_mm')
        raws.append(conflicted)
        bad_base = base_fixture()
        bad_base['walls'][0]['base']['start_angle_leg_mm'] = datum(10)
        raws.append(bad_base)
        compared = 0
        for raw in raws:
            r = generate(raw, lookup(raw), tempfile.mkdtemp())
            for d in r['detail_package']['details']:
                if d['side'] not in dm.load()['detail_types']:
                    continue
                data, ctx = data_for(raw, d)
                dec = dm.resolve(d['side'], data, ctx)
                self.assertEqual(dec.missing, d['missing'], (d['side'], d['wall_id']))
                if dec.ready:
                    self.assertEqual(dec.values, d['values'])
                compared += 1
        self.assertGreater(compared, 50)


class Plans(unittest.TestCase):
    def test_plan_follows_workflow_and_build_up(self):
        d = dm.resolve('SILL', dict(opening=OPENING, installation=dict(INSTALL, insulation_mm=datum(50))), CTX)
        p = dm.plan(d)
        cmds = [a.command for a in p.actions]
        self.assertEqual(cmds[0], 'DXFIN')                       # draw over the architect's drawing
        self.assertLess(cmds.index('PLINE'), cmds.index('TRIM'))
        self.assertLess(cmds.index('TRIM'), cmds.index('HATCH'))
        self.assertLess(cmds.index('HATCH'), cmds.index('DIMLINEAR'))
        self.assertLess(cmds.index('DIMLINEAR'), cmds.index('MLEADER'))
        self.assertEqual(cmds[-1], 'AUDIT')
        plines = [a.parameters['layer'] for a in p.actions if a.command == 'PLINE']
        self.assertEqual(plines, ['GR-SECTION-SUBSTRATE', 'GR-SECTION-WATERPROOF', 'GR-SECTION-INSULATION', 'GR-SECTION-CHANNEL',
                                  'GR-SECTION-FIXING', 'GR-SECTION-STONE', 'GR-SECTION-FRAME', 'GR-SECTION-SEALANT'])
        hatch = {a.parameters['layer']: (a.parameters['pattern'], a.parameters['color']) for a in p.actions if a.command == 'HATCH'}
        self.assertEqual(hatch['GR-SECTION-STONE'], ('SOLID', 30))
        self.assertEqual(hatch['GR-SECTION-SUBSTRATE'], ('ANSI31', 8))
        self.assertEqual(hatch['GR-SECTION-FRAME'], ('ANSI37', 3))
        dims = sorted(a.parameters['value'] for a in p.actions if a.command == 'DIMLINEAR')
        self.assertEqual(dims, [10, 25, 41, 110, 180])
        texts = [a.parameters['text'] for a in p.actions if a.command == 'MLEADER']
        for t in ('STONE CLADDING 25 MM', 'U-CHANNEL 41 x 41 x 2.5', 'ROCKWOOL 50 MM', 'WINDOW FRAME BY OTHERS',
                  'SPRING NUT + BOLT - DESIGN PENDING', 'SUBSTRATE: RC WALL', 'SEALANT: PROJECT SPEC REQUIRED'):
            self.assertIn(t, texts)
        self.assertIn('SECTION: TYPICAL WINDOW SILL DETAIL', [a.parameters.get('text') for a in p.actions])

    def test_no_rockwool_unless_confirmed(self):
        p = dm.plan(dm.resolve('HEAD', dict(opening=OPENING, installation=INSTALL), CTX))
        self.assertNotIn('GR-SECTION-INSULATION', [a.parameters.get('layer') for a in p.actions if a.command in ('PLINE', 'HATCH')])

    def test_birds_mouth_corner_dimensions_nose(self):
        d = dm.resolve('WALL_CORNER', dict(corner=dict(corner_joint=datum('5MM_THEN_45_BIRDS_MOUTH'), waterproofing=datum('W')),
                                           installation=INSTALL), dict(CTX, corner_kind='EXTERNAL'))
        p = dm.plan(d)
        self.assertIn(5, [a.parameters['value'] for a in p.actions if a.command == 'DIMLINEAR'])
        self.assertIn("CORNER JOINT: 5 MM THEN 45 DEGREE BIRD'S MOUTH", [a.parameters.get('text') for a in p.actions])


class Audit(unittest.TestCase):
    def test_engine_drawings_pass(self):
        for raw in (corner_fixture('5MM_THEN_45_BIRDS_MOUTH', insulation=50), base_fixture()):
            r, doc = run(raw)
            self.assertTrue(r['method_audit']['passed'], r['method_audit']['findings'])
            self.assertGreater(r['method_audit']['drawn_details'], 10)

    def test_broken_drawing_is_caught(self):
        r, doc = run(corner_fixture(insulation=50))
        pkg = r['detail_package']
        d = next(x for x in pkg['details'] if x['side'] == 'SILL')
        b = doc.blocks[d['id']]
        next(h for h in b.query('HATCH') if h.dxf.layer == 'GR-SECTION-STONE').dxf.color = 2
        b.add_linear_dim(base=(0, -50), p1=(0, 0), p2=(37, 0), dxfattribs={'layer': 'GR-SECTION-DIM'}).render()
        b.add_line((0, 0), (1, 1), dxfattribs={'layer': 'RANDOM'})
        next(t for t in b.query('TEXT') if t.dxf.text.startswith('SECTION: ')).dxf.text = 'SILL'
        f = ' | '.join(dm.audit_document(doc, pkg)['findings'])
        for part in ('STONE hatch is SOLID/2', 'dimension 37 is not a verified value', 'unknown layer RANDOM',
                     'title "SECTION: TYPICAL WINDOW SILL DETAIL" missing'):
            self.assertIn(part, f)

    def test_rfi_detail_must_not_be_drawn(self):
        r, doc = run(corner_fixture(insulation=50))
        pkg = copy.deepcopy(r['detail_package'])
        pkg['details'][0]['missing'] = ['termination.joint_mm']
        self.assertIn('geometry drawn for an RFI detail', ' '.join(dm.audit_document(doc, pkg)['findings']))

    def test_small_plotted_text_is_caught(self):
        r, doc = run(corner_fixture())
        sheet = doc.layouts.get('DT-001')
        ins = next(i for i in sheet.query('INSERT'))
        ins.dxf.xscale = ins.dxf.yscale = ins.dxf.xscale / 10
        self.assertIn('plots', ' '.join(dm.audit_document(doc, r['detail_package'])['findings']))

    def test_generate_refuses_to_publish_a_method_violation(self):
        import project_details
        original = project_details._fill

        def wrong_colour(block, pts, layer, color=None, pattern=None, scale=1.0):
            return original(block, pts, layer, 2 if layer == 'GR-SECTION-STONE' else color, pattern, scale)
        project_details._fill = wrong_colour
        try:
            raw = corner_fixture()
            out = tempfile.mkdtemp()
            r = generate(raw, lookup(raw), out)
        finally:
            project_details._fill = original
        self.assertEqual(r['status'], 'QA_FAILED')
        self.assertFalse(r['method_audit']['passed'])
        import os
        self.assertEqual(os.listdir(out), [])


class PackageNotesQuantities(unittest.TestCase):
    def test_coverage_names_missing_typical_details(self):
        c = dm.coverage(['JAMB_LEFT', 'JAMB_RIGHT', 'HEAD', 'SILL', 'WALL_BASE', 'WALL_CORNER'])
        self.assertFalse(c['complete'])
        self.assertEqual(c['missing']['OPENINGS'], [])
        self.assertEqual(c['missing']['TOP_OF_WALL'], ['COPING', 'CROWN'])
        self.assertIn('INTERNAL_CORNER', c['missing']['CORNERS'])
        self.assertEqual(dm.coverage(['CROWN'])['missing']['TOP_OF_WALL'], [])

    def test_general_notes(self):
        notes = dm.general_notes()
        self.assertTrue(any('MECHANICALLY' in n for n in notes))
        self.assertTrue(any('MOCK-UP' in n for n in notes))
        self.assertTrue(all(n == n.upper() and n.isascii() for n in notes))

    def test_panel_weight_and_takeoff(self):
        self.assertAlmostEqual(dm.panel_weight_kg(1500, 500, 30), 60.75)
        self.assertEqual(dm.rough_quantities(100), dict(rail_m=250, brackets=500, hooks=800))
        self.assertEqual(dm.check_takeoff(100, dict(rail_m=260, brackets=480, hooks=820)), [])
        self.assertTrue(dm.check_takeoff(100, dict(brackets=100)))
        with self.assertRaises(ValueError):
            dm.panel_weight_kg(0, 500, 30)


if __name__ == '__main__':
    unittest.main()
