"""Mobile app (installable PWA): the manifest, service worker and icons are public static files
so the phone can install the app from the sign-in page; everything else still needs login."""
import unittest

from fastapi.testclient import TestClient

import testing_support as test_support

PWA_FILES = ['/manifest.webmanifest', '/sw.js', '/icons/icon-192.png', '/icons/icon-512.png',
             '/icons/apple-touch-icon.png']


class PwaTests(unittest.TestCase):
    def setUp(self):
        self.env = test_support.AuthEnv()
        self.env.__enter__()
        self.addCleanup(self.env.__exit__, None, None, None)
        self.client = TestClient(self.env.main.app)

    def test_pwa_files_are_public(self):
        for path in PWA_FILES:
            r = self.client.get(path, follow_redirects=False)
            self.assertEqual(r.status_code, 200, path)

    def test_manifest_is_installable(self):
        m = self.client.get('/manifest.webmanifest').json()
        self.assertEqual(m['start_url'], '/')
        self.assertEqual(m['display'], 'standalone')
        sizes = {i['sizes'] for i in m['icons']}
        self.assertTrue({'192x192', '512x512'} <= sizes)

    def test_service_worker_served_as_javascript_at_root_scope(self):
        r = self.client.get('/sw.js')
        self.assertIn('javascript', r.headers['content-type'])
        self.assertEqual(r.headers.get('service-worker-allowed'), '/')

    def test_service_worker_never_caches_responses(self):
        # Pages and APIs carry the signed-in user's drawings: nothing may be stored on the phone.
        self.assertNotIn('caches.open', self.client.get('/sw.js').text)

    def test_login_page_links_manifest(self):
        page = self.client.get('/login').text
        self.assertIn('rel="manifest"', page)
        self.assertIn('apple-touch-icon', page)

    def test_other_paths_still_require_login(self):
        self.assertEqual(self.client.get('/icons/other.png').status_code, 401)
        self.assertEqual(self.client.get('/', follow_redirects=False,
                                         headers={'accept': 'text/html'}).status_code, 303)


if __name__ == '__main__':
    unittest.main()
