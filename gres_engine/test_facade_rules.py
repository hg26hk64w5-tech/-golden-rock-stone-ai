"""Site and design knowledge from the reference videos, turned into checks the drawings use.

Each rule cites its video and time so a reviewer can check it. Rules never add a dimension to a
drawing: they raise source-cited warnings, compute panel weights only from a verified density,
and write the general-notes / inspection sheet (GN-01). Written first; each test seen failing.
"""
import tempfile
import unittest

import ezdxf

from facade_rules import RULES, SOURCES, review
from guarded_draftsman import generate
from test_crown_detail import crown_fixture
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def density(v=2700, unit='kg/m3', verified=True):
    return dict(value=v, unit=unit, verified=verified, source='SYNTHETIC DENSITY TEST ONLY')


def run(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def codes(r):
    return {w['code'] for w in r['facade_review']['warnings']}


class RuleCatalogue(unittest.TestCase):
    def test_every_rule_cites_a_known_source_and_time(self):
        self.assertGreaterEqual(len(RULES), 10)
        for rule in RULES:
            self.assertIn(rule.source, SOURCES, rule.id)
            self.assertTrue(rule.at.strip(), rule.id)
            self.assertTrue(all(32 <= ord(c) <= 126 for c in rule.text), rule.id)  # CAD-safe English


class Warnings(unittest.TestCase):
    def test_wall_without_base_or_crown_is_flagged(self):
        r, _ = run(detailed_fixture())
        self.assertIn('WALL_BASE_DETAIL_MISSING', codes(r))
        self.assertIn('TOP_CLOSURE_DETAIL_MISSING', codes(r))
        walls = {w['wall_id'] for w in r['facade_review']['warnings'] if w['code'] == 'TOP_CLOSURE_DETAIL_MISSING'}
        self.assertEqual(len(walls), 4)
        r, _ = run(crown_fixture())
        walls = {w['wall_id'] for w in r['facade_review']['warnings'] if w['code'] == 'TOP_CLOSURE_DETAIL_MISSING'}
        self.assertEqual(len(walls), 3)                       # wall A now has its crown

    def test_thin_stone_and_wide_panel(self):
        raw = detailed_fixture()
        for w in raw['walls']:
            w['stone_thickness_mm'] = 20
        r, _ = run(raw)
        self.assertIn('STONE_THINNER_THAN_25MM', codes(r))
        self.assertIn('PANEL_WIDTH_OVER_800MM', codes(r))     # fixture prefers 1050 wide panels

    def test_warnings_never_block_or_change_geometry(self):
        r, _ = run(detailed_fixture())
        self.assertNotIn('SECTION_DETAILS_PENDING', r['blockers'])
        self.assertEqual(r['detail_package']['ready_detail_count'], 16)
        for w in r['facade_review']['warnings']:
            self.assertIn(w['source'], SOURCES)


class Weights(unittest.TestCase):
    def test_weight_from_verified_density(self):
        raw = detailed_fixture()
        for w in raw['walls']:
            w['stone_density_kg_m3'] = density()
        r, doc = run(raw)
        p = r['detail_package']
        row = p['panels'][0]
        self.assertAlmostEqual(row['weight_kg'], row['area_m2'] * 0.025 * 2700, places=6)
        self.assertAlmostEqual(p['stone_types'][0]['panel_weight_kg'], p['stone_types'][0]['area_m2'] / p['stone_types'][0]['quantity'] * 0.025 * 2700, places=6)
        self.assertAlmostEqual(r['facade_review']['total_weight_kg'], sum(x['weight_kg'] for x in p['panels']), places=6)
        self.assertNotIn('stone_density_kg_m3', r['facade_review']['missing'])
        sn = [t.dxf.text for t in doc.layouts.get('SN-01').query('TEXT')]
        self.assertIn('WT kg', sn)

    def test_no_density_no_weight(self):
        r, _ = run(detailed_fixture())
        self.assertNotIn('weight_kg', r['detail_package']['panels'][0])
        self.assertIsNone(r['facade_review']['total_weight_kg'])
        self.assertIn('stone_density_kg_m3', r['facade_review']['missing'])

    def test_unverified_or_wrong_unit_density_ignored(self):
        for bad in (density(verified=False), density(unit='g/cm3'), density(v=-1)):
            raw = detailed_fixture()
            for w in raw['walls']:
                w['stone_density_kg_m3'] = bad
            r, _ = run(raw)
            self.assertNotIn('weight_kg', r['detail_package']['panels'][0])

    def test_unit_review_function(self):
        out = review({'walls': []}, {'details': [], 'panels': [], 'stone_types': []})
        self.assertEqual(out['warnings'], [])
        self.assertTrue(out['notes'])


class GeneralNotesSheet(unittest.TestCase):
    def test_gn_sheet_lists_notes_inspection_and_sources(self):
        r, doc = run(detailed_fixture())
        self.assertIn('GN-01', [l.name for l in doc.layouts])
        texts = ' '.join(t.dxf.text for t in doc.layouts.get('GN-01').query('TEXT MTEXT')
                         if t.dxftype() == 'TEXT') + ' '.join(t.text for t in doc.layouts.get('GN-01').query('MTEXT'))
        for needle in ('GENERAL NOTES', 'MOCK-UP', 'WATERPROOFING', 'BOTTOM COURSE FIRST',
                       'INSPECTION', 'ANGLE GRINDER', 'SOURCES', 'youtube.com'):
            self.assertIn(needle, texts)
        self.assertEqual(len(doc.audit().errors), 0)


if __name__ == '__main__':
    unittest.main()
