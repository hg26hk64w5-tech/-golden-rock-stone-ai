"""Login, sessions and roles for Golden Rock Stone AI. See AUTH_SPEC.md.

Users live in data/users.json (GR_USERS_PATH overrides). Passwords are salted scrypt hashes.
Sessions are an HMAC-signed cookie bound to the user's session_epoch, so disabling a user or
changing their password ends every session they already have. Standard library only.

AutoCAD access keys: each user can create one personal key (grk_...) on /account for the
GoldenRockBridge add-in, sent as "Authorization: Bearer <key>". It acts as that user with that
user's role, is stored only as a SHA-256 hash, is shown once, and is replaced or revoked from
/account. A key can never manage users or keys -- those need a browser session.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

import pwa

log = logging.getLogger('golden_rock.auth')

ROLES = ('engineer', 'reviewer', 'admin')
COOKIE = 'gr_session'
SESSION_SECONDS = 12 * 3600
MIN_PASSWORD = 10
MIN_ADMIN_BOOTSTRAP_PASSWORD = 12
LOCK_FAILURES = 5            # one email from one address
LOCK_IP_FAILURES = 20        # one address, any emails
LOCK_EMAIL_FAILURES = 50     # one email, any addresses (backstop against spread-out guessing)
LOCK_SECONDS = 15 * 60
# pwa.PUBLIC_PATHS: the phone-app manifest, service worker and icons (static, no project data).
PUBLIC_PATHS = {'/health', '/login', '/logout', *pwa.PUBLIC_PATHS}
SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}
_EMAIL_RE = re.compile(r'^[^@\s<>"]+@[^@\s<>"]+\.[^@\s<>"]+$')
_SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)

_secret_env = os.environ.get('GR_SECRET_KEY')
if not _secret_env:
    log.warning('GR_SECRET_KEY is not set: using a random key, so everyone is logged out on restart.')
_SECRET = (_secret_env or secrets.token_hex(32)).encode()


# -- passwords -------------------------------------------------------------------------------
def _hash_password(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT).hex()


_DUMMY_SALT = secrets.token_bytes(16)
_DUMMY_HASH = _hash_password('not-a-real-password', _DUMMY_SALT)


# -- user store ------------------------------------------------------------------------------
class UserStore:
    """JSON file behind a lock: fine for one uvicorn worker (same as the approval store)."""

    def __init__(self, path: os.PathLike | str):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write({})

    def _read(self) -> Dict[str, Dict[str, Any]]:
        text = self.path.read_text(encoding='utf-8').strip() if self.path.exists() else ''
        return json.loads(text) if text else {}

    def _write(self, users: Dict[str, Dict[str, Any]]) -> None:
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(users, indent=2), encoding='utf-8')
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)

    @staticmethod
    def public(user: Dict[str, Any]) -> Dict[str, Any]:
        return {k: user[k] for k in ('id', 'email', 'name', 'role', 'disabled', 'created_at')}

    # -- AutoCAD access keys -------------------------------------------------------------
    def create_api_key(self, user_id: str) -> str:
        """New personal key for user_id; replaces any previous one. Returns the plain key once."""
        key = 'grk_' + secrets.token_urlsafe(32)
        with self._lock:
            users = self._read()
            user = users.get(user_id)
            if user is None:
                raise LookupError('No such user.')
            user['api_key_hash'] = hashlib.sha256(key.encode()).hexdigest()
            user['api_key_prefix'] = key[:10]
            user['api_key_created_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            self._write(users)
        return key

    def revoke_api_key(self, user_id: str) -> None:
        with self._lock:
            users = self._read()
            user = users.get(user_id)
            if user is None:
                raise LookupError('No such user.')
            for k in ('api_key_hash', 'api_key_prefix', 'api_key_created_at'):
                user.pop(k, None)
            self._write(users)

    def find_by_api_key(self, key: str) -> Optional[Dict[str, Any]]:
        if not key or not key.startswith('grk_'):
            return None
        digest = hashlib.sha256(key.encode()).hexdigest()
        for user in self._read().values():
            stored = user.get('api_key_hash')
            if stored and hmac.compare_digest(stored, digest) and not user['disabled']:
                return user
        return None

    def count(self) -> int:
        return len(self._read())

    def get(self, user_id: str) -> Optional[Dict[str, Any]]:
        return self._read().get(user_id)

    def get_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        email = (email or '').strip().lower()
        return next((u for u in self._read().values() if u['email'] == email), None)

    def list_users(self) -> List[Dict[str, Any]]:
        return sorted((self.public(u) for u in self._read().values()), key=lambda u: u['email'])

    def create_user(self, email: str, name: str, role: str, password: str) -> Dict[str, Any]:
        email = (email or '').strip().lower()
        if not _EMAIL_RE.match(email):
            raise ValueError('Enter a valid email address.')
        if role not in ROLES:
            raise ValueError(f'Role must be one of: {", ".join(ROLES)}.')
        if len(password or '') < MIN_PASSWORD:
            raise ValueError(f'Password must be at least {MIN_PASSWORD} characters.')
        name = (name or '').strip() or email
        with self._lock:
            users = self._read()
            if any(u['email'] == email for u in users.values()):
                raise KeyError('A user with this email already exists.')
            salt = secrets.token_bytes(16)
            user = {'id': secrets.token_hex(8), 'email': email, 'name': name, 'role': role,
                    'disabled': False, 'salt': salt.hex(), 'hash': _hash_password(password, salt),
                    'session_epoch': 0, 'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
            users[user['id']] = user
            self._write(users)
        return user

    def update_user(self, user_id: str, *, role: Optional[str] = None, disabled: Optional[bool] = None,
                    password: Optional[str] = None, name: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            users = self._read()
            user = users.get(user_id)
            if user is None:
                raise LookupError('No such user.')
            if role is not None and role not in ROLES:
                raise ValueError(f'Role must be one of: {", ".join(ROLES)}.')
            removing_admin = user['role'] == 'admin' and not user['disabled'] and (
                (role is not None and role != 'admin') or disabled is True)
            if removing_admin:
                active_admins = [u for u in users.values() if u['role'] == 'admin' and not u['disabled']]
                if len(active_admins) <= 1:
                    raise PermissionError('This is the last active admin; add another admin first.')
            if role is not None:
                user['role'] = role
            if name is not None and name.strip():
                user['name'] = name.strip()
            if disabled is not None:
                if disabled and not user['disabled']:
                    user['session_epoch'] += 1
                user['disabled'] = bool(disabled)
            if password is not None:
                if len(password) < MIN_PASSWORD:
                    raise ValueError(f'Password must be at least {MIN_PASSWORD} characters.')
                salt = secrets.token_bytes(16)
                user['salt'], user['hash'] = salt.hex(), _hash_password(password, salt)
                user['session_epoch'] += 1
            self._write(users)
        return user

    def verify(self, email: str, password: str) -> Optional[Dict[str, Any]]:
        user = self.get_by_email(email)
        if user is None:
            _hash_password(password or '', _DUMMY_SALT)  # same work either way: no timing hint
            return None
        candidate = _hash_password(password or '', bytes.fromhex(user['salt']))
        if not hmac.compare_digest(candidate, user['hash']) or user['disabled']:
            return None
        return user


_store: Optional[UserStore] = None


def get_store() -> UserStore:
    global _store
    if _store is None:
        default = Path(__file__).resolve().parent / 'data' / 'users.json'
        _store = UserStore(os.environ.get('GR_USERS_PATH') or default)
    return _store


def set_store(store: Optional[UserStore]) -> None:
    global _store
    _store = store


def bootstrap_admin(store: UserStore, env=os.environ) -> bool:
    """Create the first admin from GR_ADMIN_EMAIL / GR_ADMIN_PASSWORD, only if there are no users."""
    email, password = env.get('GR_ADMIN_EMAIL'), env.get('GR_ADMIN_PASSWORD')
    if store.count() or not email or not password:
        return False
    if len(password) < MIN_ADMIN_BOOTSTRAP_PASSWORD:
        log.error('GR_ADMIN_PASSWORD must be at least %d characters; first admin not created.',
                  MIN_ADMIN_BOOTSTRAP_PASSWORD)
        return False
    store.create_user(email, env.get('GR_ADMIN_NAME') or 'Administrator', 'admin', password)
    log.warning('Created the first admin user %s from environment variables.', email.strip().lower())
    return True


# -- sessions --------------------------------------------------------------------------------
def _sign(user_id: str, issued_at: int, epoch: int) -> str:
    return hmac.new(_SECRET, f'{user_id}|{issued_at}|{epoch}'.encode(), hashlib.sha256).hexdigest()


def make_session_value(user: Dict[str, Any], issued_at: Optional[int] = None) -> str:
    issued_at = int(time.time()) if issued_at is None else issued_at
    return f"{user['id']}|{issued_at}|{_sign(user['id'], issued_at, user['session_epoch'])}"


def read_session(value: Optional[str]) -> Optional[Dict[str, Any]]:
    try:
        user_id, issued, sig = (value or '').split('|')
        issued_at = int(issued)
    except ValueError:
        return None
    if not 0 <= time.time() - issued_at <= SESSION_SECONDS:
        return None
    user = get_store().get(user_id)
    if user is None or user['disabled']:
        return None
    if not hmac.compare_digest(sig, _sign(user_id, issued_at, user['session_epoch'])):
        return None
    return user


def actor_label(user: Dict[str, Any]) -> str:
    return f"{user['name']} <{user['email']}>"


# -- brute-force lockout ---------------------------------------------------------------------
_failures: Dict[str, List[float]] = {}
_fail_lock = threading.Lock()


def reset_lockouts() -> None:
    with _fail_lock:
        _failures.clear()


_MAX_TRACKED = 10_000  # bound memory: prune expired counters once this many keys exist


def client_ip(request: Request) -> str:
    """The caller's address. Railway's edge sets X-Real-IP to the client's IP; without it (local
    runs, tests) fall back to the socket peer."""
    real = (request.headers.get('x-real-ip') or '').strip()
    if real:
        return real[:64]
    return request.client.host if request.client else 'unknown'


def _lock_keys(email: str, ip: str) -> Dict[str, int]:
    return {f'pair:{email}|{ip}': LOCK_FAILURES, f'ip:{ip}': LOCK_IP_FAILURES,
            f'email:{email}': LOCK_EMAIL_FAILURES}


def _recent(key: str, cutoff: float) -> List[float]:
    hits = [t for t in _failures.get(key, []) if t > cutoff]
    if hits:
        _failures[key] = hits
    else:
        _failures.pop(key, None)
    return hits


def _is_locked(email: str, ip: str) -> bool:
    cutoff = time.time() - LOCK_SECONDS
    with _fail_lock:
        return any(len(_recent(key, cutoff)) >= limit for key, limit in _lock_keys(email, ip).items())


def _record_failure(email: str, ip: str) -> None:
    now = time.time()
    with _fail_lock:
        if len(_failures) >= _MAX_TRACKED:
            for key in list(_failures):
                _recent(key, now - LOCK_SECONDS)
        for key in _lock_keys(email, ip):
            _failures.setdefault(key, []).append(now)


def _clear_after_success(email: str, ip: str) -> None:
    # The address's own count stays: signing in to one's own account must not reset a
    # count built up by guessing other people's passwords.
    with _fail_lock:
        _failures.pop(f'pair:{email}|{ip}', None)
        _failures.pop(f'email:{email}', None)


# -- request helpers -------------------------------------------------------------------------
def _is_cross_site(request: Request) -> bool:
    origin = request.headers.get('origin')
    if not origin or origin == 'null':
        return bool(origin)  # "null" origins (sandboxed frames, file://) are refused
    host = request.headers.get('host', '')
    return re.sub(r'^[a-z][a-z0-9+.-]*://', '', origin.lower()).rstrip('/') != host.lower()


def _wants_html(request: Request) -> bool:
    return request.method == 'GET' and 'text/html' in request.headers.get('accept', '')


def safe_next(target: Optional[str]) -> str:
    target = target or '/'
    if not target.startswith('/') or target.startswith('//') or target.startswith('/\\'):
        return '/'
    return target


async def auth_middleware(request: Request, call_next):
    authorization = request.headers.get('authorization')
    if authorization is not None:
        # AutoCAD add-in. A browser never adds this header on its own, so no cross-site check.
        scheme, _, key = authorization.partition(' ')
        user = get_store().find_by_api_key(key.strip()) if scheme.lower() == 'bearer' else None
        if user is None:
            return JSONResponse({'detail': 'Invalid or revoked AutoCAD access key. Create a new one on '
                                           'the website under Account, then run GRLOGIN in AutoCAD.'},
                                status_code=401)
        request.state.user, request.state.auth_method = user, 'api_key'
        return await call_next(request)
    if request.method not in SAFE_METHODS and _is_cross_site(request):
        return JSONResponse({'detail': 'Cross-site request refused.'}, status_code=403)
    request.state.user = read_session(request.cookies.get(COOKIE))
    request.state.auth_method = 'session' if request.state.user else None
    if request.url.path in PUBLIC_PATHS or request.state.user is not None:
        return await call_next(request)
    if _wants_html(request):
        nxt = request.url.path + (f'?{request.url.query}' if request.url.query else '')
        from urllib.parse import quote
        return RedirectResponse(f'/login?next={quote(nxt, safe="")}', status_code=303)
    return JSONResponse({'detail': 'Login required.'}, status_code=401)


def current_user(request: Request) -> Dict[str, Any]:
    user = getattr(request.state, 'user', None)
    if user is None:
        raise HTTPException(401, 'Login required.')
    return user


def session_user(request: Request) -> Dict[str, Any]:
    """Like current_user, but refuses AutoCAD keys: for managing users and keys."""
    user = current_user(request)
    if getattr(request.state, 'auth_method', None) != 'session':
        raise HTTPException(403, 'Sign in on the website to do this; an AutoCAD key cannot.')
    return user


def require_roles(*roles: str):
    def dependency(user: Dict[str, Any] = Depends(current_user)) -> Dict[str, Any]:
        if user['role'] not in roles:
            raise HTTPException(403, f'This needs the {" or ".join(roles)} role.')
        return user
    return dependency


# -- pages and API ---------------------------------------------------------------------------
router = APIRouter(tags=['Login and users'])

_STYLE = ("*{box-sizing:border-box}body{margin:0;background:#f4f5f6;color:#20252a;font-family:system-ui,sans-serif}"
          ".box{max-width:420px;margin:10vh auto;background:#fff;border:1px solid #d6dce1;border-radius:12px;padding:32px;"
          "box-shadow:0 2px 8px #00000008}"
          ".brand{color:#71501c;font-size:13px;letter-spacing:.08em}h1{font-size:24px;margin:8px 0 24px}"
          "label{display:block;font-size:14px;margin:14px 0;color:#424b54}"
          "input,select{display:block;width:100%;padding:11px;border:1px solid #aab4bd;border-radius:6px;"
          "background:#fff;color:#20252a;margin-top:8px;font:inherit}"
          "input:focus,select:focus,button:focus-visible{outline:2px solid #2b709e;outline-offset:2px}"
          "button{margin-top:18px;width:100%;padding:12px;border:0;border-radius:7px;cursor:pointer;"
          "background:#e8cc97;color:#292115;font-weight:bold;font-size:15px}button:disabled{opacity:.4;cursor:default}"
          ".err{background:#fdecec;border:1px solid #d9a0a0;color:#7a1f1f;padding:10px 12px;border-radius:6px;margin-bottom:8px}"
          ".hint{color:#424b54;font-size:13px;line-height:1.5}")


def _login_page(message: str = '', email: str = '', nxt: str = '/') -> str:
    setup = ''
    if get_store().count() == 0:
        setup = ("<p class='hint'>No users exist yet. Set GR_ADMIN_EMAIL and GR_ADMIN_PASSWORD on the "
                 "server and restart it to create the first admin.</p>")
    err = f"<div class='err' role='alert'>{html.escape(message)}</div>" if message else ''
    from urllib.parse import quote
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>Sign in · Golden Rock Stone AI</title>{pwa.HEAD}"
            f"<style>{_STYLE}</style></head><body><main class='box'><div class='brand'>GOLDEN ROCK · "
            f"ENGINEERING WORKSPACE</div><h1>Sign in</h1>{err}{setup}"
            f"<form method='post' action='/login?next={html.escape(quote(safe_next(nxt), safe='/'))}'>"
            f"<label>Email<input name='email' type='email' autocomplete='username' required autofocus "
            f"value='{html.escape(email)}'></label><label>Password<input name='password' type='password' "
            f"autocomplete='current-password' required></label><button type='submit'>Sign in</button>"
            f"</form></main></body></html>")


@router.get('/login', response_class=HTMLResponse, include_in_schema=False)
def login_form(request: Request, next: str = '/'):
    if getattr(request.state, 'user', None):
        return RedirectResponse(safe_next(next), status_code=303)
    return HTMLResponse(_login_page(nxt=next))


@router.post('/login', include_in_schema=False)
def login(request: Request, email: str = Form(''), password: str = Form(''), next: str = '/'):
    key, ip = email.strip().lower(), client_ip(request)
    if _is_locked(key, ip):
        return HTMLResponse(_login_page('Too many failed attempts. Try again in 15 minutes.', email, next),
                            status_code=429)
    user = get_store().verify(key, password)
    if user is None:
        _record_failure(key, ip)
        return HTMLResponse(_login_page('Incorrect email or password.', email, next), status_code=401)
    _clear_after_success(key, ip)
    response = RedirectResponse(safe_next(next), status_code=303)
    secure = request.url.scheme == 'https' or request.headers.get('x-forwarded-proto', '') == 'https'
    response.set_cookie(COOKIE, make_session_value(user), max_age=SESSION_SECONDS, httponly=True,
                        samesite='lax', secure=secure, path='/')
    return response


@router.post('/logout', include_in_schema=False)
def logout():
    response = RedirectResponse('/login', status_code=303)
    response.delete_cookie(COOKIE, path='/')
    return response


@router.get('/api/auth/me')
def me(user: Dict[str, Any] = Depends(current_user)):
    return UserStore.public(user)


class NewUser(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    name: str = Field(min_length=1, max_length=120)
    role: Literal['engineer', 'reviewer', 'admin']
    password: str = Field(min_length=MIN_PASSWORD, max_length=200)


class UserChange(BaseModel):
    name: Optional[str] = Field(default=None, max_length=120)
    role: Optional[Literal['engineer', 'reviewer', 'admin']] = None
    disabled: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=MIN_PASSWORD, max_length=200)


def require_admin_session(user: Dict[str, Any] = Depends(session_user)) -> Dict[str, Any]:
    if user['role'] != 'admin':
        raise HTTPException(403, 'This needs the admin role.')
    return user


@router.get('/api/auth/users')
def list_users(_: Dict[str, Any] = Depends(require_admin_session)):
    return get_store().list_users()


@router.post('/api/auth/users', status_code=201)
def create_user(body: NewUser, _: Dict[str, Any] = Depends(require_admin_session)):
    try:
        return UserStore.public(get_store().create_user(body.email, body.name, body.role, body.password))
    except KeyError as exc:
        raise HTTPException(409, str(exc.args[0])) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.patch('/api/auth/users/{user_id}')
def change_user(user_id: str, body: UserChange, _: Dict[str, Any] = Depends(require_admin_session)):
    try:
        user = get_store().update_user(user_id, **body.model_dump(exclude_none=True))
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return UserStore.public(user)


@router.get('/api/auth/api-key')
def api_key_status(user: Dict[str, Any] = Depends(session_user)):
    user = get_store().get(user['id'])
    return {'active': bool(user.get('api_key_hash')), 'prefix': user.get('api_key_prefix'),
            'created_at': user.get('api_key_created_at')}


@router.post('/api/auth/api-key', status_code=201)
def create_api_key(user: Dict[str, Any] = Depends(session_user)):
    key = get_store().create_api_key(user['id'])
    return {'key': key, 'note': 'Copy this now: it is shown only once. In AutoCAD run GRLOGIN and paste it.'}


@router.delete('/api/auth/api-key')
def revoke_api_key(user: Dict[str, Any] = Depends(session_user)):
    get_store().revoke_api_key(user['id'])
    return {'active': False}


_ACCOUNT_PAGE = """<!doctype html><html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'><title>Account · Golden Rock Stone AI</title>PWA_HEAD
<style>STYLE .box{max-width:640px} code{display:block;word-break:break-all;background:#f6f1e6;border:1px solid #d6c8a8;
padding:12px;border-radius:6px;margin:10px 0;font-size:14px} a{color:#71501c} #msg{min-height:22px;color:#75500d}
.row{display:flex;gap:10px} .row button{width:auto;padding:10px 16px}</style></head><body><main class='box'>
<div class='brand'>GOLDEN ROCK · ENGINEERING WORKSPACE</div><h1>Account</h1><p><a href='/'>← Back to workspace</a></p>
<p class='hint'>Signed in as <strong id='who'></strong></p>
<h2 style='font-size:18px;margin-top:28px'>AutoCAD access key</h2>
<p class='hint'>The GoldenRockBridge add-in uses this personal key to reach the website as you, so GRWALL,
GRDETAILS and GRSHOPPDF can pull your last calculated plan. In AutoCAD run <strong>GRLOGIN</strong> and paste it.
Creating a new key stops the old one working.</p>
<p id='status' class='hint'></p><code id='key' hidden></code><p id='msg' role='status'></p>
<div class='row'><button id='create' type='button'>Create AutoCAD key</button>
<button id='revoke' type='button'>Revoke key</button></div></main>
<script>
const $=id=>document.getElementById(id), msg=t=>$('msg').textContent=t;
async function api(url,method='GET'){const r=await fetch(url,{method});if(r.status===401){location.href='/login?next=/account';return null;}
 const b=await r.json().catch(()=>({}));if(!r.ok)throw Error(b.detail||'Request failed');return b;}
async function load(){const me=await api('/api/auth/me');if(!me)return;$('who').textContent=me.name+' ('+me.role+')';
 const s=await api('/api/auth/api-key');$('status').textContent=s.active?('Active key starting '+s.prefix+'… created '+s.created_at):'No AutoCAD key yet.';
 $('revoke').disabled=!s.active;}
$('create').onclick=async()=>{try{const r=await api('/api/auth/api-key','POST');$('key').hidden=false;$('key').textContent=r.key;msg(r.note);load();}catch(e){msg(e.message);}};
$('revoke').onclick=async()=>{try{await api('/api/auth/api-key','DELETE');$('key').hidden=true;msg('Key revoked. The add-in will need a new key.');load();}catch(e){msg(e.message);}};
load().catch(e=>msg(e.message));
</script></body></html>"""


@router.get('/account', response_class=HTMLResponse, include_in_schema=False)
def account_page(_: Dict[str, Any] = Depends(session_user)):
    return HTMLResponse(pwa.add_head(_ACCOUNT_PAGE.replace('STYLE', _STYLE)))


_ADMIN_PAGE = """<!doctype html><html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'><title>Users · Golden Rock Stone AI</title>PWA_HEAD
<style>STYLE .box{max-width:900px;margin:5vh auto} table{width:100%;border-collapse:collapse;font-size:14px}
td,th{border-bottom:1px solid #dce1e5;padding:8px;text-align:left} td select,td button{margin:0;width:auto;padding:6px 10px}
.row{display:grid;grid-template-columns:repeat(4,1fr);gap:10px} .row button{margin-top:36px} a{color:#71501c}
#msg{min-height:22px;color:#75500d}</style></head><body><main class='box'>
<div class='brand'>GOLDEN ROCK · ENGINEERING WORKSPACE</div><h1>Users</h1><p><a href='/'>← Back to workspace</a></p>
<p id='msg' role='status'></p><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th></th></tr></thead>
<tbody id='users'></tbody></table><h2 style='margin-top:32px;font-size:18px'>Add user</h2>
<form id='add' class='row'><label>Name<input name='name' required></label><label>Email<input name='email' type='email' required></label>
<label>Role<select name='role'><option>engineer</option><option>reviewer</option><option>admin</option></select></label>
<label>Starting password<input name='password' type='password' minlength='10' required></label>
<button type='submit'>Add user</button></form>
<p class='hint'>Engineers use the workspace. Reviewers can also approve and revoke GRES shop drawings. Admins can also manage users.</p></main>
<script>
const $=id=>document.getElementById(id), msg=t=>$('msg').textContent=t;
async function api(url,opts={}){const r=await fetch(url,{headers:{'Content-Type':'application/json'},...opts});
 if(r.status===401){location.href='/login?next=/admin/users';return null;}const b=await r.json().catch(()=>({}));
 if(!r.ok)throw Error(typeof b.detail==='string'?b.detail:JSON.stringify(b.detail||b));return b;}
function cell(tr,text){const td=document.createElement('td');td.textContent=text;tr.append(td);return td;}
async function load(){const users=await api('/api/auth/users');if(!users)return;const tb=$('users');tb.replaceChildren();
 for(const u of users){const tr=document.createElement('tr');cell(tr,u.name);cell(tr,u.email);
  const sel=document.createElement('select');for(const r of ['engineer','reviewer','admin']){const o=new Option(r,r,false,r===u.role);sel.append(o);}
  sel.onchange=()=>save(u.id,{role:sel.value});cell(tr,'').append(sel);cell(tr,u.disabled?'Disabled':'Active');
  const b=document.createElement('button');b.textContent=u.disabled?'Enable':'Disable';b.onclick=()=>save(u.id,{disabled:!u.disabled});
  const p=document.createElement('button');p.textContent='Reset password';p.onclick=()=>{const pw=prompt('New password for '+u.email+' (10+ characters)');if(pw)save(u.id,{password:pw});};
  const td=cell(tr,'');td.append(b,' ',p);tb.append(tr);}}
async function save(id,change){try{await api('/api/auth/users/'+encodeURIComponent(id),{method:'PATCH',body:JSON.stringify(change)});msg('Saved.');}catch(e){msg(e.message);}load();}
$('add').onsubmit=async e=>{e.preventDefault();const f=Object.fromEntries(new FormData(e.target));
 try{await api('/api/auth/users',{method:'POST',body:JSON.stringify(f)});e.target.reset();msg('User added.');load();}catch(err){msg(err.message);}};
load().catch(e=>msg(e.message));
</script></body></html>"""


@router.get('/admin/users', response_class=HTMLResponse, include_in_schema=False)
def admin_users_page(_: Dict[str, Any] = Depends(require_admin_session)):
    return HTMLResponse(pwa.add_head(_ADMIN_PAGE.replace('STYLE', _STYLE)))


def user_bar(user: Dict[str, Any]) -> str:
    """Small signed-in bar injected into the workspace header."""
    admin = "<a href='/admin/users' style='color:#71501c'>Users</a>" if user['role'] == 'admin' else ''
    return ("<div style='display:flex;gap:14px;justify-content:flex-end;align-items:center;font-size:14px;"
            "color:#424b54'>"
            f"<span>{html.escape(user['name'])} · {html.escape(user['role'])}</span>"
            f"<a href='/account' style='color:#71501c'>Account</a>{admin}"
            "<form method='post' action='/logout' style='margin:0'><button type='submit' "
            "style='padding:6px 12px'>Sign out</button></form></div>")
