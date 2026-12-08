"""Shop-drawing quality of the opening sections (jamb / head / sill / threshold).

Target: the client's reference sheet (Golden-Rock-Stone-AI-Preliminary-Details.pdf, page 8:
'SECTION: TYPICAL WINDOW SIDE DETAIL' etc.) -- filled stone, hatched substrate, insulation,
U-channel with spring nut, frame by others, sealant, labelled leaders, a title bubble.
Written before draw_section was rebuilt; each was seen failing first.
"""
import copy
import tempfile
import unittest

import ezdxf

from guarded_draftsman import generate
from test_merge_guard import lookup
from test_project_details import detailed_fixture


def _generate(raw):
    out = tempfile.mkdtemp()
    r = generate(raw, lookup(raw), out)
    return r, ezdxf.readfile(r['dxf'])


def _texts(block):
    return [e.dxf.text for e in block.query('TEXT')] + [e.text for e in block.query('MTEXT')]


class SectionGraphics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.doc = _generate(detailed_fixture())
        cls.details = cls.r['detail_package']['details']

    def blocks(self, side):
        return [self.doc.blocks[d['id']] for d in self.details if d['side'] == side]

    def test_filled_stone_and_hatched_substrate(self):
        for d in self.details:
            b = self.doc.blocks[d['id']]
            layers = {h.dxf.layer for h in b.query('HATCH')}
            self.assertIn('GR-SECTION-STONE', layers, d['side'])
            self.assertIn('GR-SECTION-SUBSTRATE', layers, d['side'])
            sub = [h for h in b.query('HATCH') if h.dxf.layer == 'GR-SECTION-SUBSTRATE'][0]
            self.assertEqual(sub.dxf.pattern_name, 'ANSI31')

    def test_labels_with_leaders(self):
        for d in self.details:
            texts = ' | '.join(_texts(self.doc.blocks[d['id']]))
            for label in ('STONE CLADDING 25 MM', 'U-CHANNEL 41 x 41 x 2.5', 'SPRING NUT', 'SUBSTRATE',
                          'FRAME BY OTHERS', 'SEALANT: PROJECT SPEC REQUIRED', 'WATERPROOFING: PROJECT SPEC REQUIRED'):
                self.assertIn(label, texts, (d['side'], label))
            leaders = [e for e in self.doc.blocks[d['id']].query('LWPOLYLINE') if e.dxf.layer == 'GR-SECTION-LEADER']
            self.assertGreaterEqual(len(leaders), 7, d['side'])

    def test_title_bubble_names_the_section(self):
        expected = {'JAMB_LEFT': 'SECTION: TYPICAL DOOR JAMB DETAIL (LEFT)', 'HEAD': 'SECTION: TYPICAL DOOR HEAD DETAIL',
                    'THRESHOLD': 'SECTION: TYPICAL DOOR THRESHOLD DETAIL', 'SILL': 'SECTION: TYPICAL WINDOW SILL DETAIL'}
        for side, title in expected.items():
            b = self.blocks(side)[0]
            self.assertIn(title, _texts(b))
            self.assertTrue(b.query('CIRCLE[layer=="GR-SECTION-TITLE"]'))

    def test_existing_dimensions_still_drawn(self):
        for d in self.details:
            self.assertGreater(len(self.doc.blocks[d['id']].query('DIMENSION')), 3)

    def test_no_rockwool_unless_confirmed(self):
        for d in self.details:
            self.assertFalse(self.doc.blocks[d['id']].query('*[layer=="GR-SECTION-INSULATION"]'))

    def test_rockwool_drawn_from_confirmed_thickness(self):
        raw = detailed_fixture()
        for w in raw['walls']:
            w['installation']['insulation_mm'] = dict(value=50, unit='mm', verified=True, source='SYNTHETIC ROCKWOOL TEST')
        r, doc = _generate(raw)
        d = r['detail_package']['details'][0]
        b = doc.blocks[d['id']]
        self.assertTrue(b.query('HATCH[layer=="GR-SECTION-INSULATION"]'))
        self.assertIn('ROCKWOOL 50 MM', ' | '.join(_texts(b)))
        self.assertEqual(d['sources']['installation.insulation_mm'], 'SYNTHETIC ROCKWOOL TEST')

    def test_rockwool_that_does_not_fit_the_cavity_is_held(self):
        raw = detailed_fixture()
        for w in raw['walls']:
            w['installation']['insulation_mm'] = dict(value=90, unit='mm', verified=True, source='TOO THICK')
        r, _ = _generate(raw)
        self.assertTrue(all('INSULATION_CAVITY_CONFLICT' in d['missing'] for d in r['detail_package']['details']))

    def test_dxf_audit_clean(self):
        self.assertEqual(len(self.doc.audit().errors), 0)


if __name__ == '__main__':
    unittest.main()


class SheetLegibility(unittest.TestCase):
    """Seen in the user's real AutoCAD 2022: on DT-001 the detail labels plotted at ~0.5 mm,
    unreadable. On an A3 sheet at 1:1 every label must plot >= 1.8 mm, the title >= 2.5 mm."""
    @classmethod
    def setUpClass(cls):
        cls.r, cls.doc = _generate(detailed_fixture())

    def printed_heights(self):
        out = []
        for lay in self.doc.layouts:
            if not lay.name.startswith('DT-'):
                continue
            for ref in lay.query('INSERT'):
                s = ref.dxf.xscale
                for e in self.doc.blocks[ref.dxf.name].query('TEXT'):
                    out.append((e.dxf.layer, e.dxf.height * s, e.dxf.text))
        return out

    def test_labels_readable_when_plotted(self):
        h = self.printed_heights()
        self.assertTrue(h)
        for layer, size, text in h:
            if layer == 'GR-SECTION-LABEL':
                self.assertGreaterEqual(size, 1.8, text)

    def test_title_readable_when_plotted(self):
        titles = [size for layer, size, text in self.printed_heights()
                  if layer == 'GR-SECTION-TITLE' and text.startswith('SECTION:')]
        self.assertTrue(titles)
        self.assertGreaterEqual(min(titles), 2.5)

    def test_each_detail_inside_its_frame(self):
        from ezdxf import bbox
        for lay in self.doc.layouts:
            if not lay.name.startswith('DT-'):
                continue
            for ref in lay.query('INSERT'):
                ext = bbox.extents([ref])
                # AutoCAD puts the layout origin on the printable-area corner: A3 - 10 mm margins
                self.assertGreaterEqual(ext.extmin.x, 0); self.assertLessEqual(ext.extmax.x, 400)
                self.assertGreaterEqual(ext.extmin.y, 0); self.assertLessEqual(ext.extmax.y, 277)

    def test_sheet_frames_inside_printable_area(self):
        from ezdxf import bbox
        for lay in self.doc.layouts:
            if lay.name.startswith('DT-'):
                ext = bbox.extents(e for e in lay if e.dxftype() != 'VIEWPORT')
                self.assertGreaterEqual(ext.extmin.x, -0.01, lay.name); self.assertLessEqual(ext.extmax.x, 400.01, lay.name)
                self.assertGreaterEqual(ext.extmin.y, -0.01, lay.name); self.assertLessEqual(ext.extmax.y, 277.01, lay.name)
