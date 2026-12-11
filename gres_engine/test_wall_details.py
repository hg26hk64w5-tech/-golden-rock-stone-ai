"""The typical details beyond openings, base and external corners (wall_details): internal corner,
coping, bracket + anchor (concrete / AAC block), typical horizontal and vertical sections, fire stop,
movement joints, weep holes, soffit, column, beam, interface with another finish, drip groove,
service penetration; plus BUTT and QUIRK MITRE corners. Dimensions from verified data only; a
missing datum or a physical conflict is an RFI and nothing is drawn."""
import copy
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def datum(v):
    return dict(value=v, unit='mm', verified=True, source='SYNTHETIC WALL DETAIL TEST ONLY')


def entry(id_, kind, x=None, **fields):
    e = dict(id=id_, kind=kind, **{k: datum(v) for k, v in fields.items()})
    if x is not None:
        e.update(x_mm=x[0], y_mm=x[1])
    return e


ALL = [
    entry('CP1', 'COPING', (2000, 3200), coping_thickness_mm=40, parapet_width_mm=200, front_overhang_mm=50, back_overhang_mm=30,
          fall_mm=10, bed_mm=15, drip_width_mm=10, drip_depth_mm=6, drip_setback_mm=20,
          coping_fixing='STAINLESS DOWELS + ADHESIVE', waterproofing='PROJECT SPEC'),
    entry('AN1', 'ANCHOR_BRACKET', bracket_projection_mm=60, bracket_flange_mm=80, bracket_thickness_mm=5, anchor_diameter_mm=10,
          anchor_embedment_mm=70, substrate_kind='CONCRETE', anchor_type='WEDGE ANCHOR'),
    entry('AN2', 'ANCHOR_BRACKET', bracket_projection_mm=60, bracket_flange_mm=80, bracket_thickness_mm=5, anchor_diameter_mm=10,
          anchor_embedment_mm=90, substrate_kind='AAC_BLOCK', anchor_type='UNIVERSAL FRAME ANCHOR'),
    entry('HS1', 'TYPICAL_HORIZONTAL_SECTION', vertical_joint_mm=5, channel_edge_mm=200),
    entry('VS1', 'TYPICAL_VERTICAL_SECTION', horizontal_joint_mm=6, kerf_depth_mm=15, kerf_width_mm=5, clip_thickness_mm=3,
          joint_type='OPEN JOINT'),
    entry('FS1', 'FIRE_STOP', barrier_height_mm=150, slab_thickness_mm=200, barrier_spec='60 MIN FIRE-RATED CAVITY BARRIER'),
    entry('MV1', 'MOVEMENT_JOINT_VERTICAL', structural_joint_mm=20, stone_joint_mm=25, sealant_depth_mm=12, sealant='PU SEALANT'),
    entry('MH1', 'MOVEMENT_JOINT_HORIZONTAL', structural_joint_mm=20, stone_joint_mm=25, sealant_depth_mm=12, sealant='PU SEALANT'),
    entry('WP1', 'WEEP', ground_clearance_mm=20, weep_diameter_mm=10, weep_spacing_mm=600, weep_height_mm=60),
    entry('SF1', 'SOFFIT', soffit_cavity_mm=100, soffit_joint_mm=5, hanger='M10 THREADED ROD', safety_fixing='STAINLESS PIN'),
    entry('COL1', 'COLUMN', column_width_mm=400, column_depth_mm=300, corner_joint='45_DEGREE_MITRE'),
    entry('COL2', 'COLUMN', column_width_mm=400, column_depth_mm=400, corner_joint='BUTT', corner_joint_mm=3),
    entry('BM1', 'BEAM', beam_width_mm=300, beam_depth_mm=450, corner_joint='BUTT', corner_joint_mm=5, safety_fixing='STAINLESS PIN'),
    entry('IF1', 'MATERIAL_INTERFACE', interface_joint_mm=10, other_thickness_mm=20, other_material='PAINTED PLASTER', sealant='SILICONE'),
    entry('DR1', 'DRIP', drip_return_mm=150, drip_width_mm=8, drip_depth_mm=5, drip_setback_mm=20),
    entry('SV1', 'SERVICE_PENETRATION', service_width_mm=100, service_height_mm=80, service_clearance_mm=5,
          service='WALL LIGHT BOX', sealant='SILICONE'),
]


def fixture(details=ALL, corners=()):
    raw = detailed_fixture()
    w = raw['walls'][0]
    w['details'] = copy.deepcopy(list(details))
    w['installation']['insulation_mm'] = datum(50)
    w['corners'] = [dict(id=c[0], position=c[1], kind=c[2], corner_joint=datum(c[3]), waterproofing=datum('PROJECT SPEC'),
                         **{k: datum(v) for k, v in c[4].items()}) for c in corners]
    return raw


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def by_id(r):
    return {d['opening_id']: d for d in r['detail_package']['details']}


class AllDrawn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.doc = run(fixture(corners=[('CI1', 'LEFT', 'INTERNAL', '45_DEGREE_MITRE', {}),
                                               ('CI2', 'RIGHT', 'INTERNAL', 'BUTT', dict(corner_joint_mm=5)),
                                               ('CE1', 'LEFT', 'EXTERNAL', 'BUTT', dict(corner_joint_mm=5)),
                                               ('CE2', 'RIGHT', 'EXTERNAL', 'QUIRK_MITRE', dict(quirk_mm=3))]))
        cls.d = by_id(cls.r)

    def test_every_detail_drawn_and_audited(self):
        self.assertEqual(self.r['status'], 'CAD_GENERATED')
        for k in [e['id'] for e in ALL] + ['CI1', 'CI2', 'CE1', 'CE2']:
            d = self.d[k]
            self.assertEqual(d['missing'], [], k)
            self.assertIn(d['id'], self.doc.blocks, k)
            self.assertTrue(d['sheet'].startswith('DT-'), k)
        self.assertTrue(self.r['method_audit']['passed'], self.r['method_audit']['findings'])
        self.assertTrue(self.r['drafting_audit']['passed'], self.r['drafting_audit']['findings'])
        self.assertEqual(len(self.doc.audit().errors), 0)

    def test_titles(self):
        for k, title in (('CP1', 'SECTION: TYPICAL COPING / PARAPET DETAIL'), ('AN1', 'SECTION: TYPICAL BRACKET AND ANCHOR DETAIL'),
                         ('FS1', 'SECTION: TYPICAL FIRE STOP AT SLAB'), ('CI1', 'SECTION: TYPICAL INTERNAL CORNER DETAIL'),
                         ('SV1', 'SECTION: TYPICAL SERVICE PENETRATION (ELEVATION)')):
            texts = [t.dxf.text for t in self.doc.blocks[self.d[k]['id']].query('TEXT')]
            self.assertIn(title, texts)

    def test_verified_values_dimensioned(self):
        def dims(k):
            return {round(x.get_measurement(), 2) for x in self.doc.blocks[self.d[k]['id']].query('DIMENSION')}
        self.assertTrue({50, 30, 40, 10, 200, 15, 20, 6} <= dims('CP1'))         # coping, overhangs, fall, parapet, bed, drip
        self.assertTrue({60, 70, 80, 10, 5} <= dims('AN1'))                        # bracket, embedment, anchor
        self.assertTrue({5, 200, 110, 25} <= dims('HS1'))                          # joint, channel from edge, cavity, stone
        self.assertTrue({6, 15, 5, 3} <= dims('VS1'))                              # joint, kerf, clip
        self.assertTrue({150, 200} <= dims('FS1'))
        self.assertTrue({20, 25, 12} <= dims('MV1') and {20, 25, 12} <= dims('MH1'))
        self.assertTrue({20, 10, 60} <= dims('WP1'))
        self.assertTrue({100, 5} <= dims('SF1'))
        self.assertTrue({400, 300} <= dims('COL1'))
        self.assertTrue({300, 450, 5} <= dims('BM1'))
        self.assertTrue({10, 20, 115} <= dims('IF1'))                              # face step 110 + 25 - 20
        self.assertTrue({150, 8, 5, 20} <= dims('DR1'))
        self.assertTrue({100, 80, 110, 90, 5} <= dims('SV1'))                      # service, cut-out = service + 2 x clearance
        self.assertIn(5, dims('CE1'))
        self.assertIn(3, dims('CE2'))

    def test_substrate_hatch_per_anchor_kind(self):
        layers = lambda k: {h.dxf.layer for h in self.doc.blocks[self.d[k]['id']].query('HATCH')}
        self.assertIn('GR-SECTION-SUBSTRATE', layers('AN1'))
        self.assertIn('GR-SECTION-BLOCK', layers('AN2'))
        self.assertNotIn('GR-SECTION-SUBSTRATE', layers('AN2'))
        texts = [t.dxf.text for t in self.doc.blocks[self.d['AN2']['id']].query('TEXT')]
        self.assertIn('ANCHOR: UNIVERSAL FRAME ANCHOR - SEE SCHEDULE', texts)

    def test_holds_and_callout(self):
        self.assertIn('FIRE_RATING_APPROVAL_PENDING', self.d['FS1']['holds'])
        self.assertIn('OVERHEAD_SAFETY_FIXING_REVIEW_PENDING', self.d['SF1']['holds'])
        self.assertEqual(self.d['CP1']['wall_point_mm'], (2000, 3200))
        self.assertNotIn('wall_point_mm', self.d['AN1'])                          # no verified position: no bubble


class NothingGuessed(unittest.TestCase):
    def one(self, e, corners=()):
        r, doc = run(fixture([e] if e else [], corners))
        d = by_id(r)[e['id'] if e else corners[0][0]]
        return r, doc, d

    def test_missing_datum_is_rfi(self):
        e = copy.deepcopy(ALL[0])
        del e['fall_mm']
        r, doc, d = self.one(e)
        self.assertIn('coping.fall_mm', d['missing'])
        self.assertNotIn(d['id'], doc.blocks)
        self.assertEqual([x['side'] for x in r['coordination']['wall_rfis']], ['COPING'])

    def test_conflicts(self):
        cases = [(ALL[1], dict(bracket_projection_mm=30), 'BRACKET_SHORT_OF_CHANNEL'),
                 (ALL[1], dict(bracket_projection_mm=120), 'BRACKET_CLASH_WITH_STONE'),
                 (ALL[4], dict(clip_thickness_mm=6), 'CLIP_THICKER_THAN_JOINT'),
                 (ALL[4], dict(kerf_width_mm=25), 'KERF_WIDER_THAN_STONE'),
                 (ALL[0], dict(drip_setback_mm=45), 'COPING_DRIP_OUTSIDE_OVERHANG'),
                 (ALL[6], dict(stone_joint_mm=15), 'STONE_JOINT_NARROWER_THAN_STRUCTURAL_JOINT'),
                 (ALL[8], dict(weep_height_mm=22), 'WEEP_BELOW_STONE'),
                 (ALL[9], dict(soffit_cavity_mm=50), 'SOFFIT_CAVITY_TOO_SMALL'),
                 (ALL[3], dict(channel_edge_mm=10), 'CHANNEL_OUTSIDE_STONE')]
        for base, change, rule in cases:
            e = copy.deepcopy(base)
            e.update({k: datum(v) for k, v in change.items()})
            r, doc, d = self.one(e)
            self.assertIn(rule, d['missing'], rule)
            self.assertNotIn(d['id'], doc.blocks, rule)

    def test_unsupported_choices(self):
        e = copy.deepcopy(ALL[1])
        e['substrate_kind'] = datum('TIMBER')
        self.assertIn('ANCHOR_SUBSTRATE_KIND_UNSUPPORTED', self.one(e)[2]['missing'])
        e = copy.deepcopy(ALL[10])
        e['corner_joint'] = datum('5MM_THEN_45_BIRDS_MOUTH')
        self.assertIn('CORNER_JOINT_NOT_DRAWN_FOR_COLUMN', self.one(e)[2]['missing'])
        e = copy.deepcopy(ALL[12])
        del e['corner_joint_mm']
        self.assertIn('corner.corner_joint_mm', self.one(e)[2]['missing'])

    def test_corner_sizes_required(self):
        _, _, d = self.one(None, [('C9', 'RIGHT', 'EXTERNAL', 'QUIRK_MITRE', {})])
        self.assertIn('corner.quirk_mm', d['missing'])
        _, _, d = self.one(None, [('C9', 'RIGHT', 'INTERNAL', '5MM_THEN_45_BIRDS_MOUTH', {})])
        self.assertIn('CORNER_JOINT_NOT_DRAWN_FOR_INTERNAL_CORNER', d['missing'])
        _, _, d = self.one(None, [('C9', 'RIGHT', 'EXTERNAL', 'QUIRK_MITRE', dict(quirk_mm=30))])
        self.assertIn('QUIRK_TOO_DEEP', d['missing'])

    def test_bad_entries_refused(self):
        opening = detailed_fixture()['walls'][0]['openings'][0]['id']
        for bad in (dict(id='X', kind='ROOF'), dict(id='bad id', kind='WEEP'), dict(id='X', kind='WEEP', x_mm=-5, y_mm=0),
                    dict(id=opening, kind='WEEP')):
            with self.assertRaises(ValueError):
                run(fixture([bad]))


if __name__ == '__main__':
    unittest.main()
