"""Stone episodes of the 28-episode Chinese facade course (V-CWCOURSE) as code.

Every lesson cites its episodes; every check flags a value for review and never draws one;
missing inputs are skipped, not assumed.
"""
import tempfile
import unittest

import video_knowledge as vk
from guarded_draftsman import generate
from test_base_detail import base_fixture
from test_merge_guard import lookup


def codes(fs):
    return [f.code if hasattr(f, 'code') else f['code'] for f in fs]


class CourseKnowledge(unittest.TestCase):
    def test_course_lessons_cite_episodes(self):
        kb = vk.load()
        course = [l for l in kb['lessons'] if any(isinstance(s, dict) for s in l['sources'])]
        self.assertGreaterEqual(len(course), 30)
        for l in course:
            c = vk.citations(l['id'])[0]
            self.assertIn('BV1gCSkBZETM/?p=', c)
            self.assertIn('ep. ', c)
            self.assertTrue(l['ar'])

    def test_bad_episode_source_rejected(self):
        import copy
        kb = copy.deepcopy(vk.load())
        kb['lessons'][-1]['sources'] = [{'video': 'V-CWCOURSE', 'episodes': [0]}]
        self.assertTrue(any('episode' in e for e in vk.validate_kb(kb)))

    def test_arabic_questions_find_course_lessons(self):
        for q, expected in {'عمق المجرى القصير': 'SHORT_SLOT_ANCHOR', 'برغي خلفي': 'BACK_ANCHOR',
                            'منطقة الزاوية رياح': 'WIND_ZONES', 'ترقيم الحجر': 'STONE_NUMBERING_RULE',
                            'الدروة': 'PARAPET_ANCHOR'}.items():
            self.assertEqual(vk.search(q)[0]['id'], expected, q)


class StoneAndEdge(unittest.TestCase):
    def test_stone_material(self):
        self.assertEqual(codes(vk.review_stone_material(25, finish='FLAMED')), ['STONE_THIN_COURSE'])
        self.assertEqual(vk.review_stone_material(28, finish='FLAMED'), [])
        self.assertEqual(codes(vk.review_stone_material(30, 1.0, 'GRANITE', sealed_faces=1)), ['GRANITE_ABSORPTION', 'STONE_FACES_NOT_SEALED'])

    def test_short_slot(self):
        f = vk.review_short_slot(30, slot_length_mm=80, slot_depth_mm=10, slot_width_mm=8,
                                 anchor_material='ALUMINIUM', anchor_thickness_mm=3, edge_distance_mm=60)
        self.assertEqual(codes(f), ['SLOT_SHORT', 'SLOT_SHALLOW', 'SLOT_WIDTH', 'ANCHOR_THIN', 'SLOT_EDGE_DISTANCE'])
        self.assertEqual(vk.review_short_slot(30, 100, 15, 7, 'STAINLESS', 3, 120), [])
        # edge distance >= 3t: 40 mm stone needs >= 120
        self.assertEqual(codes(vk.review_short_slot(40, edge_distance_mm=100)), ['SLOT_EDGE_DISTANCE'])
        self.assertEqual(vk.review_short_slot(20, slot_width_mm=12)[-1].severity, 'BLOCK')

    def test_back_anchor(self):
        f = vk.review_back_anchor(30, 'M8', hole_depth_mm=12, edge_distance_mm=100, spacing_mm=900)
        self.assertEqual(codes(f), ['BACK_ANCHOR_SHALLOW', 'BACK_ANCHOR_EDGE', 'BACK_ANCHOR_SPACING'])
        self.assertEqual(vk.review_back_anchor(30, 'M8', 18, 160, 700), [])
        thin = vk.review_back_anchor(20, 'M6', hole_depth_mm=20)
        self.assertEqual([(x.code, x.severity) for x in thin if x.code == 'BACK_ANCHOR_THROUGH_RISK'], [('BACK_ANCHOR_THROUGH_RISK', 'BLOCK')])

    def test_pins_anchor_types_corners_open_joints(self):
        self.assertEqual(codes(vk.review_pin_use(25, 1.2)), ['PINS_ON_TALL_BUILDING', 'PINS_ON_LARGE_PANEL'])
        self.assertEqual(vk.review_pin_use(25, 1.2, uses_pins=False), [])
        self.assertEqual(codes(vk.review_anchor_type('butterfly clip')), ['ANCHOR_TYPE_BEING_BANNED'])
        self.assertEqual(vk.review_corner_fixing('EPOXY GLUE')[0].severity, 'BLOCK')
        self.assertEqual(vk.review_corner_fixing('PINS + EPOXY'), [])
        self.assertEqual(codes(vk.review_open_joint(True, 'galvanised sheet')), ['RAIN_SCREEN_GALVANISED'])
        self.assertEqual(vk.review_open_joint(True, 'ALUMINIUM 2MM'), [])


class FixingsAndFrame(unittest.TestCase):
    def test_bolts_brackets_anchors(self):
        self.assertEqual(codes(vk.review_bolt_set(['NUT'], ['ALUMINIUM', 'GALV STEEL'])), ['BOLT_SET_INCOMPLETE', 'BIMETALLIC_NO_ISOLATION'])
        self.assertEqual(vk.review_bolt_set(['NUT', 'SPRING_WASHER', 'FLAT_WASHER_X2'], ['ALUMINIUM', 'STEEL'], isolation='EPDM'), [])
        self.assertEqual(codes(vk.review_bracket('STEEL', 5, 1, 'M8')), ['BRACKET_THIN', 'BRACKET_FEW_BOLTS', 'BRACKET_BOLT_SMALL'])
        self.assertEqual(vk.review_bracket('ALUMINIUM', 8, 2, 'M10'), [])
        f = vk.review_post_installed_anchor('chemical', 1, 'M8', False, 6, 10, 6)
        self.assertEqual(codes(f), ['CHEMICAL_ANCHOR', 'FEW_ANCHORS_PER_POINT', 'ANCHOR_SMALL', 'NO_PULL_OUT_TEST', 'ANCHOR_UTILISATION', 'EMBED_PLATE_THIN'])
        self.assertEqual(vk.review_post_installed_anchor('mechanical expansion', 2, 'M12', True, 5, 10, 10), [])

    def test_splice_build_up_bottom_fire(self):
        self.assertEqual(codes(vk.review_mullion_splice(10, 300, False)), ['SPLICE_GAP_SMALL', 'SPIGOT_SHORT', 'SITE_CUT_AFTER_GALV'])
        self.assertEqual(codes(vk.review_build_up(150, 30)), ['STEEL_TOO_CLOSE', 'STANDOFF_UNUSUAL'])
        f = vk.review_bottom_and_fire(10, slab_edges=5, fire_stops=3)
        self.assertEqual(codes(f), ['BOTTOM_CLEARANCE_SMALL', 'FIRE_STOP_MISSING'])
        self.assertEqual(f[1].severity, 'BLOCK')

    def test_adjustment_only_flags_absence(self):
        self.assertEqual(codes(vk.review_adjustment(5, None, True)), ['NO_IN_OUT_ADJUSTMENT'])
        self.assertEqual(vk.review_adjustment(3, 10, True), [])   # course numbers are examples, not limits


class Calculations(unittest.TestCase):
    def test_design_weight(self):
        self.assertEqual(vk.stone_design_weight_kg_m2(25), 70.0)
        self.assertEqual(vk.stone_design_weight_kg_m2(30, 2.6), 78.0)
        with self.assertRaises(ValueError):
            vk.stone_design_weight_kg_m2(0)

    def test_wind_zones(self):
        w = vk.wind_zones(30, 40, 0.9)
        self.assertEqual(w['corner_zone_width_m'], 8.0)               # min(2*30/5=12, 40/5=8)
        self.assertEqual(w['zones']['WALL']['pressure_kpa'], 1.0)     # raised to the 1.0 kPa minimum
        self.assertTrue(w['zones']['WALL']['raised_to_minimum'])
        self.assertEqual(w['zones']['CORNER']['pressure_kpa'], 1.26)
        self.assertEqual(w['zones']['SOFFIT']['pressure_kpa'], 1.8)
        with self.assertRaises(ValueError):
            vk.wind_zones(30, 40, 0)                                   # basic pressure never assumed

    def test_parapet_anchor(self):
        self.assertEqual(vk.parapet_anchor(220)['anchor'], 'EXPANSION_ANCHOR')
        self.assertEqual(vk.parapet_anchor(120)['anchor'], 'THROUGH_BOLT')
        self.assertEqual(vk.parapet_anchor(170)['anchor'], 'RFI_ENGINEER_TO_DECIDE')
        with self.assertRaises(ValueError):
            vk.parapet_anchor(None)

    def test_marks_cuts_changes_ordering(self):
        items = [dict(id=1, w=600, h=900, edge=['HEAD'], fix='SLOT'), dict(id=2, w=600.0001, h=900, edge=['HEAD'], fix='SLOT'),
                 dict(id=3, w=600, h=900, edge=['HEAD'], fix='BACK_BOLT'), dict(id=4, w=600, h=900, edge=[], fix='SLOT')]
        self.assertEqual([x['mark'] for x in vk.assign_marks(items, ['w', 'h', 'edge', 'fix'], 'ST')], ['ST-01', 'ST-01', 'ST-02', 'ST-03'])
        with self.assertRaises(ValueError):
            vk.assign_marks([dict(id=1, w=600)], ['w', 'h'], 'ST')
        self.assertEqual(vk.cut_length_with_allowance(1000, 45), 1022)
        self.assertEqual(vk.cut_length_with_allowance(1000, 90), 1000)
        self.assertEqual(codes(vk.check_change_order('STONE', 900, 905)), ['CANNOT_LENGTHEN'])
        self.assertEqual(vk.check_change_order('STEEL', 900, 905), [])
        self.assertEqual(vk.check_change_order('STONE', 900, 880), [])
        self.assertEqual(codes(vk.check_ordering(False)), ['ORDER_BEFORE_SURVEY'])
        self.assertEqual(codes(vk.mullion_install_check([3000, 3002, 3006])), ['MULLION_TOPS_OUT'])

    def test_package_review_form(self):
        form = vk.package_review_form()
        self.assertEqual(len(form), 6)
        self.assertTrue(all(r['check_ar'] and r['result'] is None for r in form))


class ProjectReview(unittest.TestCase):
    def test_course_checks_run_on_project_data(self):
        raw = base_fixture()
        w = raw['walls'][0]
        w['short_slot'] = dict(slot_length_mm=80)
        w['bracket'] = dict(material='STEEL', thickness_mm=4)
        w['corners'] = [dict(id='C1', fixing_method='glue')]
        raw['building_height_m'] = 30
        raw['site_survey_returned'] = False
        raw['slab_edges'], raw['fire_stops'] = 4, 4
        e = vk.review(raw)
        found = codes(e['findings'])
        for c in ('SLOT_SHORT', 'BRACKET_THIN', 'CORNER_GLUED_ONLY', 'PINS_ON_TALL_BUILDING', 'ORDER_BEFORE_SURVEY', 'PANEL_WIDTH_COST'):
            self.assertIn(c, found)
        self.assertNotIn('FIRE_STOP_MISSING', found)
        self.assertTrue(e['blocked'])
        self.assertEqual(len(e['package_review_form']), 6)

    def test_engine_stone_marks_follow_course_rule(self):
        """Same ST mark only for identical material, thickness, size and edge working."""
        raw = base_fixture()
        r = generate(raw, lookup(raw), tempfile.mkdtemp())
        rows = r['detail_package']['panels']
        sig = {}
        for row in rows:
            key = (row['material'], row['thickness_mm'], round(row['width_mm'], 1), round(row['height_mm'], 1), tuple(row['edge_work']))
            sig.setdefault(row['mark'], set()).add(key)
        self.assertTrue(all(len(v) == 1 for v in sig.values()))
        self.assertGreater(len(sig), 1)


if __name__ == '__main__':
    unittest.main()
