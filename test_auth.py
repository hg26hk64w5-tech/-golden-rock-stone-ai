"""Acceptance tests for login and roles -- one test per item in AUTH_SPEC.md.
Written before auth.py existed on this branch; each was seen failing first."""
import json
import os
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth
import testing_support as test_support

PROTECTED_PAGES = ['/', '/admin/users']
PROTECTED_API = [('get', '/api/cladding/rules'), ('get', '/api/project/external-stone'),
                 ('post', '/api/cladding/plan'), ('post', '/api/cladding/export-dxf'),
                 ('get', '/app.js'), ('get', '/api/gres/approvals/x'), ('get', '/api/auth/me')]


class AuthTestCase(unittest.TestCase):
    def setUp(self):
        self.env = test_support.AuthEnv()
        self.env.__enter__()
        self.addCleanup(self.env.__exit__, None, None, None)
        self.client = TestClient(self.env.main.app)

    def login(self, email, password, client=None):
        return (client or self.client).post('/login', data={'email': email, 'password': password},
                                            follow_redirects=False)


class T01_LoginRequired(AuthTestCase):
    def test_pages_redirect_to_login(self):
        for path in PROTECTED_PAGES:
            r = self.client.get(path, follow_redirects=False, headers={'accept': 'text/html'})
            self.assertEqual(r.status_code, 303, path)
            self.assertTrue(r.headers['location'].startswith('/login'), path)

    def test_api_returns_401(self):
        for method, path in PROTECTED_API:
            r = getattr(self.client, method)(path, follow_redirects=False)
            self.assertEqual(r.status_code, 401, path)


class T02_PublicPaths(AuthTestCase):
    def test_health_and_login_are_public(self):
        self.assertEqual(self.client.get('/health').status_code, 200)
        r = self.client.get('/login')
        self.assertEqual(r.status_code, 200)
        self.assertIn('<form', r.text)

    def test_health_reports_deployed_commit(self):
        # The post-deploy smoke check waits until /health shows the commit it expects.
        from unittest import mock
        with mock.patch.dict('os.environ', {'RAILWAY_GIT_COMMIT_SHA': 'abc1234def5678'}):
            body = self.client.get('/health').json()
        self.assertEqual(body['status'], 'ok')
        self.assertEqual(body['commit'], 'abc1234def5678')
        with mock.patch.dict('os.environ', {'RAILWAY_GIT_COMMIT_SHA': ''}):
            self.assertIsNone(self.client.get('/health').json()['commit'])
        with mock.patch.dict('os.environ'):
            os.environ.pop('RAILWAY_GIT_COMMIT_SHA', None)
            self.assertIsNone(self.client.get('/health').json()['commit'])


class T03_Login(AuthTestCase):
    def test_correct_password_opens_the_workspace(self):
        r = self.login(*self.env.engineer)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(r.headers['location'], '/')
        cookie = r.headers['set-cookie'].lower()
        self.assertIn('httponly', cookie)
        self.assertIn('samesite=lax', cookie)
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/api/cladding/rules').status_code, 200)
        self.assertEqual(self.client.post('/api/cladding/plan', json={}).status_code, 200)
        me = self.client.get('/api/auth/me').json()
        self.assertEqual((me['email'], me['role']), (self.env.engineer[0], 'engineer'))

    def test_wrong_password_and_unknown_email_are_refused(self):
        for email, pw in [(self.env.engineer[0], 'wrong-password-123'), ('nobody@x.com', 'whatever-123')]:
            r = self.login(email, pw)
            self.assertEqual(r.status_code, 401)
            self.assertNotIn('gr_session', r.headers.get('set-cookie', ''))
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_email_is_case_insensitive(self):
        email, pw = self.env.engineer
        self.assertEqual(self.login(email.upper(), pw).status_code, 303)

    def test_next_returns_to_the_requested_page(self):
        email, pw = self.env.engineer
        r = self.client.post('/login?next=/admin/users', data={'email': email, 'password': pw}, follow_redirects=False)
        self.assertEqual(r.headers['location'], '/admin/users')


class T04_Logout(AuthTestCase):
    def test_logout_ends_the_session(self):
        self.login(*self.env.engineer)
        self.assertEqual(self.client.post('/logout', follow_redirects=False).status_code, 303)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)


class T05_BadCookies(AuthTestCase):
    def test_tampered_cookie_is_rejected(self):
        self.login(*self.env.engineer)
        value = self.client.cookies.get('gr_session')
        uid, issued, sig = value.split('|')
        admin_id = self.env.store.get_by_email(self.env.admin[0])['id']
        self.client.cookies.set('gr_session', f'{admin_id}|{issued}|{sig}')
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        self.client.cookies.set('gr_session', 'garbage')
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_expired_cookie_is_rejected(self):
        import auth
        user = self.env.store.get_by_email(self.env.engineer[0])
        old = auth.make_session_value(user, issued_at=int(time.time()) - auth.SESSION_SECONDS - 5)
        self.client.cookies.set('gr_session', old)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)


class T06_SessionRevocation(AuthTestCase):
    def test_disabling_a_user_ends_their_session(self):
        self.login(*self.env.engineer)
        uid = self.env.store.get_by_email(self.env.engineer[0])['id']
        self.env.store.update_user(uid, disabled=True)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        self.assertEqual(self.login(*self.env.engineer).status_code, 401)

    def test_password_change_ends_old_sessions(self):
        self.login(*self.env.engineer)
        uid = self.env.store.get_by_email(self.env.engineer[0])['id']
        self.env.store.update_user(uid, password='a-brand-new-password')
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        self.assertEqual(self.login(self.env.engineer[0], 'a-brand-new-password').status_code, 303)


class T07_Lockout(AuthTestCase):
    def test_five_failures_lock_the_email(self):
        email, pw = self.env.engineer
        for _ in range(5):
            self.assertEqual(self.login(email, 'wrong-password-123').status_code, 401)
        r = self.login(email, pw)  # right password, but locked now
        self.assertEqual(r.status_code, 429)
        # another account is not affected
        self.assertEqual(self.login(*self.env.reviewer).status_code, 303)


class T07b_LockoutIsPerSource(AuthTestCase):
    """Railway's edge puts the caller's address in X-Real-IP. Lockout counts failures per
    email *and* address, per address, and per email across all addresses, so a stranger can't
    lock a colleague out by typing their email five times, and one address can't spray guesses."""

    def login_from(self, ip, email, password):
        return self.client.post('/login', data={'email': email, 'password': password},
                                headers={'X-Real-IP': ip}, follow_redirects=False)

    def test_a_stranger_cannot_lock_someone_out_from_another_address(self):
        email, pw = self.env.engineer
        for _ in range(5):
            self.assertEqual(self.login_from('203.0.113.9', email, 'wrong-password-123').status_code, 401)
        self.assertEqual(self.login_from('203.0.113.9', email, pw).status_code, 429)
        self.assertEqual(self.login_from('198.51.100.7', email, pw).status_code, 303)

    def test_one_address_guessing_many_emails_is_blocked(self):
        for i in range(auth.LOCK_IP_FAILURES):
            self.login_from('203.0.113.9', f'nobody{i}@goldenrock.ae', 'wrong-password-123')
        # even a correct login from that address waits now ...
        self.assertEqual(self.login_from('203.0.113.9', *self.env.reviewer).status_code, 429)
        # ... while everyone else signs in normally
        self.assertEqual(self.login_from('198.51.100.7', *self.env.reviewer).status_code, 303)

    def test_guessing_one_email_from_many_addresses_still_locks_it(self):
        email, pw = self.env.engineer
        for i in range(auth.LOCK_EMAIL_FAILURES):
            self.login_from(f'10.0.{i // 250}.{i % 250}', email, 'wrong-password-123')
        self.assertEqual(self.login_from('198.51.100.7', email, pw).status_code, 429)

    def test_success_clears_that_addresss_count_for_the_email(self):
        email, pw = self.env.engineer
        for _ in range(4):
            self.login_from('203.0.113.9', email, 'wrong-password-123')
        self.assertEqual(self.login_from('203.0.113.9', email, pw).status_code, 303)
        for _ in range(4):
            self.assertEqual(self.login_from('203.0.113.9', email, 'wrong-password-123').status_code, 401)
        self.assertEqual(self.login_from('203.0.113.9', email, pw).status_code, 303)

    def test_old_failures_expire(self):
        email, pw = self.env.engineer
        for _ in range(5):
            self.login_from('203.0.113.9', email, 'wrong-password-123')
        with patch.object(auth.time, 'time', return_value=time.time() + auth.LOCK_SECONDS + 1):
            self.assertEqual(self.login_from('203.0.113.9', email, pw).status_code, 303)

    def test_failure_counters_do_not_grow_without_limit(self):
        with patch.object(auth, '_MAX_TRACKED', 6):
            for i in range(3):
                self.login_from(f'203.0.113.{i}', f'old{i}@goldenrock.ae', 'wrong-password-123')
            with patch.object(auth.time, 'time', return_value=time.time() + auth.LOCK_SECONDS + 1):
                self.login_from('198.51.100.7', 'new@goldenrock.ae', 'wrong-password-123')
            self.assertEqual(len(auth._failures), 3)  # the expired ones were pruned

class T08_ApprovalRoles(AuthTestCase):
    def _approve(self):
        return self.client.post('/api/gres/approvals', json={
            'submission': test_support.gres_submission('AUTH-APPROVE'), 'expires_at': test_support.FUTURE,
            'actor': 'Someone Typed This'})

    def test_engineer_cannot_approve(self):
        self.login(*self.env.engineer)
        self.assertEqual(self._approve().status_code, 403)

    def test_reviewer_approval_records_the_logged_in_reviewer(self):
        self.login(*self.env.reviewer)
        r = self._approve()
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['actor'], f'Rana Reviewer <{self.env.reviewer[0]}>')
        rv = self.client.post(f"/api/gres/approvals/{r.json()['approval_id']}/revoke")
        self.assertEqual(rv.status_code, 200, rv.text)
        self.assertEqual(rv.json()['revoked_by'], f'Rana Reviewer <{self.env.reviewer[0]}>')

    def test_engineer_cannot_revoke(self):
        self.login(*self.env.reviewer)
        aid = self._approve().json()['approval_id']
        self.client.post('/logout')
        self.login(*self.env.engineer)
        self.assertEqual(self.client.post(f'/api/gres/approvals/{aid}/revoke').status_code, 403)


class T09_UserAdmin(AuthTestCase):
    def test_only_admin_manages_users(self):
        self.login(*self.env.engineer)
        self.assertEqual(self.client.get('/api/auth/users').status_code, 403)
        self.assertEqual(self.client.get('/admin/users').status_code, 403)
        self.client.post('/logout')
        self.login(*self.env.admin)
        self.assertEqual(self.client.get('/admin/users').status_code, 200)
        r = self.client.post('/api/auth/users', json={'email': 'new@goldenrock.ae', 'name': 'New Eng',
                                                       'role': 'engineer', 'password': 'starter-password-1'})
        self.assertEqual(r.status_code, 201, r.text)
        uid = r.json()['id']
        self.assertEqual(self.client.patch(f'/api/auth/users/{uid}', json={'role': 'reviewer'}).json()['role'], 'reviewer')
        emails = [u['email'] for u in self.client.get('/api/auth/users').json()]
        self.assertIn('new@goldenrock.ae', emails)

    def test_bad_user_input_is_refused(self):
        self.login(*self.env.admin)
        for body in [{'email': 'not-an-email', 'name': 'x', 'role': 'engineer', 'password': 'long-enough-pw'},
                     {'email': 'a@b.com', 'name': 'x', 'role': 'superuser', 'password': 'long-enough-pw'},
                     {'email': 'a@b.com', 'name': 'x', 'role': 'engineer', 'password': 'short'},
                     {'email': self.env.engineer[0], 'name': 'dup', 'role': 'engineer', 'password': 'long-enough-pw'}]:
            self.assertIn(self.client.post('/api/auth/users', json=body).status_code, (409, 422), body)

    def test_admin_cannot_remove_the_last_admin(self):
        self.login(*self.env.admin)
        uid = self.env.store.get_by_email(self.env.admin[0])['id']
        self.assertEqual(self.client.patch(f'/api/auth/users/{uid}', json={'role': 'engineer'}).status_code, 409)
        self.assertEqual(self.client.patch(f'/api/auth/users/{uid}', json={'disabled': True}).status_code, 409)


class T10_CrossSite(AuthTestCase):
    def test_foreign_origin_post_is_refused(self):
        self.login(*self.env.engineer)
        r = self.client.post('/api/cladding/plan', json={}, headers={'origin': 'https://evil.example'})
        self.assertEqual(r.status_code, 403)
        ok = self.client.post('/api/cladding/plan', json={}, headers={'origin': 'http://testserver'})
        self.assertEqual(ok.status_code, 200)

    def test_cross_site_login_is_refused(self):
        r = self.client.post('/login', data={'email': self.env.engineer[0], 'password': self.env.engineer[1]},
                             headers={'origin': 'https://evil.example'}, follow_redirects=False)
        self.assertEqual(r.status_code, 403)


class T11_OpenRedirect(AuthTestCase):
    def test_next_cannot_leave_the_site(self):
        email, pw = self.env.engineer
        for nxt in ['//evil.com', 'https://evil.com', '/\\evil.com', 'javascript:alert(1)']:
            c = TestClient(self.env.main.app)
            r = c.post('/login', params={'next': nxt}, data={'email': email, 'password': pw}, follow_redirects=False)
            self.assertEqual(r.headers['location'], '/', nxt)


class T12_PasswordsNeverExposed(AuthTestCase):
    def test_hash_only_on_disk_and_never_in_responses(self):
        raw = open(self.env.store.path, encoding='utf-8').read()
        for _, pw in (self.env.engineer, self.env.reviewer, self.env.admin):
            self.assertNotIn(pw, raw)
        self.login(*self.env.admin)
        listing = json.dumps(self.client.get('/api/auth/users').json())
        me = json.dumps(self.client.get('/api/auth/me').json())
        for text in (listing, me):
            self.assertNotIn('password', text)
            self.assertNotIn('hash', text)
            self.assertNotIn('salt', text)


class T13_Bootstrap(unittest.TestCase):
    def test_first_admin_only_when_no_users(self):
        import tempfile, os
        from pathlib import Path
        import auth
        with tempfile.TemporaryDirectory() as d:
            store = auth.UserStore(Path(d) / 'users.json')
            env = {'GR_ADMIN_EMAIL': 'Boss@GoldenRock.ae', 'GR_ADMIN_PASSWORD': 'first-admin-password',
                   'GR_ADMIN_NAME': 'Boss'}
            self.assertTrue(auth.bootstrap_admin(store, env))
            self.assertEqual(store.get_by_email('boss@goldenrock.ae')['role'], 'admin')
            env2 = dict(env, GR_ADMIN_EMAIL='second@x.com')
            self.assertFalse(auth.bootstrap_admin(store, env2))  # users exist -> no-op
            self.assertIsNone(store.get_by_email('second@x.com'))
            self.assertFalse(auth.bootstrap_admin(auth.UserStore(Path(d) / 'u2.json'),
                                                  {'GR_ADMIN_EMAIL': 'a@b.com', 'GR_ADMIN_PASSWORD': 'short'}))


if __name__ == '__main__':
    unittest.main()
