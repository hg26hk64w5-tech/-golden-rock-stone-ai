"""Two decisions of Dec 12, 2026 (owner's answers to the PR #18 review):
1. Title block company (LEGAL_OWNER): the project's own when it names one, otherwise GOLDEN ROCK
   MARBLE (it printed '-' because the web app never sends an owner).
2. Dimension unit: cm only for drawing style DQ (the DQ client's practice); mm for every other
   project. The unit note and the written dimension values always agree.
Seen failing first on the branch before the fix."""
import copy
import tempfile
import unittest

import ezdxf

import drafting_standards as ds
from guarded_draftsman import generate
from project_profiles import apply_profile, load_profile
from test_base_detail import base_fixture
from test_merge_guard import lookup

SAMPLE = load_profile('SAMPLE_DQ')


def build(raw):
    r = generate(raw, lookup(raw), tempfile.mkdtemp())
    return r, ezdxf.readfile(r['dxf'])


def texts(lay):
    return [t.dxf.text for t in lay.query('TEXT')]


class UnitRules(unittest.TestCase):
    def test_general_rules_are_mm(self):
        d = ds.load()['dimensioning']
        self.assertEqual((d['units'], d['display_factor_from_mm']), ('MM', 1))
        self.assertIn('MILLIMETRES', d['unit_note'])
        self.assertIn('MILLIMETRES', ds.general_notes()[0])
        self.assertEqual(ds.fmt_length(4200), '4200')

    def test_dq_rules_are_cm(self):
        s = ds.load(style='DQ')
        self.assertEqual((s['dimensioning']['units'], s['dimensioning']['display_factor_from_mm']), ('CM', 0.1))
        self.assertIn(' CM ', f" {s['dimensioning']['unit_note']} ")
        self.assertIn('CENTIMETRES', ds.general_notes(s)[0])
        self.assertEqual(ds.fmt_length(4200, s), '420')

    def test_style_block_sets_the_rules_and_resets(self):
        with ds.drawing_style('DQ'):
            self.assertEqual(ds.fmt_length(25), '2.5')
            with ds.drawing_style(None):
                self.assertEqual(ds.fmt_length(25), '25')
            self.assertEqual(ds.load()['dimensioning']['units'], 'CM')
        self.assertEqual(ds.load()['dimensioning']['units'], 'MM')

    def test_unknown_style_keeps_the_general_rules(self):
        self.assertIs(ds.load(style='NO_SUCH_STYLE'), ds.load(style=None))

    def test_unit_note_and_factor_must_agree(self):
        s = copy.deepcopy(ds.load(style=None))
        self.assertEqual(ds.validate_standards(s), [])
        s['styles']['DQ']['dimensioning']['display_factor_from_mm'] = 1     # cm note, mm values
        self.assertTrue(any('dimension unit (DQ)' in e for e in ds.validate_standards(s)))
        s = copy.deepcopy(ds.load(style=None))
        s['dimensioning']['unit_note'] = 'ALL DIMENSIONS IN CM UNLESS NOTED; LEVELS IN M'
        self.assertTrue(any('dimension unit (general)' in e for e in ds.validate_standards(s)))


class OwnerRule(unittest.TestCase):
    def owner(self, info):
        return dict(ds.title_block_fields(info, 'SD-02', 'T', '1:50'))['LEGAL_OWNER']

    def test_no_company_named_prints_the_house_name(self):
        for info in ({}, dict(owner=None), dict(owner=''), dict(owner='  ')):
            self.assertEqual(self.owner(info), 'GOLDEN ROCK MARBLE', info)

    def test_named_company_is_kept(self):
        self.assertEqual(self.owner(dict(owner='SAMPLE CO')), 'SAMPLE CO')

    def test_other_unknown_fields_stay_dash(self):
        f = dict(ds.title_block_fields({}, 'SD-02', 'T', '1:50'))
        for k in ('PROJECT', 'LOCATION', 'CLIENT', 'PROJECT_NO', 'CHECKED_BY', 'APPROVED_BY'):
            self.assertEqual(f[k], '-', k)


class GeneralProject(unittest.TestCase):
    """The web app's payload: no owner, no drawing style."""
    @classmethod
    def setUpClass(cls):
        raw = base_fixture()
        assert 'owner' not in raw and 'drawing_style' not in raw
        cls.r, cls.doc = build(raw)

    def test_company_cell(self):
        for lay in self.doc.layouts:
            if lay.name.startswith(('SD-', 'DT-', 'SN-', 'GN-')):
                self.assertIn('GOLDEN ROCK MARBLE', texts(lay), lay.name)

    def test_unit_note_and_dimensions_in_mm(self):
        sd = texts(self.doc.layouts.get('SD-02'))
        self.assertTrue(any('ALL DIMENSIONS IN MILLIMETRES' in t for t in sd))
        self.assertFalse(any('IN CM' in t or 'CENTIMETRES' in t for t in sd))
        dims = [t.dxf.text for t in self.doc.layouts.get('SD-02').query('TEXT[layer=="GR-DIMS"]')]
        self.assertIn('4200', dims)       # wall A, 4200 mm
        self.assertNotIn('420', dims)

    def test_rules_reset_after_generate(self):
        self.assertEqual(ds.load()['dimensioning']['units'], 'MM')
        self.assertTrue(self.r['drafting_audit']['passed'], self.r['drafting_audit']['findings'])


class DQProject(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.doc = build(apply_profile(base_fixture(), SAMPLE))
        raw = apply_profile(base_fixture(), dict(SAMPLE, owner=None))
        cls.r2, cls.doc2 = build(raw)

    def test_dq_keeps_its_own_company(self):
        joined = ' '.join(texts(self.doc.layouts.get('PL-01')))
        self.assertIn('SAMPLE CO', joined)
        self.assertNotIn('GOLDEN ROCK MARBLE', joined)

    def test_dq_without_company_prints_the_house_name(self):
        self.assertIn('GOLDEN ROCK MARBLE', ' '.join(texts(self.doc2.layouts.get('PL-01'))))

    def test_company_name_stays_inside_its_cell(self):
        # GOLDEN ROCK MARBLE wraps to three lines at the largest height and printed over the
        # strip's top edge; it now drops to the next height that fits the cell
        import house_style_dq
        st = house_style_dq.load_style()['strip']
        for doc in (self.doc, self.doc2):
            x0, x1 = st['cells']['company']
            for t in doc.layouts.get('PL-01').query('TEXT'):
                p = t.dxf.align_point if t.dxf.halign or t.dxf.valign else t.dxf.insert
                if x0 < p.x < x1 and t.dxf.height > 2:
                    self.assertLessEqual(p.y + t.dxf.height / 2, st['y1'], t.dxf.text)
                    self.assertGreaterEqual(p.y - t.dxf.height / 2, st['y0'], t.dxf.text)

    def test_dq_notes_and_dimensions_in_cm(self):
        notes = ' '.join(texts(self.doc.layouts.get('NT-01')))
        self.assertIn('CENTIMETRES', notes)
        self.assertNotIn('MILLIMETRES UNLESS', notes)
        lay = self.doc.layouts.get('PL-01')
        dims = [float(t.dxf.text) for t in lay.query('TEXT[layer=="GR-DIMS"]') if round(t.dxf.rotation) % 360 == 0]
        self.assertIn(420.0, dims)        # wall A, 4200 mm, written in cm
        self.assertTrue(self.r['drafting_audit']['passed'], self.r['drafting_audit']['findings'])


if __name__ == '__main__':
    unittest.main()
