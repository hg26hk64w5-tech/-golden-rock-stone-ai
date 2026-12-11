"""Installation sequence and QR stone labels (install_labels.py). Synthetic walls only."""
import copy
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

import testing_support
from cladding import PlanRequest, plan
from install_labels import (LabelOptions, SequenceRule, install_sequence, labels_pdf, qr_drawing, qr_payload,
                            sequence_elevation_svg)
from stone_set import stones_from_plan
from test_fixing_holes import PLAN

COURSES_BL = {'order': 'courses', 'start_corner': 'bottom-left', 'alternate': False, 'source': 'Site method TS-01'}


def stones_for(plan_changes=None):
    p = copy.deepcopy(PLAN)
    p.update(plan_changes or {})
    request = PlanRequest(**p)
    return stones_from_plan(request, plan(request))


def order(rule):
    stones = stones_for()
    seq = install_sequence(stones, SequenceRule(**rule) if rule else None)
    return seq, stones


def pdf_text(data: bytes) -> str:
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / 'labels.pdf'
        path.write_bytes(data)
        return subprocess.run(['pdftotext', '-layout', str(path), '-'], capture_output=True, text=True,
                              check=True).stdout


class SequenceTests(unittest.TestCase):
    # The wall is 3 columns x 2 courses: P<course>-<column>, course 1 at the bottom, column 1 at the left.
    def test_no_rule_leaves_stones_unnumbered_with_an_rfi(self):
        seq, stones = order(None)
        self.assertEqual({s['sequence'] for s in stones}, {None})
        self.assertEqual([r['field'] for r in seq['rfis']], ['sequence.rule'])
        self.assertEqual(seq['walls'], {})

    def test_courses_from_bottom_left(self):
        seq, stones = order(COURSES_BL)
        self.assertEqual(seq['walls']['Zone 1'], ['P1-1', 'P1-2', 'P1-3', 'P2-1', 'P2-2', 'P2-3'])
        self.assertEqual(sorted(s['sequence'] for s in stones), [1, 2, 3, 4, 5, 6])
        self.assertEqual(seq['rfis'], [])

    def test_courses_from_bottom_right(self):
        seq, _ = order({**COURSES_BL, 'start_corner': 'bottom-right'})
        self.assertEqual(seq['walls']['Zone 1'], ['P1-3', 'P1-2', 'P1-1', 'P2-3', 'P2-2', 'P2-1'])

    def test_courses_snake(self):
        seq, _ = order({**COURSES_BL, 'alternate': True})
        self.assertEqual(seq['walls']['Zone 1'], ['P1-1', 'P1-2', 'P1-3', 'P2-3', 'P2-2', 'P2-1'])

    def test_columns_each_bottom_up(self):
        seq, _ = order({**COURSES_BL, 'order': 'columns'})
        self.assertEqual(seq['walls']['Zone 1'], ['P1-1', 'P2-1', 'P1-2', 'P2-2', 'P1-3', 'P2-3'])
        seq, _ = order({**COURSES_BL, 'order': 'columns', 'start_corner': 'bottom-right'})
        self.assertEqual(seq['walls']['Zone 1'], ['P1-3', 'P2-3', 'P1-2', 'P2-2', 'P1-1', 'P2-1'])

    def test_rule_must_be_stated_in_full(self):
        for missing in ('order', 'start_corner', 'alternate'):
            rule = {k: v for k, v in COURSES_BL.items() if k != missing}
            with self.assertRaises(ValidationError, msg=missing):
                SequenceRule(**rule)
        with self.assertRaises(ValidationError):
            SequenceRule(**{**COURSES_BL, 'start_corner': 'top-left'})


class LabelTests(unittest.TestCase):
    def test_qr_text_carries_the_stone_identity(self):
        _, stones = order(COURSES_BL)
        s = next(s for s in stones if s['panel_id'] == 'P2-1')
        self.assertEqual(qr_payload(s), 'GRS1;W=Zone 1;P=P2-1;M=ST-01;S=4;D=1000x600x30')
        _, stones = order(None)
        self.assertIn(';S=-;', qr_payload(stones[0]))

    def test_qr_drawing_encodes_that_text(self):
        d = qr_drawing('GRS1;W=A;P=P1-1;M=ST-01;S=1;D=1x2x3', 100)
        self.assertEqual(d.contents[0].value, 'GRS1;W=A;P=P1-1;M=ST-01;S=1;D=1x2x3')
        self.assertEqual(d.contents[0].barLevel, 'M')

    def test_one_page_per_stone_at_the_label_size(self):
        _, stones = order(COURSES_BL)
        data = labels_pdf(stones, LabelOptions(width_mm=100, height_mm=60))
        self.assertTrue(data.startswith(b'%PDF'))
        self.assertEqual(len(re.findall(rb'/Type /Page\b', data)), 6)
        box = re.search(rb'/MediaBox \[\s*0 0 ([\d.]+) ([\d.]+)', data)
        self.assertAlmostEqual(float(box.group(1)), 100 / 25.4 * 72, places=1)
        self.assertAlmostEqual(float(box.group(2)), 60 / 25.4 * 72, places=1)

    @unittest.skipUnless(shutil.which('pdftotext'), 'poppler pdftotext not installed')
    def test_label_text_in_install_order(self):
        _, stones = order({**COURSES_BL, 'start_corner': 'bottom-right'})
        pages = pdf_text(labels_pdf(stones, LabelOptions(project='Sample tower'))).split('\f')
        self.assertIn('ST-01', pages[0])
        self.assertIn('P1-3', pages[0])
        self.assertIn('#1 of 6', pages[0])
        self.assertIn('Zone 1', pages[0])
        self.assertIn('1000x600x30 mm', pages[0])
        self.assertIn('Sample tower', pages[0])
        self.assertIn('PRELIMINARY - NOT FOR FABRICATION', pages[0])
        self.assertIn('P2-1', pages[5])
        self.assertIn('#6 of 6', pages[5])

    @unittest.skipUnless(shutil.which('pdftotext'), 'poppler pdftotext not installed')
    def test_labels_without_a_rule_say_rfi(self):
        _, stones = order(None)
        text = pdf_text(labels_pdf(stones, LabelOptions()))
        self.assertEqual(text.count('RFI - no sequence'), 6)

    def test_text_the_label_font_cannot_print_is_refused(self):
        stones = stones_for({'zone': 'الواجهة الشمالية'})
        install_sequence(stones, SequenceRule(**COURSES_BL))
        with self.assertRaisesRegex(ValueError, 'wall_id'):
            labels_pdf(stones, LabelOptions())


class ElevationTests(unittest.TestCase):
    def test_numbers_and_rule_on_the_elevation(self):
        seq, stones = order(COURSES_BL)
        svg = sequence_elevation_svg(stones, seq)
        numbers = re.findall(r'fill="#0b4f9c">(\d+)</text>', svg)
        self.assertEqual(sorted(map(int, numbers)), [1, 2, 3, 4, 5, 6])
        self.assertIn('Install course by course, bottom up, starting bottom-left (source: Site method TS-01)', svg)
        self.assertIn('<polyline', svg)
        self.assertIn('PRELIMINARY', svg)

    def test_elevation_without_rule_shows_rfi(self):
        seq, stones = order(None)
        svg = sequence_elevation_svg(stones, seq)
        self.assertIn('RFI: installation sequence not stated', svg)
        self.assertNotIn('<polyline', svg)
        self.assertEqual(svg.count('ST-01 · P'), 6)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = testing_support.AuthEnv().__enter__()
        cls.client = testing_support.logged_in_client(cls.env)

    @classmethod
    def tearDownClass(cls):
        cls.env.__exit__(None, None, None)

    def test_api_needs_login(self):
        from fastapi.testclient import TestClient
        r = TestClient(self.env.main.app).post('/api/fabrication/labels.pdf', json={'plan': PLAN})
        self.assertEqual(r.status_code, 401)

    def test_sequence_svg_and_pdf(self):
        body = {'plan': PLAN, 'sequence': COURSES_BL, 'label': {'width_mm': 100, 'height_mm': 50}}
        r = self.client.post('/api/fabrication/install-sequence', json=body)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([s['sequence'] for s in sorted(r.json()['stones'], key=lambda s: s['panel_id'])],
                         [1, 2, 3, 4, 5, 6])
        r = self.client.post('/api/fabrication/install-sequence.svg', json=body)
        self.assertEqual(r.status_code, 200)
        self.assertIn('image/svg+xml', r.headers['content-type'])
        r = self.client.post('/api/fabrication/labels.pdf', json=body)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['content-type'], 'application/pdf')
        self.assertTrue(r.content.startswith(b'%PDF'))

    def test_no_rule_gives_rfi_and_bad_input_is_refused(self):
        r = self.client.post('/api/fabrication/install-sequence', json={'plan': PLAN})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['sequence']['rfis'][0]['field'], 'sequence.rule')
        r = self.client.post('/api/fabrication/install-sequence', json={'plan': PLAN, 'sequence': {**COURSES_BL, 'x': 1}})
        self.assertEqual(r.status_code, 422)
        r = self.client.post('/api/fabrication/labels.pdf', json={'plan': {**PLAN, 'zone': 'واجهة'}})
        self.assertEqual(r.status_code, 422)
        self.assertIn('Latin', r.text)


if __name__ == '__main__':
    unittest.main()
