"""SD title block: the general notes sit inside the GENERAL NOTES cell, under their heading. They
used to start at a fixed height, so notes 1-3 landed in the KEY PLAN cell and note 4 printed over
the GENERAL NOTES heading. Seen failing first."""
import tempfile
import unittest

import ezdxf

from consultant_visual_engine_v280 import TB_X
from guarded_draftsman import generate
from test_base_detail import base_fixture
from test_merge_guard import lookup


class GeneralNotesInTheirCell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = base_fixture()
        r = generate(raw, lookup(raw), tempfile.mkdtemp())
        cls.doc = ezdxf.readfile(r['dxf'])
        cls.sheets = [l for l in cls.doc.layouts if l.name.startswith('SD-')]

    def notes(self, lay):
        return [n for n in lay.query('TEXT[layer=="GR-NOTE"]') if n.dxf.insert.x >= TB_X]   # title column only

    def heading(self, lay, label):
        return next(t for t in lay.query('TEXT[layer=="GR-TEXT"]') if t.dxf.text == label)

    def test_notes_between_their_heading_and_the_next_cell(self):
        self.assertTrue(self.sheets)
        for lay in self.sheets:
            top = self.heading(lay, 'GENERAL NOTES').dxf.insert.y
            bottom = self.heading(lay, 'REVISION / STATUS').dxf.insert.y
            notes = self.notes(lay)
            self.assertGreaterEqual(len(notes), 5, lay.name)   # the five standard notes, more may follow
            for n in notes:
                y = n.dxf.insert.y
                # below the heading by more than the heading's own height, above the next cell
                self.assertLess(y, top - 2.7 - 1, (lay.name, n.dxf.text))
                self.assertGreater(y, bottom + 12, (lay.name, n.dxf.text))

    def test_key_plan_cell_has_no_notes(self):
        for lay in self.sheets:
            key = self.heading(lay, 'KEY PLAN').dxf.insert.y
            gen = self.heading(lay, 'GENERAL NOTES').dxf.insert.y
            self.assertFalse([n.dxf.text for n in self.notes(lay) if gen < n.dxf.insert.y < key + 7],
                             lay.name)


if __name__ == '__main__':
    unittest.main()
