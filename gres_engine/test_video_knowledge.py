"""Reference-video lessons (video_knowledge/videos.json) as the digital engineer's knowledge.

Every lesson cites its video and timestamp; every check finding cites its lesson; the
project review runs inside generate() and never invents a value.
"""
import copy
import tempfile
import unittest

import video_knowledge as vk
from guarded_draftsman import generate
from test_base_detail import base_fixture
from test_corner_detail import corner_fixture
from test_merge_guard import lookup


def codes(findings):
    return [f.code if hasattr(f, 'code') else f['code'] for f in findings]


class KnowledgeBase(unittest.TestCase):
    def test_valid_and_every_video_used(self):
        kb = vk.load()
        self.assertEqual(vk.validate_kb(kb), [])
        used = {s['video'] if isinstance(s, dict) else s[0] for l in kb['lessons'] for s in l['sources']}
        self.assertEqual(used, set(kb['videos']))
        self.assertGreaterEqual(len(kb['lessons']), 60)

    def test_validation_catches_bad_sources(self):
        kb = copy.deepcopy(vk.load())
        kb['lessons'][0]['sources'].append(['V-NOPE', '0:10', '0:20'])
        kb['lessons'][1]['sources'][0] = ['V-MANARA', '2:00', '1:00']
        kb['lessons'][2]['sources'][0] = ['V-MANARA', '1:75', None]
        kb['lessons'][3]['ar'] = ''
        errors = ' | '.join(vk.validate_kb(kb))
        for part in ('V-NOPE', 'not after end', "'1:75'", 'Arabic'):
            self.assertIn(part, errors)

    def test_citations_link_to_the_moment(self):
        c = vk.citations('GROOVE_CUTTER_NOT_GRINDER')
        self.assertEqual(c, ['Eng. Mohamed Salama - Mechanical marble installation 2023, 1:05-1:26 '
                             'https://www.youtube.com/watch?v=kIWucR_f9f0&t=65s'])
        self.assertIn('bilibili.com/video/BV1cP411a7qA/?t=38', vk.citations('FRAME_FROM_NODE_DETAIL')[0])
        self.assertIn('المصدر', vk.explain('MOCKUP_FIRST', 'ar'))

    def test_search_arabic_and_english(self):
        cases = {'كيف اقص المجرى في الحجر': 'GROOVE_CUTTER_NOT_GRINDER',
                 'الصوف الصخري': 'ROCKWOOL_ONLY_IF_SPECIFIED',
                 'ميول البلاط': 'PAVING_FALLS_ON_STRINGS',
                 'التركيب بالمونة للواجهة الخارجية': 'MECHANICAL_FIXING_EXTERNAL',
                 'wind restraint overturning': 'SUPPORT_BELOW_RESTRAINT_ABOVE',
                 'mock-up before production': 'MOCKUP_FIRST'}
        for q, expected in cases.items():
            self.assertEqual(vk.search(q)[0]['id'], expected, q)
        self.assertEqual(vk.search('   '), [])


class Checks(unittest.TestCase):
    def test_wet_fixing_external_blocked(self):
        f = vk.review_fixing_method('adhesive', 'EXTERNAL')
        self.assertEqual(codes(f), ['WET_FIXING_EXTERNAL'])
        self.assertEqual(f[0].severity, 'BLOCK')
        self.assertIn('youtube.com', f[0].sources[0])
        self.assertEqual(vk.review_fixing_method('adhesive', 'INTERNAL'), [])
        self.assertEqual(vk.review_fixing_method('U_CHANNEL'), [])

    def test_stone_edge(self):
        self.assertIn('GROOVE_BY_GRINDER', codes(vk.review_stone_edge('ANGLE GRINDER', adhesive='EPOXY')))
        f = vk.review_stone_edge('GROOVE CUTTER', embed_mm=5, anchor_leg_mm=30)
        self.assertEqual(codes(f), ['ANCHOR_EMBEDMENT_REVIEW', 'GROOVE_ADHESIVE_PENDING'])
        self.assertEqual(vk.review_stone_edge('GROOVE CUTTER', embed_mm=15, anchor_leg_mm=30, adhesive='EPOXY'), [])

    def test_every_stone_supported_and_restrained(self):
        fx = [dict(stone='S1', role='LOAD_BEARING', position='BELOW'), dict(stone='S1', role='RESTRAINT', position='ABOVE'),
              dict(stone='S2', role='RESTRAINT', position='ABOVE'), dict(stone='S3', role='LOAD_BEARING', position='BELOW')]
        f = vk.review_supports(fx)
        self.assertEqual([(x.code, x.target) for x in f], [('NO_SUPPORT_BELOW', 'S2'), ('NO_RESTRAINT_ABOVE', 'S3')])

    def test_pinned_stone(self):
        self.assertEqual(codes(vk.review_pinned_stone(25, True, True)), ['PINNED_STONE_THIN', 'PIN_HOLES_BEFORE_SURVEY'])
        self.assertEqual(vk.review_pinned_stone(30, True), [])
        self.assertEqual(vk.review_pinned_stone(20, False), [])

    def test_rail_system(self):
        f = vk.review_rail_system(bracket_spacing_mm=1500, rail_length_mm=7000, rail_end_gap_mm=5,
                                  galvanising='cold galvanised', hook_thickness_mm=6)
        self.assertEqual(codes(f), ['BRACKET_SPACING_WIDE', 'RAIL_LENGTH_UNUSUAL', 'RAIL_END_GAP', 'COLD_GALVANISED', 'HOOK_THICKNESS'])
        self.assertTrue(all(x.severity == 'WARN' for x in f))       # site practice flags, never design
        self.assertEqual(vk.review_rail_system(1200, 3000, 15, 'HOT-DIP', 3), [])

    def test_paving(self):
        f = vk.review_paving(sub_base_mm=80, compaction_layer_mm=100, joint_mm=5, bed='DABS', primer_on='EDGES', falls_shown=False)
        self.assertEqual(codes(f), ['SUB_BASE_THIN', 'COMPACTION_LAYER_THICK', 'PAVING_JOINT', 'PAVING_DAB_BED', 'PRIMER_POSITION', 'FALLS_NOT_SHOWN'])
        self.assertEqual(vk.review_paving(150, 60, 12, 'FULL', 'BACK', True), [])

    def test_sequence(self):
        good = [s['step'] for s in vk.installation_sequence()]
        self.assertEqual(good[:2], ['CLOSE_GAPS_AND_PLASTER', 'WATERPROOFING'])
        self.assertNotIn('INSULATION_IF_SPECIFIED', good)
        self.assertIn('INSULATION_IF_SPECIFIED', [s['step'] for s in vk.installation_sequence(insulation=True)])
        self.assertEqual(vk.check_sequence(good), [])
        bad = ['CLOSE_GAPS_AND_PLASTER', 'ANCHORS_AND_FRAME', 'WATERPROOFING', 'COURSES_UPWARD']
        f = vk.check_sequence(bad)
        self.assertEqual(f[0].code, 'SEQUENCE_ORDER')
        self.assertIn('WATERPROOFING must come before ANCHORS_AND_FRAME', f[0].message_en)
        self.assertIn('MOCK_UP_APPROVED', [x.target for x in f if x.code == 'SEQUENCE_STEP_MISSING'])

    def test_inspection_form(self):
        form = vk.inspection_form('WA')
        self.assertEqual(len(form), 6)
        self.assertTrue(all(r['result'] is None and r['check_ar'] and r['sources'] for r in form))


class SteelFrame(unittest.TestCase):
    def test_takeoff_no_framing_in_openings(self):
        # 3000 x 2300 wall, one 1000 x 1000 window at (1000, 600); verticals @1000, module 575 from 0
        r = vk.steel_frame_takeoff(3000, 2300, [(1000, 600, 1000, 1000)], 1000, 575, 0, 7.13, 3.77)
        xs = sorted({v['x'] for v in r['verticals']})
        self.assertEqual(xs, [0, 1000, 2000, 3000])
        for v in r['verticals']:
            self.assertFalse(1000 < v['x'] < 2000 and v['y0'] < 1600 and v['y1'] > 600)
        for h in r['horizontals']:
            self.assertFalse(600 < h['y'] < 1600 and h['x0'] < 2000 and h['x1'] > 1000)
        ys = sorted({h['y'] for h in r['horizontals']})
        self.assertEqual(ys, [0, 575, 1150, 1725, 2300])
        # verticals: 4 x 2.3 m (the jamb lines at 1000/2000 run along the edges, not through)
        self.assertAlmostEqual(r['vertical_length_m'], 9.2)
        # horizontals: 0, 575, 1725, 2300 full (4 x 3 m) + 1150 cut by window (2 m)
        self.assertAlmostEqual(r['horizontal_length_m'], 14.0)
        self.assertAlmostEqual(r['steel_kg'], round(9.2 * 7.13 + 14 * 3.77, 2))
        self.assertAlmostEqual(r['stone_face_m2'], 5.9)
        self.assertEqual(r['method'], 'PIECE_BY_PIECE')

    def test_continuous_vs_piecewise(self):
        a = vk.steel_frame_takeoff(3000, 1150, [], 1000, 575, 0, 1, 1, piecewise=True)
        b = vk.steel_frame_takeoff(3000, 1150, [], 1000, 575, 0, 1, 1, piecewise=False)
        self.assertEqual(a['horizontal_length_m'], b['horizontal_length_m'])
        self.assertGreater(a['pieces'], b['pieces'])

    def test_refuses_guessed_inputs(self):
        with self.assertRaises(ValueError):
            vk.steel_frame_takeoff(3000, 2300, [], 1000, 0, 0, 7.13, 3.77)
        with self.assertRaises(ValueError):
            vk.steel_frame_takeoff(3000, 2300, [(2500, 0, 1000, 500)], 1000, 575, 0, 7.13, 3.77)

    def test_member_offset(self):
        self.assertEqual(vk.member_insertion_offset(80, 25, 10),
                         dict(centre_line_from_wall_mm=40, stone_back_from_wall_mm=90, stone_face_from_wall_mm=115))


class ProjectReview(unittest.TestCase):
    def test_generate_carries_cited_review(self):
        raw = corner_fixture(insulation=50)
        r = generate(raw, lookup(raw), tempfile.mkdtemp())
        e = r['engineer_review']
        found = codes(e['findings'])
        self.assertIn('STARTER_SUPPORT_DETAIL_MISSING', found)    # corner fixture has no base data
        self.assertIn('ROCKWOOL_SPECIFIED', found)
        self.assertIn('PINNED_STONE_THIN', found)                 # U-channel uses stone pins, stone 25 mm
        self.assertIn('DESIGN_LOADS_PENDING', found)
        self.assertFalse(e['blocked'])
        self.assertNotIn('ENGINEER_REVIEW_BLOCK', r['blockers'])
        self.assertTrue(all(f['sources'] and f['message_ar'] for f in e['findings']))
        self.assertIn('INSULATION_IF_SPECIFIED', [s['step'] for s in e['installation_sequence']])

    def test_base_data_clears_starter_warning(self):
        raw = base_fixture()
        e = vk.review(raw)
        wa = [f for f in e['findings'] if f['target'] == 'WA']
        self.assertNotIn('STARTER_SUPPORT_DETAIL_MISSING', codes(wa))
        self.assertIn('FIRST_COURSE_MORTAR_NOT_STATED', codes(wa))

    def test_optional_project_sections(self):
        raw = base_fixture()
        raw['walls'][0]['stone_edge'] = dict(cut_tool='angle grinder')
        raw['walls'][0]['fixings'] = [dict(stone='P1', role='RESTRAINT', position='ABOVE')]
        raw['paving'] = dict(bed='DABS')
        raw['method_statement'] = ['ANCHORS_AND_FRAME', 'WATERPROOFING']
        e = vk.review(raw)
        self.assertTrue(e['blocked'])
        for c in ('GROOVE_BY_GRINDER', 'NO_SUPPORT_BELOW', 'PAVING_DAB_BED', 'SEQUENCE_ORDER'):
            self.assertIn(c, codes(e['findings']))


if __name__ == '__main__':
    unittest.main()
