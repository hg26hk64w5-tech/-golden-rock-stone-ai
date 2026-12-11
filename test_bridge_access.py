"""AutoCAD access keys and per-user project data (AUTH_SPEC.md, "AutoCAD add-in" section).
Written before the feature existed; each was seen failing first."""
import os
import unittest

from fastapi.testclient import TestClient

import testing_support as ts

FIXTURE = os.path.join(os.path.dirname(__file__), 'fixtures', 'AR-509.pdf')


class BridgeTestCase(unittest.TestCase):
    def setUp(self):
        self.env = ts.AuthEnv().__enter__()
        self.addCleanup(self.env.__exit__, None, None, None)
        self.anon = TestClient(self.env.main.app)

    def key_for(self, role):
        client = ts.logged_in_client(self.env, role)
        r = client.post('/api/auth/api-key')
        self.assertEqual(r.status_code, 201, r.text)
        return client, r.json()['key']

    @staticmethod
    def bearer(key):
        return {'Authorization': f'Bearer {key}'}


class K1_CreateKey(BridgeTestCase):
    def test_key_is_shown_once_then_only_its_prefix(self):
        client, key = self.key_for('engineer')
        self.assertTrue(key.startswith('grk_'))
        self.assertGreaterEqual(len(key), 40)
        status = client.get('/api/auth/api-key').json()
        self.assertTrue(status['active'])
        self.assertTrue(key.startswith(status['prefix']))
        self.assertNotIn(key, client.get('/api/auth/api-key').text)

    def test_account_page_offers_the_key(self):
        client = ts.logged_in_client(self.env, 'engineer')
        r = client.get('/account')
        self.assertEqual(r.status_code, 200)
        self.assertIn('AutoCAD', r.text)


class K2_UseKey(BridgeTestCase):
    def test_key_works_like_a_login(self):
        _, key = self.key_for('engineer')
        me = self.anon.get('/api/auth/me', headers=self.bearer(key))
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()['email'], self.env.engineer[0])
        self.assertEqual(self.anon.post('/api/cladding/plan', json={}, headers=self.bearer(key)).status_code, 200)

    def test_wrong_or_malformed_key_is_401(self):
        for header in ({'Authorization': 'Bearer grk_wrong'}, {'Authorization': 'Basic abc'},
                       {'Authorization': 'Bearer '}):
            self.assertEqual(self.anon.get('/api/auth/me', headers=header).status_code, 401, header)


class K3_KeyCannotEscalate(BridgeTestCase):
    def test_even_an_admin_key_cannot_manage_users_or_keys(self):
        _, key = self.key_for('admin')
        h = self.bearer(key)
        self.assertEqual(self.anon.get('/api/auth/users', headers=h).status_code, 403)
        self.assertEqual(self.anon.post('/api/auth/users', headers=h, json={
            'email': 'x@y.com', 'name': 'x', 'role': 'admin', 'password': 'long-enough-pw'}).status_code, 403)
        self.assertEqual(self.anon.post('/api/auth/api-key', headers=h).status_code, 403)
        self.assertEqual(self.anon.delete('/api/auth/api-key', headers=h).status_code, 403)


class K4_RotateAndRevoke(BridgeTestCase):
    def test_new_key_replaces_old_and_delete_revokes(self):
        client, old = self.key_for('engineer')
        new = client.post('/api/auth/api-key').json()['key']
        self.assertEqual(self.anon.get('/api/auth/me', headers=self.bearer(old)).status_code, 401)
        self.assertEqual(self.anon.get('/api/auth/me', headers=self.bearer(new)).status_code, 200)
        self.assertEqual(client.delete('/api/auth/api-key').status_code, 200)
        self.assertEqual(self.anon.get('/api/auth/me', headers=self.bearer(new)).status_code, 401)
        self.assertFalse(client.get('/api/auth/api-key').json()['active'])


class K5_DisabledUser(BridgeTestCase):
    def test_disabling_a_user_kills_their_key(self):
        _, key = self.key_for('engineer')
        uid = self.env.store.get_by_email(self.env.engineer[0])['id']
        self.env.store.update_user(uid, disabled=True)
        self.assertEqual(self.anon.get('/api/auth/me', headers=self.bearer(key)).status_code, 401)


class K7_PasswordChangeKillsKey(BridgeTestCase):
    """A stolen AutoCAD key must not outlive the password reset that follows the theft."""

    def _uid(self):
        return self.env.store.get_by_email(self.env.engineer[0])['id']

    def test_password_change_revokes_the_key(self):
        _, key = self.key_for('engineer')
        self.env.store.update_user(self._uid(), password='a-brand-new-password')
        self.assertEqual(self.anon.get('/api/auth/me', headers=self.bearer(key)).status_code, 401)
        self.assertIsNone(self.env.store.get(self._uid()).get('api_key_hash'))

    def test_admin_password_reset_on_the_website_revokes_the_key(self):
        _, key = self.key_for('engineer')
        admin = ts.logged_in_client(self.env, 'admin')
        r = admin.patch(f'/api/auth/users/{self._uid()}', json={'password': 'reset-by-admin-123'})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.anon.get('/api/auth/me', headers=self.bearer(key)).status_code, 401)

    def test_re_enabling_a_user_does_not_bring_the_old_key_back(self):
        _, key = self.key_for('engineer')
        self.env.store.update_user(self._uid(), disabled=True)
        self.env.store.update_user(self._uid(), disabled=False)
        self.assertEqual(self.anon.get('/api/auth/me', headers=self.bearer(key)).status_code, 401)

    def test_name_or_role_change_keeps_the_key(self):
        _, key = self.key_for('engineer')
        self.env.store.update_user(self._uid(), name='Eli E.', role='reviewer')
        self.assertEqual(self.anon.get('/api/auth/me', headers=self.bearer(key)).status_code, 200)

    def test_a_new_key_works_after_the_password_change(self):
        self.key_for('engineer')
        self.env.store.update_user(self._uid(), password='a-brand-new-password')
        fresh = TestClient(self.env.main.app)
        r = fresh.post('/login', data={'email': self.env.engineer[0], 'password': 'a-brand-new-password'},
                       follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        new_key = fresh.post('/api/auth/api-key').json()['key']
        self.assertEqual(self.anon.get('/api/auth/me', headers=self.bearer(new_key)).status_code, 200)


class K6_KeyStoredHashed(BridgeTestCase):
    def test_plain_key_never_on_disk(self):
        _, key = self.key_for('engineer')
        self.assertNotIn(key, open(self.env.store.path, encoding='utf-8').read())


class L1_LastPlanPerUser(BridgeTestCase):
    def test_each_user_pulls_only_their_own_last_plan(self):
        eng, eng_key = self.key_for('engineer')
        rev, rev_key = self.key_for('reviewer')
        self.assertEqual(eng.post('/api/cladding/plan', json={'zone': 'Villa A - East'}).status_code, 200)
        self.assertEqual(rev.post('/api/cladding/plan', json={'zone': 'Villa B - North'}).status_code, 200)
        self.assertEqual(self.anon.get('/api/cladding/last-plan', headers=self.bearer(eng_key)).json()['zone'], 'Villa A - East')
        self.assertEqual(self.anon.get('/api/cladding/last-plan', headers=self.bearer(rev_key)).json()['zone'], 'Villa B - North')

    def test_no_plan_yet_is_404_and_anonymous_is_401(self):
        _, key = self.key_for('admin')
        self.assertEqual(self.anon.get('/api/cladding/last-plan', headers=self.bearer(key)).status_code, 404)
        self.assertEqual(self.anon.get('/api/cladding/last-plan').status_code, 401)

    def test_export_dxf_also_updates_that_users_last_plan(self):
        eng, key = self.key_for('engineer')
        self.assertEqual(eng.post('/api/cladding/export-dxf', json={'zone': 'From DXF'}).status_code, 200)
        self.assertEqual(self.anon.get('/api/cladding/last-plan', headers=self.bearer(key)).json()['zone'], 'From DXF')


@unittest.skipUnless(os.path.exists(FIXTURE), 'fixtures/AR-509.pdf not present')
class L2_ProjectRegisterPerUser(BridgeTestCase):
    def test_one_users_uploaded_drawings_are_not_shown_to_another(self):
        eng = ts.logged_in_client(self.env, 'engineer')
        rev = ts.logged_in_client(self.env, 'reviewer')
        with open(FIXTURE, 'rb') as f:
            r = eng.post('/api/project/upload-batch', files=[('files', ('AR-509.pdf', f.read(), 'application/pdf'))])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn('AR-509', eng.get('/api/project/external-stone').json()['sheets_analyzed'])
        other = rev.get('/api/project/external-stone').json()
        self.assertTrue(other['status'].startswith('STATIC SAMPLE REGISTER'))
        self.assertNotIn('sheets_analyzed', other)


class G1_GresRoles(BridgeTestCase):
    def test_engineer_generates_and_downloads_after_reviewer_approves(self):
        eng = ts.logged_in_client(self.env, 'engineer')
        rev = ts.logged_in_client(self.env, 'reviewer')
        sub = ts.gres_submission('ROLE-FLOW')
        self.assertEqual(self.anon.post('/api/gres/shop-drawing', json=sub).status_code, 401)
        self.assertEqual(eng.post('/api/gres/approvals', json={'submission': sub, 'expires_at': ts.FUTURE}).status_code, 403)
        approved = rev.post('/api/gres/approvals', json={'submission': sub, 'expires_at': ts.FUTURE})
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(approved.json()['actor'], f'Rana Reviewer <{self.env.reviewer[0]}>')
        sub['approval_id'] = approved.json()['approval_id']
        gen = eng.post('/api/gres/shop-drawing', json=sub)
        self.assertEqual(gen.status_code, 200, gen.text)
        self.assertEqual(gen.json()['status'], 'CAD_GENERATED')
        self.assertEqual(self.anon.get(gen.json()['download_url']).status_code, 401)
        self.assertEqual(eng.get(gen.json()['download_url']).status_code, 200)


if __name__ == '__main__':
    unittest.main()
