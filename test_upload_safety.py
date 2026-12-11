import io
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import main

FIXTURE=Path(__file__).parent/'fixtures'/'AR-509.pdf'

class UploadRegressionTests(unittest.TestCase):
    def setUp(self):
        import testing_support
        self._auth = testing_support.AuthEnv().__enter__()
        self.addCleanup(self._auth.__exit__, None, None, None)
        self.client = testing_support.logged_in_client(self._auth)
    def archive(self,name,data):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z: z.writestr(name,data)
        return b.getvalue()
    def test_zip_name_cannot_override_inner_sheet_number(self):
        data=self.archive('AR-509.pdf',FIXTURE.read_bytes())
        r=self.client.post('/api/project/upload-batch',files={'files':('AR-107.zip',data,'application/zip')})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['project_register']['sheets_analyzed'],['AR-509'])
    def test_windows_path_filename_preserved_safely(self):
        path=main._write_temp_pdf(b'test',r'C:\folder\AR-509.pdf')
        try: self.assertEqual(Path(path).name,'AR-509.pdf')
        finally: main._cleanup_temp_pdf(path)
    def test_member_limit_fails_cleanly(self):
        data=self.archive('large.pdf',b'12345')
        with patch.object(main,'MAX_MEMBER_BYTES',4):
            r=self.client.post('/api/project/upload-batch',files={'files':('files.zip',data)})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['files'][0]['status'],'ANALYSIS_FAILED')
    def test_pdf_size_limit(self):
        with patch.object(main,'MAX_MEMBER_BYTES',4):
            r=self.client.post('/analyze',files={'file':('drawing.pdf',b'12345')})
        self.assertEqual(r.status_code,413)
    def test_batch_size_limit(self):
        with patch.object(main,'MAX_UPLOAD_BYTES',4):
            r=self.client.post('/api/project/upload-batch',files={'files':('drawing.dwg',b'12345')})
        self.assertEqual(r.status_code,413)
    def test_bad_batch_clears_previous_live_register(self):
        # Per user since 1.7.0: a failed batch clears THIS user's previous register.
        uid=self._auth.store.get_by_email(self._auth.engineer[0])['id']
        main._last_register[uid]={'stale':'previous project'}
        r=self.client.post('/api/project/upload-batch',files={'files':('bad.zip',b'bad')})
        self.assertEqual(r.status_code,200)
        self.assertNotIn(uid,main._last_register)
    def test_dwg_is_not_reported_as_analyzed(self):
        data=self.archive('wall.dwg',b'example')
        r=self.client.post('/api/project/upload-batch',files={'files':('project.zip',data)})
        self.assertIn('catalogued only',r.json()['files'][0]['status'])
        self.assertIsNone(r.json()['project_register'])


class UploadDoesNotBlockServerTests(unittest.TestCase):
    """PDF analysis is slow, blocking work (a pdftotext subprocess). It must run off the event
    loop, so other requests -- /health, other users -- are answered while an upload is analysed."""

    def setUp(self):
        import testing_support
        self._auth = testing_support.AuthEnv().__enter__()
        self.addCleanup(self._auth.__exit__, None, None, None)

    def _health_answers_while_blocked(self, path, files, patch_target):
        import threading
        started, release = threading.Event(), threading.Event()

        def slow(*args, **kwargs):
            started.set()
            release.wait(10)  # stands in for a long pdftotext run
            raise main.PdfReadError('test stand-in for a slow PDF')

        with TestClient(main.app) as client, patch.object(main, patch_target, side_effect=slow):
            email, password = self._auth.engineer
            self.assertEqual(client.post('/login', data={'email': email, 'password': password},
                                         follow_redirects=False).status_code, 303)
            result = {}
            upload = threading.Thread(target=lambda: result.setdefault('r', client.post(path, files=files)))
            upload.start()
            probe = None
            try:
                self.assertTrue(started.wait(5), 'upload never reached PDF analysis')
                health = {}
                probe = threading.Thread(target=lambda: health.setdefault('r', client.get('/health')))
                probe.start()
                probe.join(3)
                self.assertIn('r', health, '/health did not answer while a PDF was being analysed')
                self.assertEqual(health['r'].status_code, 200)
            finally:
                release.set()
                upload.join(10)
                if probe is not None:
                    probe.join(5)
            self.assertIn('r', result)
            return result['r']

    def test_batch_upload_does_not_block_other_requests(self):
        r = self._health_answers_while_blocked(
            '/api/project/upload-batch', {'files': ('AR-509.pdf', FIXTURE.read_bytes(), 'application/pdf')},
            'analyze_pdf')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['files'][0]['status'], 'ANALYSIS_FAILED')

    def test_single_analyze_does_not_block_other_requests(self):
        r = self._health_answers_while_blocked(
            '/analyze', {'file': ('AR-509.pdf', FIXTURE.read_bytes(), 'application/pdf')}, 'analyze_pdf')
        self.assertEqual(r.status_code, 400)
