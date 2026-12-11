"""Authentication, lockout, CAPTCHA, password, avatar, email verification, and JWT lifecycle tests."""

import io
import os
import re

import pytest
from PIL import Image

from config import ProductionConfig
from models import db
from models.user import User
from services.mail_service import mail
from utils.jwt_auth import generate_signed_token


def _solve_captcha_for_client(client) -> str:
    res = client.get('/auth/refresh-captcha')
    q = res.get_json()['question']
    m = re.search(r'(\d+)\s*([+\-*])\s*(\d+)', q)
    assert m is not None
    a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
    if op == '+':
        return str(a + b)
    if op == '-':
        return str(a - b)
    return str(a * b)


def test_register_login_and_email_verification_web(app, client):
    ans = _solve_captcha_for_client(client)
    with mail.record_messages() as outbox:
        resp = client.post(
            '/auth/register',
            data={
                'username': 'maya_k',
                'email': 'maya@example.com',
                'bank_name': 'ICICI',
                'currency': 'INR',
                'password': 'StrongPassword!99',
                'confirm_password': 'StrongPassword!99',
                'security_answer': ans,
            },
            follow_redirects=False,
        )
        assert resp.status_code == 302
        assert len(outbox) == 1
        assert 'Verify your Expense Tracker' in outbox[0].subject

    with app.app_context():
        user = User.query.filter_by(email='maya@example.com').first()
        assert user is not None
        assert user.email_verified is False
        token = generate_signed_token('verify-email', user.id, user.email)

    verify_resp = client.get(f'/auth/verify-email/{token}', follow_redirects=True)
    assert verify_resp.status_code == 200
    assert b'Email verified for maya_k' in verify_resp.data

    with app.app_context():
        user = User.query.filter_by(email='maya@example.com').first()
        assert user.email_verified is True

    # Login
    ans = _solve_captcha_for_client(client)
    login_resp = client.post(
        '/auth/login',
        data={
            'email': 'maya@example.com',
            'password': 'StrongPassword!99',
            'security_answer': ans,
        },
        follow_redirects=True,
    )
    assert login_resp.status_code == 200
    assert b'Welcome back, maya_k' in login_resp.data


def test_password_strength_10_chars_and_common_blocklist(app, client):
    for bad_pw in ['Short!1', 'password123', 'StrongLower123']:
        ans = _solve_captcha_for_client(client)
        r = client.post(
            '/auth/register',
            data={
                'username': 'pw_tester',
                'email': 'pwtest@example.com',
                'bank_name': 'Axis',
                'currency': 'USD',
                'password': bad_pw,
                'confirm_password': bad_pw,
                'security_answer': ans,
            },
            follow_redirects=True,
        )
        assert r.status_code == 200
        with app.app_context():
            assert User.query.filter_by(email='pwtest@example.com').first() is None


def test_server_side_lockout_survives_cleared_cookies(app, client, user_factory):
    user_factory(username='lock_user', email='lock@example.com', password='ValidPassword!123')

    for i in range(5):
        fresh = app.test_client()
        ans = _solve_captcha_for_client(fresh)
        fresh.post(
            '/auth/login',
            data={'email': 'lock@example.com', 'password': 'WrongPassword!1', 'security_answer': ans},
        )

    fresh_final = app.test_client()
    ans = _solve_captcha_for_client(fresh_final)
    locked_resp = fresh_final.post(
        '/auth/login',
        data={'email': 'lock@example.com', 'password': 'ValidPassword!123', 'security_answer': ans},
    )
    assert locked_resp.status_code == 429
    assert b'Too many failed login attempts' in locked_resp.data


def test_logout_and_logout_all_require_post_and_auth(client, user_factory):
    assert client.post('/auth/logout').status_code == 302
    assert client.post('/auth/logout-all').status_code == 302
    assert client.get('/auth/logout').status_code == 405
    assert client.get('/auth/logout-all').status_code == 405

    user_factory(username='post_out', email='postout@example.com', password='ValidPassword!123')
    ans = _solve_captcha_for_client(client)
    client.post(
        '/auth/login',
        data={'email': 'postout@example.com', 'password': 'ValidPassword!123', 'security_answer': ans},
    )
    res = client.post('/auth/logout-all', follow_redirects=True)
    assert res.status_code == 200
    assert b'Logged out of all accounts' in res.data


def test_forgot_and_reset_password_flow(app, client, user_factory):
    user = user_factory(username='reset_u', email='reset@example.com', password='OldPassword!123')

    with mail.record_messages() as outbox:
        r = client.post('/auth/forgot-password', data={'email': 'reset@example.com'}, follow_redirects=True)
        assert r.status_code == 200
        assert len(outbox) == 1
        assert 'Reset your Expense Tracker password' in outbox[0].subject

    with app.app_context():
        token = generate_signed_token('reset-password', user.id, user.email)

    reset_r = client.post(
        f'/auth/reset-password/{token}',
        data={'password': 'BrandNewPassword!2026', 'confirm_password': 'BrandNewPassword!2026'},
        follow_redirects=True,
    )
    assert reset_r.status_code == 200
    assert b'Your password has been reset' in reset_r.data

    # Login with new password via JWT API
    api_login = client.post(
        '/api/v1/auth/login',
        json={'email': 'reset@example.com', 'password': 'BrandNewPassword!2026'},
    )
    assert api_login.status_code == 200
    assert 'access_token' in api_login.get_json()


def test_jwt_lifecycle_refresh_and_logout_revocation(app, client):
    reg = client.post(
        '/api/v1/auth/register',
        json={
            'username': 'jwt_user',
            'email': 'jwt@example.com',
            'password': 'JwtPassword!2026',
            'currency': 'USD',
            'bank_name': 'Mercury',
        },
    )
    assert reg.status_code == 201
    data = reg.get_json()
    access1 = data['access_token']
    refresh1 = data['refresh_token']

    me = client.get('/api/v1/auth/me', headers={'Authorization': f'Bearer {access1}'})
    assert me.status_code == 200
    assert me.get_json()['user']['username'] == 'jwt_user'

    # Refresh rotates tokens and revokes refresh1
    ref = client.post('/api/v1/auth/refresh', json={'refresh_token': refresh1})
    assert ref.status_code == 200
    access2 = ref.get_json()['access_token']
    refresh2 = ref.get_json()['refresh_token']
    assert access2 != access1

    reuse = client.post('/api/v1/auth/refresh', json={'refresh_token': refresh1})
    assert reuse.status_code == 401

    # Logout revokes access2 and refresh2
    out = client.post(
        '/api/v1/auth/logout',
        headers={'Authorization': f'Bearer {access2}'},
        json={'refresh_token': refresh2},
    )
    assert out.status_code == 200

    blocked = client.get('/api/v1/auth/me', headers={'Authorization': f'Bearer {access2}'})
    assert blocked.status_code == 401


def test_avatar_upload_pillow_reencode_and_svg_blocked(app, client, user_factory):
    user = user_factory(username='ava_user', email='ava@example.com', password='ValidPassword!123')
    ans = _solve_captcha_for_client(client)
    client.post('/auth/login', data={'email': 'ava@example.com', 'password': 'ValidPassword!123', 'security_answer': ans})

    # SVG must be blocked
    svg_resp = client.post(
        '/auth/profile',
        data={
            'username': 'ava_user',
            'email': 'ava@example.com',
            'currency': 'USD',
            'bank_name': 'HDFC',
            'avatar_file': (io.BytesIO(b'<svg><script>alert(1)</script></svg>'), 'evil.svg'),
        },
        content_type='multipart/form-data',
        follow_redirects=True,
    )
    assert b'SVG uploads are blocked' in svg_resp.data

    # Valid JPEG re-encoded to UUID PNG
    buf = io.BytesIO()
    Image.new('RGB', (40, 40), color=(99, 102, 241)).save(buf, format='JPEG')
    buf.seek(0)
    ok_resp = client.post(
        '/auth/profile',
        data={
            'username': 'ava_user',
            'email': 'ava@example.com',
            'currency': 'USD',
            'bank_name': 'HDFC',
            'avatar_file': (buf, 'photo.jpg'),
        },
        content_type='multipart/form-data',
        follow_redirects=True,
    )
    assert ok_resp.status_code == 200
    with app.app_context():
        refreshed = db.session.get(User, user.id)
        assert refreshed.profile_pic.startswith('uploads/avatars/')
        assert refreshed.profile_pic.endswith('.png')
        dest = os.path.join(app.config['AVATAR_UPLOAD_DIR'], os.path.basename(refreshed.profile_pic))
        assert os.path.isfile(dest)


def test_csp_nonce_headers_and_prod_secret_validation(app, client):
    resp = client.get('/auth/login')
    assert resp.status_code == 200
    csp = resp.headers.get('Content-Security-Policy', '')
    assert "'nonce-" in csp
    assert "'unsafe-inline'" not in csp.split('script-src')[1].split(';')[0]
    assert b'cdn.jsdelivr.net' not in resp.data
    assert b'fonts.googleapis.com' not in resp.data

    with pytest.raises(RuntimeError):
        ProductionConfig.validate()


def test_spa_routes_and_built_assets_served_with_nonce(client):
    landing = client.get('/')
    assert landing.status_code == 200
    assert b'nonce="' in landing.data
    # Verify any Vite asset link resolves cleanly with 200
    m = re.search(rb'src="(/assets/[^"]+)"', landing.data)
    if m:
        asset_path = m.group(1).decode('utf-8')
        asset_res = client.get(asset_path)
        assert asset_res.status_code == 200
