"""The five-stage drafting chain: intake, draftsman, visual check, engineering check, release control.

Each stage reports PASS, RETURNED (with who must fix it) or HOLD (waiting on the site or the
engineer of record); a later stage never edits an earlier stage's work. Every generate() result
carries the chain, including results that stop early.
"""
import unittest

from drafting_chain import STAGES, build_chain
from test_project_details import detailed_fixture
from test_typical_sections import run, typical_fixture


def stage(r, name):
    return next(s for s in r['chain']['stages'] if s['stage'] == name)


def codes(s):
    return {f['code'] for f in s['findings']}


class Chain(unittest.TestCase):
    def test_every_result_carries_five_stages_in_order(self):
        r, _ = run(detailed_fixture())
        self.assertEqual([s['stage'] for s in r['chain']['stages']], list(STAGES))
        self.assertEqual(len(STAGES), 5)
        for s in r['chain']['stages']:
            self.assertIn(s['status'], ('PASS', 'RETURNED', 'HOLD', 'NOT_REACHED'))
            self.assertTrue(s['title_ar'] and s['title_en'])
            for f in s['findings']:
                self.assertIn(f['return_to'], ('PROJECT_TEAM', 'SITE_SURVEY', 'DRAFTSMAN', 'ENGINEER_OF_RECORD', 'OPERATOR'))
        self.assertFalse(r['chain']['release_ready'])

    def test_missing_data_goes_back_to_the_project_team(self):
        raw = typical_fixture()
        del raw['walls'][0]['typical_sections']['horizontal_joint_mm']
        r, _ = run(raw)
        s = stage(r, 'INTAKE')
        self.assertEqual(s['status'], 'RETURNED')
        f = next(f for f in s['findings'] if f['code'] == 'DATA_MISSING' and 'typical_sections.horizontal_joint_mm' in f['message'])
        self.assertEqual(f['return_to'], 'PROJECT_TEAM')
        self.assertEqual(r['chain']['current_stage'], 'INTAKE')

    def test_survey_is_a_hold_not_a_return(self):
        r, _ = run(typical_fixture())
        s = stage(r, 'INTAKE')
        survey = [f for f in s['findings'] if f['code'] == 'SITE_SURVEY_OPEN']
        self.assertEqual(len(survey), 1)
        self.assertEqual(survey[0]['return_to'], 'SITE_SURVEY')

    def test_draftsman_gap_and_visual_check(self):
        from test_bracket_sections import bracket_fixture
        r, _ = run(bracket_fixture('OMEGA'))
        s = stage(r, 'DRAFTSMAN')
        self.assertEqual(s['status'], 'RETURNED')
        self.assertIn('SYSTEM_DETAIL_NOT_IMPLEMENTED', codes(s))
        self.assertTrue(all(f['return_to'] == 'DRAFTSMAN' for f in s['findings']))
        r, _ = run(detailed_fixture())
        self.assertEqual(stage(r, 'DRAFTSMAN')['status'], 'PASS')
        self.assertEqual(stage(r, 'VISUAL_CHECK')['status'], 'PASS')

    def test_engineering_warnings_and_holds(self):
        r, _ = run(typical_fixture())
        s = stage(r, 'ENGINEERING_CHECK')
        self.assertIn(s['status'], ('RETURNED', 'HOLD'))
        holds = [f for f in s['findings'] if f['return_to'] == 'ENGINEER_OF_RECORD']
        self.assertTrue(any(f['code'] == 'STRUCTURAL_REVIEW_PENDING' for f in holds))
        self.assertTrue(any(f['code'] == 'C-WEIGHT' or 'density' in f['message'] for f in s['findings']))

    def test_release_control_checks_the_package_and_blocks(self):
        r, _ = run(detailed_fixture())
        s = stage(r, 'RELEASE_CONTROL')
        self.assertNotIn('PACKAGE_INCONSISTENT', codes(s))
        self.assertEqual(s['status'], 'HOLD')
        self.assertIn('AUTOCAD_ACCEPTANCE_PENDING', codes(s))
        # a detail pointing at a sheet that is not in the file is the draftsman's to fix
        r['detail_package']['details'][0]['sheet'] = 'DT-999'
        c = build_chain(r)
        s = next(x for x in c['stages'] if x['stage'] == 'RELEASE_CONTROL')
        self.assertEqual(s['status'], 'RETURNED')
        self.assertIn('PACKAGE_INCONSISTENT', codes(s))

    def test_early_stop_leaves_later_stages_not_reached(self):
        c = build_chain({'status': 'RFI_REQUIRED', 'questions': ['Confirm wall A width']})
        self.assertEqual([s['status'] for s in c['stages']], ['RETURNED'] + ['NOT_REACHED'] * 4)
        self.assertEqual(c['stages'][0]['findings'][0]['message'], 'Confirm wall A width')
        c = build_chain({'status': 'QA_FAILED', 'audit_errors': 2})
        self.assertEqual([s['status'] for s in c['stages']][:3], ['PASS', 'RETURNED', 'NOT_REACHED'])
        self.assertEqual(c['current_stage'], 'DRAFTSMAN')

    def test_arabic_next_action(self):
        c = build_chain({'status': 'RFI_REQUIRED', 'questions': ['x']}, language='ar')
        self.assertIn('فريق المشروع', c['next_action'])
        with self.assertRaises(ValueError):
            build_chain({'status': 'RFI_REQUIRED', 'questions': []}, language='fr')

    def test_operator_facade_attaches_chain_on_rejection(self):
        from operator_messages import run_for_operator
        r = run_for_operator({'id': 'X'}, lambda *a: None, '/tmp/none', 'ar')
        self.assertEqual(r['status'], 'INPUT_REJECTED')
        self.assertEqual(r['chain']['stages'][0]['status'], 'RETURNED')


if __name__ == '__main__':
    unittest.main()
