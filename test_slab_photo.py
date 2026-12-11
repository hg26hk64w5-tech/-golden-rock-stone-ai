import io
import json
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
from pydantic import ValidationError
from shapely.geometry import Polygon, box

import slab_photo
import testing_support
from slab_photo import (PhotoError, SlabPhotoRequest, check_scale, facade_png, layout_png, load_photo,
                        slab_layout)
from test_fixing_holes import PLAN  # 3000 x 1200 wall, 3 x 2 stones of 1000 x 600

SLAB = {'width_mm': 3200, 'height_mm': 1800, 'kerf_mm': 4, 'edge_trim_mm': 20}
SIZE = (320, 180)  # 10 mm per pixel


def gradient(w=320, h=180) -> Image.Image:
    """Red grows to the right, green grows downward: each pixel's colour says where it is."""
    x = np.linspace(0, 255, w)[None, :].repeat(h, 0)
    y = np.linspace(0, 255, h)[:, None].repeat(w, 1)
    return Image.fromarray(np.stack([x, y, np.full_like(x, 60)], -1).astype(np.uint8))


def jpeg(img: Image.Image, **kw) -> bytes:
    buf = io.BytesIO()
    img.save(buf, 'JPEG', quality=95, **kw)
    return buf.getvalue()


def png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue()


def req(**kw) -> SlabPhotoRequest:
    body = {'slab': SLAB, 'plan': PLAN}
    body.update(kw)
    return SlabPhotoRequest(**body)


class PhotoTests(unittest.TestCase):
    def test_reads_jpeg_and_png(self):
        self.assertEqual(load_photo(jpeg(gradient())).size, SIZE)
        self.assertEqual(load_photo(png(gradient())).size, SIZE)

    def test_refuses_what_is_not_a_photo(self):
        with self.assertRaises(PhotoError) as e:
            load_photo(b'%PDF-1.4 not a picture')
        self.assertEqual(e.exception.status, 422)
        buf = io.BytesIO()
        gradient().save(buf, 'GIF')
        with self.assertRaisesRegex(PhotoError, 'JPEG or PNG'):
            load_photo(buf.getvalue())

    def test_size_and_pixel_limits(self):
        data = jpeg(gradient())
        with patch.object(slab_photo, 'MAX_PHOTO_BYTES', len(data) - 1):
            with self.assertRaises(PhotoError) as e:
                load_photo(data)
        self.assertEqual(e.exception.status, 413)
        with patch.object(slab_photo, 'MAX_PHOTO_PIXELS', 320 * 180 - 1):
            with self.assertRaisesRegex(PhotoError, 'MP') as e:
                load_photo(data)
        self.assertEqual(e.exception.status, 413)

    def test_phone_rotation_is_applied(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # stored sideways: viewers turn it 90 degrees
        self.assertEqual(load_photo(jpeg(gradient(180, 320), exif=exif)).size, SIZE)

    def test_photo_must_have_the_slab_shape(self):
        self.assertEqual(check_scale(SIZE, req().slab), (10.0, 10.0))
        with self.assertRaisesRegex(PhotoError, 'Crop the photo to the slab edges'):
            check_scale((320, 240), req().slab)


class LayoutTests(unittest.TestCase):
    CRACK_PX = [(150, 10), (175, 10), (175, 100), (150, 100)]  # x 1500-1750 mm, y 800-1700 mm

    def check_geometry(self, result, defects):
        usable = box(20, 20, 3180, 1780)
        polys = [Polygon(p['outline_mm']) for p in result['placed']]
        for p in polys:
            self.assertTrue(usable.buffer(1e-6).covers(p))
            for d in defects:
                self.assertGreaterEqual(p.distance(d), 4 - 1e-6)
        for i, a in enumerate(polys):
            for b in polys[i + 1:]:
                self.assertGreaterEqual(a.distance(b), 4 - 1e-6)

    def test_pixel_defects_are_flipped_into_slab_mm(self):
        r = slab_layout(req(defects=[{'label': 'crack', 'unit': 'px', 'outline': self.CRACK_PX}]), SIZE)
        d = r['defects'][0]
        self.assertEqual(d['id'], 'D1')
        self.assertEqual(Polygon(d['outline_mm']).bounds, (1500.0, 800.0, 1750.0, 1700.0))
        self.assertEqual(r['mm_per_px'], [10.0, 10.0])

    def test_stones_avoid_defects_trim_and_each_other(self):
        crack = {'unit': 'px', 'outline': self.CRACK_PX}
        spot = {'unit': 'mm', 'outline': [(200, 200), (500, 200), (500, 450), (200, 450)]}
        r = slab_layout(req(defects=[crack, spot]), SIZE)
        self.assertEqual(r['stones_total'], 6)
        self.assertEqual(len(r['placed']) + len(r['unplaced']), 6)
        self.check_geometry(r, [Polygon(d['outline_mm']) for d in r['defects']])
        # Without the defects the first stone takes the bottom-left corner, where the spot is.
        clean = slab_layout(req(), SIZE)
        self.assertEqual(Polygon(clean['placed'][0]['outline_mm']).bounds[:2], (20.0, 20.0))
        self.assertIn('No defect zones were marked', ' '.join(clean['notes']))

    def test_grain_kept_unless_flagged(self):
        r = slab_layout(req(), SIZE)
        self.assertTrue(all(p['rotation_deg'] == 0 for p in r['placed']))
        # A slab only 700 mm wide: 1000 x 600 stones fit only when turned.
        narrow = {'width_mm': 700, 'height_mm': 3200, 'kerf_mm': 4, 'edge_trim_mm': 20}
        r = slab_layout(req(slab=narrow), (70, 320))
        self.assertEqual(r['placed'], [])
        self.assertEqual(r['unplaced'][0]['reason'], 'larger than the trimmed slab')
        r = slab_layout(req(slab=narrow, no_grain=True), (70, 320))
        self.assertGreater(len(r['placed']), 0)
        self.assertTrue(all(p['rotation_deg'] in (90, 270) for p in r['placed']))

    def test_full_slab_leaves_stones_unplaced(self):
        big = {'width_mm': 3200, 'height_mm': 1800, 'kerf_mm': 4, 'edge_trim_mm': 20}
        wall = dict(PLAN, width_mm=6000, height_mm=2400)
        r = slab_layout(req(slab=big, plan=wall), SIZE)
        self.assertTrue(r['unplaced'])
        self.assertEqual(r['unplaced'][0]['reason'], 'no defect-free room left on this slab')
        self.assertIn('need another slab', r['notes'][0])

    def test_loose_parts(self):
        tri = [(0, 0), (900, 0), (0, 600)]
        r = slab_layout(SlabPhotoRequest(slab=SLAB, parts=[{'id': 'T', 'outline_mm': tri, 'quantity': 3}]), SIZE)
        self.assertEqual([p['id'] for p in r['placed']], ['T#1', 'T#2', 'T#3'])
        self.assertFalse(r['facade_preview'])

    def test_request_rules(self):
        with self.assertRaisesRegex(ValidationError, 'either plan or parts'):
            SlabPhotoRequest(slab=SLAB)
        with self.assertRaises(ValidationError):  # unit has no default
            req(defects=[{'outline': self.CRACK_PX}])
        with self.assertRaisesRegex(ValidationError, 'simple polygon'):
            req(defects=[{'unit': 'mm', 'outline': [(0, 0), (100, 100), (100, 0), (0, 100)]}])
        with self.assertRaisesRegex(PhotoError, 'outside the slab'):
            slab_layout(req(defects=[{'unit': 'mm', 'outline': [(4000, 0), (4100, 0), (4100, 100)]}]), SIZE)


class PictureTests(unittest.TestCase):
    def facade_matches_photo(self, r, photo, picture, slab_h=1800, mm_px=10):
        """At five points of every stone, the facade colour is the photo colour of that same point of
        the stone where it was cut (turned with it), so each stone shows its own piece of slab."""
        from shapely import affinity
        from shapely.geometry import Point
        fac = Image.open(io.BytesIO(picture))
        k = 1400 / PLAN['width_mm']
        head = fac.height - 40 - round(PLAN['height_mm'] * k)
        for p in r['placed']:
            w = p['wall']
            ww, wh = w['width_mm'], w['height_mm']
            turned = affinity.rotate(box(0, 0, ww, wh), p['rotation_deg'], origin=(0, 0))
            minx, miny = turned.bounds[:2]
            for fx, fy in ((.5, .5), (.2, .2), (.8, .2), (.2, .8), (.8, .8)):
                sx, sy = fx * ww, fy * wh  # point of the stone as drawn, from its bottom-left
                q = affinity.rotate(Point(sx, sy), p['rotation_deg'], origin=(0, 0))
                slab_x, slab_y = q.x - minx + p['x_mm'], q.y - miny + p['y_mm']
                want = photo.getpixel((int(slab_x / mm_px), int((slab_h - slab_y) / mm_px)))[:2]
                got = fac.getpixel((round((w['x_mm'] + sx) * k), round(head + (PLAN['height_mm'] - w['y_mm'] - sy) * k)))
                self.assertLess(np.abs(np.array(got[:2], float) - np.array(want, float)).max(), 14,
                                (p['id'], fx, fy, got, want))

    def test_facade_uses_each_stones_own_piece(self):
        photo = gradient()
        r = slab_layout(req(), SIZE)
        self.facade_matches_photo(r, photo, facade_png(photo, r))

    def test_facade_turns_rotated_stones_back(self):
        narrow = {'width_mm': 700, 'height_mm': 3200, 'kerf_mm': 4, 'edge_trim_mm': 20}
        photo = gradient(70, 320)
        r = slab_layout(req(slab=narrow, no_grain=True), (70, 320))
        self.assertTrue(all(p['rotation_deg'] in (90, 270) for p in r['placed']))
        self.facade_matches_photo(r, photo, facade_png(photo, r), slab_h=3200)

    def test_layout_picture_and_facade_refused_for_parts(self):
        photo = gradient()
        r = slab_layout(req(defects=[{'unit': 'px', 'outline': LayoutTests.CRACK_PX}]), SIZE)
        img = Image.open(io.BytesIO(layout_png(photo, r)))
        self.assertEqual(img.width, 1600)
        tri = [(0, 0), (900, 0), (0, 600)]
        loose = slab_layout(SlabPhotoRequest(slab=SLAB, parts=[{'id': 'T', 'outline_mm': tri}]), SIZE)
        with self.assertRaisesRegex(PhotoError, 'needs the wall plan'):
            facade_png(photo, loose)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = testing_support.AuthEnv().__enter__()
        cls.client = testing_support.logged_in_client(cls.env)

    @classmethod
    def tearDownClass(cls):
        cls.env.__exit__(None, None, None)

    def post(self, path, photo=None, body=None, client=None):
        files = {'photo': ('slab.jpg', photo if photo is not None else jpeg(gradient()), 'image/jpeg')}
        data = {'request': json.dumps(body or {'slab': SLAB, 'plan': PLAN})}
        return (client or self.client).post('/api/fabrication/slab-photo' + path, files=files, data=data)

    def test_api_needs_login(self):
        from fastapi.testclient import TestClient
        self.assertEqual(self.post('', client=TestClient(self.env.main.app)).status_code, 401)

    def test_json_and_pictures(self):
        r = self.post('')
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()['placed']), 6)
        for path in ('/layout.png', '/facade.png'):
            r = self.post(path)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.headers['content-type'], 'image/png')
            self.assertTrue(r.content.startswith(b'\x89PNG'))

    def test_refusals(self):
        self.assertEqual(self.post('', photo=b'not a photo').status_code, 422)
        self.assertEqual(self.post('', photo=jpeg(gradient(320, 240))).status_code, 422)
        self.assertEqual(self.post('', body={'slab': SLAB}).status_code, 422)
        with patch.object(slab_photo, 'MAX_PHOTO_BYTES', 100):
            import fabrication_routes
            with patch.object(fabrication_routes, 'MAX_PHOTO_BYTES', 100):
                self.assertEqual(self.post('').status_code, 413)
        tri = [(0, 0), (900, 0), (0, 600)]
        r = self.post('/facade.png', body={'slab': SLAB, 'parts': [{'id': 'T', 'outline_mm': tri}]})
        self.assertEqual(r.status_code, 422)


if __name__ == '__main__':
    unittest.main()
