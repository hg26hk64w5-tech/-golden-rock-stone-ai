"""RFI register built from the review checks (rfi_register.py)."""
import os
import tempfile
import unittest

from parts_schedule import schedule
from rfi_register import build_items, draw


def part(name, status='UNVERIFIED_REFERENCE', stated=1.0, drawn=1.0, panels=None):
    return dict(part=name, sheet='1-8', status=status, stated_area_m2=stated, drawn_area_m2=drawn,
                difference_pct=round((drawn - stated) / stated * 100, 2), source='ref.dxf sheet 1-8',
                panels=panels or [dict(id=f'{name}-1', bbox_mm=[0, 0, 1000, 500])])


class Register(unittest.TestCase):
    def test_items_come_from_the_checks(self):
        parts = [part('PART 4', 'RFI_REQUIRED', 37.8, 33.9), part('PART 1', panels=[dict(id='a', bbox_mm=[0, 0, 960, 2350])])]
        fixing = [dict(part='PART 1', sheet='1-12', panels=[dict(id='p', bbox_mm=[0, 0, 1035, 500])],
                       channels_mm=[[180, -100, 220, 600], [815, -100, 855, 600]])]
        items = build_items(parts, fixing, schedule(parts))
        subjects = [i['subject'] for i in items]
        self.assertIn('PART 4 - area', subjects)
        self.assertIn('Stones over 70 cm high', subjects)
        self.assertIn('Brackets / anchors to the wall', subjects)
        self.assertNotIn('U-channel positions', subjects)     # 200 / 835 = the rule: no question
        self.assertTrue(all(i['no'].startswith('RFI-') and i['evidence'] and i['impact'] for i in items))
        self.assertIn('33.90', next(i for i in items if i['subject'] == 'PART 4 - area')['question'])

    def test_channel_difference_is_asked(self):
        fixing = [dict(part='PART 1', sheet='1-12', panels=[dict(id='p', bbox_mm=[0, 0, 1035, 500])],
                       channels_mm=[[480, -100, 520, 600]])]
        items = build_items([], fixing, schedule([]))
        q = next(i for i in items if i['subject'] == 'U-channel positions')
        self.assertIn('0/1 channels agree', q['question'])

    def test_drawn_and_exported(self):
        out = tempfile.mkdtemp()
        items = build_items([part('PART 4', 'RFI_REQUIRED', 37.8, 33.9)], [], schedule([]))
        r = draw(items, dict(owner='SAMPLE CO', project='T', project_no='DQ-1', status='S0'), os.path.join(out, 'r.dxf'), os.path.join(out, 'r.pdf'))
        self.assertTrue(r['drafting_audit']['passed'], r['drafting_audit']['findings'])
        self.assertTrue(os.path.getsize(r['pdf']) > 1000)


if __name__ == '__main__':
    unittest.main()
