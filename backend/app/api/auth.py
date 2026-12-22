import hashlib
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.errors import UniqueViolation
from pwdlib import PasswordHash
from pydantic import BaseModel, Field, field_validator

router = APIRouter(prefix='/auth', tags=['accounts'])
password_hash = PasswordHash.recommended()
DUMMY_HASH = password_hash.hash('not-an-account-password')


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator('email')
    @classmethod
    def email_value(cls, v):
        v = v.strip().lower()
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', v):
            raise ValueError('Email không hợp lệ.')
        return v


class Registration(Login):
    password: str = Field(min_length=12, max_length=128)
    name: str = Field(min_length=1, max_length=100)

    @field_validator('name')
    @classmethod
    def clean_name(cls, v):
        if not v.strip():
            raise ValueError('Vui lòng nhập tên.')
        return v.strip()


def public_user(row):
    return {k: row[k] for k in ('id', 'email', 'name', 'role')}


def clear_session_cookie(response: Response, *, secure: bool = False):
    response.delete_cookie('library_session', path='/', httponly=True, samesite='strict', secure=secure)


def expired_session(*, secure: bool = False):
    expired_cookie = Response()
    clear_session_cookie(expired_cookie, secure=secure)
    return HTTPException(401, 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.',
                         headers={'Set-Cookie': expired_cookie.headers['set-cookie']})


def tab_session(token):
    return hashlib.sha256(b'library-tab:' + token.encode()).hexdigest()


def request_token(request):
    token = request.cookies.get('library_session')
    expected = request.headers.get('X-Library-Session')
    if expected is not None and (not token or expected != tab_session(token)):
        # The cookie can now belong to another tab. Leave that login intact.
        raise HTTPException(401, 'Phiên của tab này đã thay đổi. Vui lòng tải lại trang.')
    return token


def optional_user(request: Request):
    token = request_token(request)
    if token is None:
        return None
    secure = request.app.state.settings.secure_cookies
    query = (
        'SELECT u.*,s.token_hash AS _session_token_hash FROM users u '
        'JOIN sessions s ON s.user_id=u.id '
        'WHERE s.token_hash=? AND s.expires_at>? AND u.active=TRUE'
    )
    params = (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))
    store = getattr(request.app.state, 'store', None)
    if (
        getattr(store, 'postgres', False)
        and hasattr(store, 'query_one')
        and getattr(request.app.state.db, '__self__', None) is store
    ):
        row = store.query_one(query, params)
    else:
        with request.app.state.db() as db:
            row = db.execute(query, params).fetchone()
    if not row:
        raise expired_session(secure=secure)
    user = dict(row)
    user['_secure_cookies'] = secure
    return user


OptionalUser = Annotated[dict | None, Depends(optional_user)]


def require_user(user: OptionalUser):
    if not user:
        raise HTTPException(401, 'Vui lòng đăng nhập.')
    return user


CurrentUser = Annotated[dict, Depends(require_user)]


VALID_ROLES = frozenset({'reader', 'librarian', 'admin'})
STAFF_ROLES = frozenset({'admin', 'librarian'})


def require_staff(user: CurrentUser):
    if user['role'] not in STAFF_ROLES:
        raise HTTPException(403, 'Chỉ quản trị viên hoặc thủ thư được thực hiện thao tác này.')
    return user


StaffUser = Annotated[dict, Depends(require_staff)]


def require_admin(user: CurrentUser):
    if user['role'] != 'admin':
        raise HTTPException(403, 'Chỉ quản trị viên được thực hiện thao tác này.')
    return user


AdminUser = Annotated[dict, Depends(require_admin)]


def ensure_current_account(db, user, *, lock=True):
    if lock and not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    row_lock = ' FOR NO KEY UPDATE' if (lock and getattr(db, 'postgres', False)) else ''
    if not db.execute('SELECT id FROM users WHERE id=? AND password_hash=? AND active=TRUE' + row_lock, (user['id'], user['password_hash'])).fetchone():
        raise HTTPException(409, 'Tài khoản đã thay đổi trong khi xử lý. Vui lòng đăng nhập lại.')
    session_lock = ' FOR SHARE' if (lock and getattr(db, 'postgres', False)) else ''
    if '_session_token_hash' in user and not db.execute('SELECT 1 FROM sessions WHERE token_hash=? AND user_id=? AND expires_at>?' + session_lock,
            (user['_session_token_hash'], user['id'], int(time.time()))).fetchone():
        raise expired_session(secure=bool(user.get('_secure_cookies', False)))


_DEFAULT_ENSURE_CURRENT_ACCOUNT = ensure_current_account


def read_database(request):
    store = getattr(request.app.state, 'store', None)
    if (
        getattr(store, 'postgres', False)
        and getattr(request.app.state.db, '__self__', None) is store
    ):
        return store.connect(read_only=True)
    return request.app.state.db()


@contextmanager
def staff_database(request, user, *, write=False, roles=('admin', 'librarian')):
    allowed = tuple(roles)
    placeholders = ','.join('?' for _ in allowed)
    db_ctx = request.app.state.db() if write else read_database(request)
    with db_ctx as db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        if (not write and getattr(db, 'postgres', False) and '_session_token_hash' in user
                and ensure_current_account is _DEFAULT_ENSURE_CURRENT_ACCOUNT):
            # Recheck account, session and role against the same PostgreSQL snapshot.
            row = db.execute(
                'SELECT u.role, EXISTS (SELECT 1 FROM sessions s WHERE s.user_id=u.id '
                'AND s.token_hash=? AND s.expires_at>?) AS session_valid '
                'FROM users u WHERE u.id=? AND u.password_hash=? AND u.active=TRUE',
                (user['_session_token_hash'], int(time.time()), user['id'], user['password_hash']),
            ).fetchone()
            if not row:
                raise HTTPException(409, 'Tài khoản đã thay đổi trong khi xử lý. Vui lòng đăng nhập lại.')
            if not row['session_valid']:
                raise expired_session(secure=bool(user.get('_secure_cookies', False)))
        else:
            if write or ensure_current_account is not _DEFAULT_ENSURE_CURRENT_ACCOUNT:
                ensure_current_account(db, user)
            else:
                ensure_current_account(db, user, lock=False)
            row = db.execute(f'SELECT role FROM users WHERE id=? AND role IN ({placeholders})', (user['id'], *allowed)).fetchone()
        if not row or row['role'] not in allowed:
            message = (
                'Chỉ quản trị viên được thực hiện thao tác này.'
                if allowed == ('admin',)
                else 'Chỉ quản trị viên hoặc thủ thư được thực hiện thao tác này.'
            )
            raise HTTPException(403, message)
        user['role'] = row['role']
        yield db


@contextmanager
def admin_database(request, user, *, write=False):
    with staff_database(request, user, write=write, roles=('admin',)) as db:
        yield db


MAX_SESSIONS_PER_USER = 10


def start_session(request, response, user_id, expected_hash):
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    now = int(time.time())
    with request.app.state.db() as db:
        ensure_current_account(db, {'id': user_id, 'password_hash': expected_hash})
        db.execute('DELETE FROM sessions WHERE expires_at<=?', (now,))
        db.execute('INSERT INTO sessions(token_hash,user_id,expires_at) VALUES (?,?,?)', (token_hash, user_id, now + 86400 * 7))
        # Cap active concurrent sessions per account without evicting the newly inserted session on ties.
        order = 'issued_order' if getattr(db, 'postgres', False) else 'rowid'
        db.execute(
            f'''DELETE FROM sessions WHERE user_id=? AND token_hash<>? AND token_hash NOT IN (
                   SELECT token_hash FROM sessions WHERE user_id=?
                   ORDER BY expires_at DESC, (token_hash = ?) DESC, {order} DESC LIMIT ?
               )''',
            (user_id, token_hash, user_id, token_hash, MAX_SESSIONS_PER_USER),
        )
    response.set_cookie('library_session', token, httponly=True, secure=request.app.state.settings.secure_cookies,
                        samesite='strict', max_age=86400 * 7, path='/')
    response.headers['X-Library-Session'] = tab_session(token)


@router.post('/register', status_code=201)
def register(body: Registration, request: Request, response: Response):
    hashed = password_hash.hash(body.password)
    try:
        with request.app.state.db() as db:
            cursor = db.execute('INSERT INTO users(email,name,password_hash) VALUES (?,?,?) RETURNING *', (body.email, body.name, hashed))
            user = public_user(cursor.fetchone())
    except (sqlite3.IntegrityError, UniqueViolation):
        raise HTTPException(409, 'Không thể đăng ký email này. Hãy đăng nhập hoặc dùng email khác.')
    start_session(request, response, user['id'], hashed)
    return {'user': user}


@router.post('/login')
def login(body: Login, request: Request, response: Response):
    with request.app.state.db() as db:
        user = db.execute('SELECT * FROM users WHERE email=?', (body.email,)).fetchone()
    valid = password_hash.verify(body.password, user['password_hash'] if user else DUMMY_HASH)
    if not user or not valid or not user['active']:
        raise HTTPException(401, 'Email hoặc mật khẩu không đúng.')
    start_session(request, response, user['id'], user['password_hash'])
    return {'user': public_user(user)}


@router.get('/me')
def me(request: Request, response: Response, user: CurrentUser):
    response.headers['X-Library-Session'] = tab_session(request.cookies['library_session'])
    return {'user': public_user(user)}


@router.post('/logout')
def logout(request: Request, response: Response):
    token = request_token(request) or ''
    if token:
        with request.app.state.db() as db:
            db.execute('DELETE FROM sessions WHERE token_hash=?', (hashlib.sha256(token.encode()).hexdigest(),))
    clear_session_cookie(response, secure=request.app.state.settings.secure_cookies)
    return {'ok': True}


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


@router.post('/password')
def change_password(body: PasswordChange, request: Request, response: Response, user: CurrentUser):
    if not password_hash.verify(body.current_password, user['password_hash']):
        raise HTTPException(400, 'Mật khẩu hiện tại không đúng.')
    hashed = password_hash.hash(body.new_password)
    with request.app.state.db() as db:
        ensure_current_account(db, user)
        db.execute('UPDATE users SET password_hash=? WHERE id=?', (hashed, user['id']))
        db.execute('DELETE FROM sessions WHERE user_id=?', (user['id'],))
    start_session(request, response, user['id'], hashed)
    return {'ok': True}


class DeleteAccount(BaseModel):
    password: str = Field(max_length=128)


@router.delete('/me')
def delete_account(body: DeleteAccount, request: Request, response: Response, user: CurrentUser):
    if not password_hash.verify(body.password, user['password_hash']):
        raise HTTPException(400, 'Mật khẩu không đúng.')
    if user['role'] in STAFF_ROLES:
        raise HTTPException(409, 'Không thể tự xóa tài khoản cán bộ hoặc quản trị qua giao diện.')
    with request.app.state.db() as db:
        ensure_current_account(db, user)
        if db.execute("SELECT 1 FROM renewals WHERE user_id=? AND state IN ('pending','uncertain')", (user['id'],)).fetchone():
            raise HTTPException(409, 'Có giao dịch gia hạn cần đối soát. Vui lòng xử lý với thư viện trước khi xóa tài khoản; bạn vẫn có thể xóa lịch sử chat.')
        if db.execute("SELECT 1 FROM catalog_loans WHERE user_id=? AND status='checked_out'", (user['id'],)).fetchone():
            raise HTTPException(409, 'Bạn đang có tài liệu giấy chưa trả. Vui lòng trả sách tại thư viện trước khi xóa tài khoản; bạn vẫn có thể xóa lịch sử chat.')
        if db.execute("SELECT 1 FROM catalog_loans WHERE user_id=? AND fee_status='unpaid'", (user['id'],)).fetchone():
            raise HTTPException(409, 'Bạn còn phí trễ hạn chưa đóng. Vui lòng đóng phí tại quầy thư viện trước khi xóa tài khoản; bạn vẫn có thể xóa lịch sử chat.')
        if not db.execute("DELETE FROM users WHERE id=? AND role='reader'", (user['id'],)).rowcount:
            raise HTTPException(409, 'Tài khoản đã thay đổi. Không thể xóa tài khoản này.')
    clear_session_cookie(response, secure=request.app.state.settings.secure_cookies)
    return {'ok': True}
