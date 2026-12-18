"""Comprehensive security, edge-case financial precision, caching, and web-flow tests."""

import re
from datetime import date, datetime, timezone

from app import create_app
from models import db
from models.user import User
from routes.auth_routes import _is_safe_redirect
from services.budget_service import BudgetService
from services.dashboard_service import DashboardService
from services.mail_service import mail
from utils.cache import cache_store
from utils.finance import round_money, sanitize_spreadsheet_cell, subtract_months
from utils.security import validate_password_complexity


def _solve_and_login_web(client, email: str, password: str):
    return client.post('/auth/login', data={'email': email, 'password': password}, follow_redirects=False)


def test_security_helpers_redirects_passwords_and_spreadsheet_injection():
    assert _is_safe_redirect('/dashboard') is True
    assert _is_safe_redirect('/expenses/?category=Food') is True
    assert _is_safe_redirect('https://evil.com') is False
    assert _is_safe_redirect('//evil.com') is False
    assert _is_safe_redirect('/\\evil.com') is False
    assert _is_safe_redirect('/dash\nboard') is False
    assert _is_safe_redirect('') is False

    # Dash/plus/tilde symbols aligned across frontend JS and backend Python
    assert validate_password_complexity('ValidPass-2026') is None
    assert validate_password_complexity('ValidPass+2026') is None
    assert validate_password_complexity('ValidPass 2026') is not None
    assert validate_password_complexity('short!1') is not None

    # Formula injection with leading space/tab/CR/LF
    assert sanitize_spreadsheet_cell('=SUM(A1)') == "'=SUM(A1)"
    assert sanitize_spreadsheet_cell(' =CMD|calc') == "' =CMD|calc"
    assert sanitize_spreadsheet_cell('\t+1+1') == "'\t+1+1"
    assert sanitize_spreadsheet_cell('Coffee @ Cafe') == 'Coffee @ Cafe'


def test_non_dict_json_and_non_finite_amounts_rejected_cleanly(app, client, user_factory, auth_headers):
    user = user_factory(username='sec_json', email='secjson@example.com', currency='USD')
    hdr = auth_headers(user)
    today_str = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    # Array / primitive JSON bodies must yield HTTP 400 (never TypeError 500)
    for endpoint in ('/api/v1/auth/login', '/api/v1/expenses', '/api/v1/budgets'):
        resp = client.post(
            endpoint,
            headers=hdr,
            data='[1, 2, 3]',
            content_type='application/json',
        )
        assert resp.status_code == 400
        assert resp.get_json()['error'] == 'ValidationError'

    # Malformed JSON body must also return 400
    bad_syntax = client.post('/api/v1/expenses', headers=hdr, data='{bad json', content_type='application/json')
    assert bad_syntax.status_code == 400

    # Non-finite / excessive amounts must be rejected cleanly
    for bad_body in (
        '{"amount": NaN, "category": "Food", "date": "' + today_str + '"}',
        '{"amount": Infinity, "category": "Food", "date": "' + today_str + '"}',
        '{"amount": 2000000000, "category": "Food", "date": "' + today_str + '"}',
    ):
        r = client.post('/api/v1/expenses', headers=hdr, data=bad_body, content_type='application/json')
        assert r.status_code == 400


def test_cookie_csrf_enforcement_on_api_v1_and_no_wildcard_cors(app, client, user_factory, auth_headers):
    # Enable CSRF temporarily while keeping login simple
    app.config['TESTING'] = False
    app.config['WTF_CSRF_ENABLED'] = True

    user = user_factory(username='csrf_u', email='csrfu@example.com', password='ValidPassword!123', currency='USD')
    hdr = auth_headers(user)
    today_str = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    # Bearer JWT succeeds cleanly even with WTF_CSRF_ENABLED=True
    jwt_ok = client.post(
        '/api/v1/expenses',
        headers=hdr,
        json={'amount': 12.5, 'category': 'Food', 'description': 'JWT entry', 'date': today_str},
    )
    assert jwt_ok.status_code == 201

    # Cookie-only session without X-CSRFToken on /api/v1/expenses MUST be blocked with 400 CSRFError
    login_page = client.get('/auth/login')
    csrf_match = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', login_page.data)
    assert csrf_match is not None
    csrf_token = csrf_match.group(1).decode('utf-8')

    login_res = client.post(
        '/auth/login',
        data={'email': 'csrfu@example.com', 'password': 'ValidPassword!123', 'csrf_token': csrf_token},
        follow_redirects=False,
    )
    assert login_res.status_code == 302

    blocked_cookie_post = client.post(
        '/api/v1/expenses',
        json={'amount': 20.0, 'category': 'Food', 'date': today_str},
    )
    assert blocked_cookie_post.status_code == 400
    assert blocked_cookie_post.get_json()['error'] == 'CSRFError'

    # Valid X-CSRFToken allows cookie-authenticated v1 POST
    allowed_cookie_post = client.post(
        '/api/v1/expenses',
        headers={'X-CSRFToken': csrf_token},
        json={'amount': 20.0, 'category': 'Food', 'description': 'Cookie entry', 'date': today_str},
    )
    assert allowed_cookie_post.status_code == 201

    # Default CORS disabled (no wildcard Access-Control-Allow-Origin)
    rates = client.get('/api/v1/rates', headers={'Origin': 'https://evil.example'})
    assert rates.status_code == 200
    assert rates.headers.get('Access-Control-Allow-Origin') != '*'

    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False


def test_xff_spoofing_does_not_bypass_lockout(app, client, user_factory):
    user_factory(username='xff_user', email='xff@example.com', password='ValidPassword!123')

    for i in range(5):
        client.post(
            '/auth/login',
            headers={'X-Forwarded-For': f'10.0.0.{i + 1}'},
            data={'email': 'xff@example.com', 'password': 'WrongPassword!1'},
        )

    # 6th attempt with spoofed X-Forwarded-For must still hit server-side lockout (429)
    locked = client.post(
        '/auth/login',
        headers={'X-Forwarded-For': '203.0.113.99'},
        data={'email': 'xff@example.com', 'password': 'ValidPassword!123'},
    )
    assert locked.status_code == 429
    assert b'Too many failed login attempts' in locked.data


def test_budget_math_precision_unbudgeted_isolation_and_alert_dedup(app, client, user_factory, auth_headers):
    assert round_money(1.005) == 1.01
    assert round_money(2.675) == 2.68
    assert round_money(float('nan')) == 0.0

    user = user_factory(username='math_u', email='math@example.com', currency='USD')
    hdr = auth_headers(user)
    today_str = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    # Empty state reports & dashboard baseline
    empty_dash = client.get('/api/v1/dashboard/summary', headers=hdr).get_json()
    assert empty_dash['monthly_total'] == 0.0
    assert empty_dash['budget_utilization_pct'] == 0.0
    assert empty_dash['highest_cat'] == 'None'

    # Set Food budget = 300 USD
    client.post('/api/v1/budgets', headers=hdr, json={'category': 'Food', 'limit': 300.0, 'currency': 'USD'})

    # Spend 100 on Food and 500 on unbudgeted Travel
    client.post('/api/v1/expenses', headers=hdr, json={'amount': 100.0, 'category': 'Food', 'date': today_str})
    client.post('/api/v1/expenses', headers=hdr, json={'amount': 500.0, 'category': 'Travel', 'date': today_str})

    dash = client.get('/api/v1/dashboard/summary', headers=hdr).get_json()
    assert dash['monthly_total'] == 600.0
    # Budget utilization tracks budgeted Food category (100/300 = 33.3%), NOT mixed 600/300!
    assert dash['budget_utilization_pct'] == 33.3

    rep = client.get('/api/v1/reports/summary', headers=hdr).get_json()
    assert rep['stats']['budget_remaining'] == 200.0

    # Cross Food budget -> 1st overrun sends 1 email; 2nd Food expense does NOT spam duplicate alert
    with mail.record_messages() as outbox:
        r1 = client.post('/api/v1/expenses', headers=hdr, json={'amount': 250.0, 'category': 'Food', 'date': today_str})
        assert r1.get_json()['budget_overrun']['excess'] == 50.0
        assert len(outbox) == 1

        r2 = client.post('/api/v1/expenses', headers=hdr, json={'amount': 25.0, 'category': 'Food', 'date': today_str})
        assert r2.get_json()['budget_overrun']['excess'] == 75.0
        assert len(outbox) == 1  # No duplicate alert spam

    # Past-month overrun does NOT send current-month email alert
    now = datetime.now(timezone.utc)
    py, pm = subtract_months(now.year, now.month, 1)
    with app.app_context():
        u = db.session.get(User, user.id)
        BudgetService.set_budget(u, 'Bills', 50.0, currency='USD', month=pm, year=py)
        with mail.record_messages() as outbox_hist:
            client.post(
                '/api/v1/expenses',
                headers=hdr,
                json={'amount': 100.0, 'category': 'Bills', 'date': date(py, pm, 15).strftime('%Y-%m-%d')},
            )
            assert len(outbox_hist) == 0


def test_web_edit_delete_profile_errors_and_redis_backoff(app, client, user_factory):
    user = user_factory(username='web_u', email='webu@example.com', password='ValidPassword!123', currency='USD')
    _solve_and_login_web(client, 'webu@example.com', 'ValidPassword!123')

    today_str = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    dash_html = client.get('/dashboard').data.decode('utf-8')
    assert 'value="">Select category</option>' in dash_html

    # Submitting without choosing a category must be rejected instead of defaulting to Food
    missing_cat = client.post(
        '/expenses/add',
        data={'amount': '15.00', 'currency': 'USD', 'category': '', 'description': 'No cat', 'date': today_str},
        follow_redirects=True,
    )
    assert b'Category is required' in missing_cat.data

    client.post(
        '/expenses/add',
        data={'amount': '42.00', 'currency': 'USD', 'category': 'Food', 'description': 'Lunch', 'date': today_str},
    )

    from models.expense import Expense
    with app.app_context():
        exp = Expense.query.filter_by(user_id=user.id).first()
        exp_id = exp.id

    # Edit web page GET + POST
    edit_page = client.get(f'/expenses/edit/{exp_id}')
    assert edit_page.status_code == 200
    edit_post = client.post(
        f'/expenses/edit/{exp_id}',
        data={'amount': '55.00', 'currency': 'USD', 'category': 'Travel', 'description': 'Taxi', 'date': today_str},
        follow_redirects=True,
    )
    assert edit_post.status_code == 200
    assert b'Taxi' in edit_post.data

    # Delete expense form submits directly without confirmation modal popup
    exp_list_html = client.get('/expenses/').data
    assert b'confirmDeleteModal' not in exp_list_html
    assert b'expenses-summary-count' in exp_list_html

    # AJAX JSON delete updates summary without redirect/scroll jump, and 404 JSON on missing ID
    ajax_add = client.post(
        '/expenses/add',
        data={
            'amount': '12.50',
            'currency': 'USD',
            'category': 'Food',
            'date': '2026-11-10',
            'description': 'AjaxDeleteTarget',
        },
        follow_redirects=False,
    )
    assert ajax_add.status_code in (200, 302)
    with app.app_context():
        from models.expense import Expense
        ajax_exp = Expense.query.filter_by(user_id=user.id, description='AjaxDeleteTarget').first()
        assert ajax_exp is not None
        ajax_exp_id = ajax_exp.id

    ajax_del = client.post(f'/expenses/delete/{ajax_exp_id}', headers={'Accept': 'application/json'})
    assert ajax_del.status_code == 200
    ajax_json = ajax_del.get_json()
    assert ajax_json['success'] is True
    assert ajax_json['filtered_count'] == 1
    assert 'filtered_total_formatted' in ajax_json
    assert 'filtered_average_formatted' in ajax_json

    ajax_missing = client.post('/expenses/delete/999999', headers={'Accept': 'application/json'})
    assert ajax_missing.status_code == 404
    assert ajax_missing.get_json()['success'] is False

    # Delete web POST + unauthorized expense ID check
    del_resp = client.post(f'/expenses/delete/{exp_id}', follow_redirects=True)
    assert del_resp.status_code == 200
    assert b'Expense has been deleted' in del_resp.data
    assert b'Unauthorized action' in client.post('/expenses/delete/999999', follow_redirects=True).data

    # Profile update + invalid email + password mismatch + successful password change
    bad_email = client.post(
        '/auth/profile',
        data={'username': 'web_u', 'email': 'not-an-email', 'currency': 'USD', 'bank_name': 'Wise'},
        follow_redirects=True,
    )
    assert b'valid email address' in bad_email.data

    ok_prof = client.post(
        '/auth/profile',
        data={
            'username': 'web_u',
            'email': 'webu@example.com',
            'currency': 'EUR',
            'bank_name': 'N26',
            'current_password': 'ValidPassword!123',
            'password': 'NewStrongPass-2026',
        },
        follow_redirects=True,
    )
    assert ok_prof.status_code == 200
    assert b'Your profile has been updated' in ok_prof.data

    # Invalid verification / reset tokens + shortcuts + 404 JSON/HTML
    assert b'Invalid' in client.get('/auth/verify-email/bad-token', follow_redirects=True).data
    assert b'Invalid' in client.post(
        '/auth/reset-password/bad-token',
        data={'password': 'NewStrongPass-2026', 'confirm_password': 'NewStrongPass-2026'},
        follow_redirects=True,
    ).data
    assert client.get('/login').status_code == 302
    assert client.get('/register').status_code == 302
    assert client.get('/api/nonexistent').status_code == 404
    assert client.get('/nonexistent-route-xyz').status_code == 404

    # Redis unreachable backoff falls back gracefully to in-memory cache
    app.config['REDIS_URL'] = 'redis://127.0.0.1:6399/0'
    cache_store.clear_all()
    cache_store.set_json('test:backoff', {'ok': True}, ttl_seconds=60)
    assert cache_store.get_json('test:backoff') == {'ok': True}
    assert 'redis://127.0.0.1:6399/0' in cache_store._redis_retry_after
    app.config['REDIS_URL'] = ''

    # Web delete account with wrong then right password
    bad_del = client.post('/auth/delete-account', data={'password': 'WrongPassword!1'}, follow_redirects=True)
    assert b'Incorrect password' in bad_del.data
    good_del = client.post('/auth/delete-account', data={'password': 'NewStrongPass-2026'}, follow_redirects=True)
    assert good_del.status_code == 200
    assert b'permanently deleted' in good_del.data


def test_app_factory_non_int_user_loader_and_500_json_handler(client):
    isolated = create_app('test')
    isolated.config['PROPAGATE_EXCEPTIONS'] = False

    @isolated.route('/api/boom')
    def boom():
        raise RuntimeError('Simulated crash')

    try:
        c = isolated.test_client()
        r = c.get('/api/boom')
        assert r.status_code == 500
        assert r.get_json()['error'] == 'InternalServerError'

        # Tampered session user_id handled safely without crash
        with c.session_transaction() as sess:
            sess['_user_id'] = 'not-an-integer'
        assert c.get('/').status_code == 200
        assert DashboardService is not None
    finally:
        with isolated.app_context():
            db.session.remove()
            db.engine.dispose()


def test_exchange_rates_caching_and_redis_client_backoff(app, tmp_path, monkeypatch):
    from utils.finance import convert_currency, get_exchange_rates_snapshot

    # Test disk cache read & live HTTP fetch path via mock
    cache_path = str(tmp_path / 'fx_cache.json')
    app.config['EXCHANGE_RATE_CACHE_FILE'] = cache_path
    app.config['TESTING'] = False

    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {'rates': {'EUR': 0.91, 'INR': 84.5}}

    monkeypatch.setattr('utils.finance.requests.get', lambda *a, **kw: _FakeResp())
    snap = get_exchange_rates_snapshot(force_refresh=True)
    assert snap['source'] == 'live'
    assert snap['rates']['EUR'] == 0.91
    assert convert_currency(100, 'USD', 'EUR', rates=snap['rates']) == 91.0

    # Reset in-memory cache timestamp so disk cache loads cleanly
    from utils import finance as fin_mod
    fin_mod._RATE_CACHE['fetched_at_epoch'] = 0.0
    disk_snap = get_exchange_rates_snapshot(force_refresh=False)
    assert disk_snap['rates']['EUR'] == 0.91

    # Simulated HTTP failure falls back cleanly
    def _boom(*args, **kwargs):
        raise RuntimeError('Network unreachable')

    monkeypatch.setattr('utils.finance.requests.get', _boom)
    fb = get_exchange_rates_snapshot(force_refresh=True)
    assert fb['source'] == 'fallback'
    app.config['TESTING'] = True

    # Redis client happy path + mid-request failure backoff
    class _FakeRedis:
        def __init__(self):
            self.store = {}
            self.fail_on_set = False

        def ping(self):
            return True

        def get(self, key):
            return self.store.get(key)

        def setex(self, key, ttl, payload):
            if self.fail_on_set:
                raise ConnectionError('Redis reset')
            self.store[key] = payload

        def scan_iter(self, match='*'):
            prefix = match.rstrip('*')
            return [k for k in self.store if k.startswith(prefix)]

        def delete(self, *keys):
            for k in keys:
                self.store.pop(k, None)

    fake_r = _FakeRedis()
    app.config['REDIS_URL'] = 'redis://fake:6379/0'
    cache_store.clear_all()
    cache_store._redis_clients['redis://fake:6379/0'] = fake_r

    cache_store.set_json('et:u99:k1', {'v': 1}, ttl_seconds=60)
    assert cache_store.get_json('et:u99:k1') == {'v': 1}
    cache_store.delete_prefix('et:u99:')
    assert cache_store.get_json('et:u99:k1') is None

    # Failure triggers backoff & mem fallback seamlessly
    fake_r.fail_on_set = True
    cache_store.set_json('et:u99:k2', {'v': 2}, ttl_seconds=60)
    assert cache_store.get_json('et:u99:k2') == {'v': 2}
    assert 'redis://fake:6379/0' in cache_store._redis_retry_after
    app.config['REDIS_URL'] = ''
    cache_store.clear_all()


def test_api_v1_error_branches_jwt_failures_and_scheduler(app, client, user_factory, auth_headers):
    import io

    from services.scheduler import init_scheduler, run_recurring_job
    from utils.jwt_auth import generate_signed_token
    from utils.schemas import ExpenseCreateSchema

    # Invalid JSON Web Tokens -> 401
    assert client.get('/api/v1/auth/me', headers={'Authorization': 'Bearer invalid.jwt.token'}).status_code == 401
    user = user_factory(username='v1_err', email='v1err@example.com', password='ValidPassword!123', currency='USD')
    hdr = auth_headers(user)
    refresh_hdr = {'Authorization': hdr['X-Refresh-Token'].join(['Bearer ', ''])}
    assert client.get('/api/v1/auth/me', headers=refresh_hdr).status_code == 401

    # Password validation, profile conflicts, verify-email & forgot/reset password v1 API
    bad_reg = client.post(
        '/api/v1/auth/register',
        json={'username': 'v1_err', 'email': 'new@example.com', 'password': 'ValidPassword!123'},
    )
    assert bad_reg.status_code == 400
    assert client.post('/api/v1/auth/forgot-password', json={'email': 'v1err@example.com'}).status_code == 200
    v_tok = generate_signed_token('verify-email', user.id, user.email)
    assert client.post('/api/v1/auth/verify-email', json={'token': v_tok}).status_code == 200
    r_tok = generate_signed_token('reset-password', user.id, user.email)
    assert client.post(
        '/api/v1/auth/reset-password',
        json={'token': r_tok, 'password': 'ResetPassword-2026'},
    ).status_code == 200

    # Profile PATCH error cases + avatar error
    assert client.patch(
        '/api/v1/account/profile',
        headers=hdr,
        json={'current_password': 'wrong', 'new_password': 'AnotherPass-2026'},
    ).status_code == 400
    assert client.post('/api/v1/account/avatar', headers=hdr, data={}).status_code == 400
    assert client.post(
        '/api/v1/account/avatar',
        headers=hdr,
        data={'avatar_file': (io.BytesIO(b'not-an-image'), 'fake.png')},
        content_type='multipart/form-data',
    ).status_code == 400

    # Account switch missing + invalid recurring date + receipt missing + 404 resource routes
    assert client.post('/api/v1/accounts/switch', headers=hdr, json={'user_id': 999999}).status_code == 404
    assert client.post('/api/v1/recurring/run-due', headers=hdr, json={'as_of': 'bad-date'}).status_code == 400
    assert client.get('/api/v1/expenses/99999/receipt/1', headers=hdr).status_code == 404
    assert client.delete('/api/v1/expenses/99999/receipt/1', headers=hdr).status_code == 404
    assert client.delete('/api/v1/budgets/99999', headers=hdr).status_code == 404
    assert client.delete('/api/v1/categories/99999', headers=hdr).status_code == 404
    assert client.delete('/api/v1/tags/99999', headers=hdr).status_code == 404
    assert client.delete('/api/v1/goals/99999', headers=hdr).status_code == 404
    assert client.delete('/api/v1/recurring/99999', headers=hdr).status_code == 404
    assert client.delete('/api/v1/incomes/99999', headers=hdr).status_code == 404

    # Repository filter edge inputs (bad dates / bad min-max ignored safely)
    assert client.get('/api/v1/expenses?date_from=bad&date_to=bad&min_amount=abc&max_amount=xyz', headers=hdr).status_code == 200

    # Scheduler init + execution test
    assert init_scheduler(app) is None
    app.config['TESTING'] = False
    app.config['ENABLE_SCHEDULER'] = True
    sched = init_scheduler(app)
    assert sched is not None
    if sched.running:
        sched.shutdown(wait=False)
    app.config['ENABLE_SCHEDULER'] = False
    app.config['TESTING'] = True

    # Schema sanity
    assert ExpenseCreateSchema(amount=10.0, category='Food', date=date(2026, 12, 1)).amount == 10.0
    assert run_recurring_job(app) == 0


def test_legacy_api_errors_auth_edge_branches_and_upload_validation(app, client, user_factory, auth_headers):
    import io
    import logging
    import sys

    from werkzeug.datastructures import FileStorage

    from utils.jwt_auth import get_api_user
    from utils.security import JsonLogFormatter, process_and_save_avatar, process_and_save_receipt

    # Structured JSON log formatting with extra_fields + exc_info
    fmt = JsonLogFormatter()
    try:
        raise ValueError('boom')
    except ValueError:
        rec = logging.LogRecord('et', logging.ERROR, __file__, 1, 'err', (), sys.exc_info())
        rec.extra_fields = {'k': 'v'}
        out = fmt.format(rec)
        assert '"exception"' in out and '"k": "v"' in out

    # Upload validation guards (extension, size, empty, corrupted)
    for bad_name, content in [
        ('bad.exe', b'123'),
        ('empty.png', b''),
        ('huge.png', b'a' * (2 * 1024 * 1024 + 5)),
        ('corrupt.png', b'not-real-png'),
    ]:
        fs = FileStorage(stream=io.BytesIO(content), filename=bad_name)
        try:
            process_and_save_avatar(fs, app.config['AVATAR_UPLOAD_DIR'])
            assert False, f"Expected ValueError for {bad_name}"
        except ValueError:
            pass

    for bad_r, content in [
        ('bad.txt', b'abc'),
        ('empty.pdf', b''),
        ('huge.pdf', b'%PDF-' + b'0' * (5 * 1024 * 1024 + 5)),
        ('corrupt.jpg', b'bad-jpg'),
    ]:
        fs = FileStorage(stream=io.BytesIO(content), filename=bad_r)
        try:
            process_and_save_receipt(fs, app.config['RECEIPT_UPLOAD_DIR'])
            assert False, f"Expected ValueError for {bad_r}"
        except ValueError:
            pass

    # Legacy /api/* errors (400 validation, 404 missing) + gzip compression branch (>1KB)
    u = user_factory(username='leg_u', email='leg@example.com', password='ValidPassword!123', currency='USD')
    user_factory(username='other_u', email='other@example.com', password='ValidPassword!123', currency='USD')
    _solve_and_login_web(client, 'leg@example.com', 'ValidPassword!123')

    assert client.post('/api/expenses', data='[]', content_type='application/json').status_code == 400
    assert client.post('/api/expenses', json={'amount': -1, 'category': 'Food', 'date': '2026-12-01'}).status_code == 400
    assert client.put('/api/expenses/999999', data='[]', content_type='application/json').status_code == 400
    assert client.put('/api/expenses/999999', json={'amount': 5}).status_code == 404
    assert client.delete('/api/expenses/999999').status_code == 404
    assert client.post('/api/budgets', data='[]', content_type='application/json').status_code == 400
    assert client.post('/api/budgets', json={'category': 'Food', 'limit': -1}).status_code == 400
    assert client.delete('/api/budgets/NonExistentCap').status_code == 404

    # Profile duplicate/validation errors
    assert b'already taken' in client.post(
        '/auth/profile',
        data={'username': 'other_u', 'email': 'leg@example.com', 'currency': 'USD'},
        follow_redirects=True,
    ).data
    assert b'already in use' in client.post(
        '/auth/profile',
        data={'username': 'leg_u', 'email': 'other@example.com', 'currency': 'USD'},
        follow_redirects=True,
    ).data
    assert b'Unsupported currency' in client.post(
        '/auth/profile',
        data={'username': 'leg_u', 'email': 'leg@example.com', 'currency': 'ZZZ'},
        follow_redirects=True,
    ).data
    assert b'correct current password' in client.post(
        '/auth/profile',
        data={'username': 'leg_u', 'email': 'leg@example.com', 'currency': 'USD', 'current_password': 'wrong', 'password': 'ValidNewPass-2026'},
        follow_redirects=True,
    ).data

    # Gzip Accept-Encoding compression on authenticated HTML (> 1KB)
    gz_resp = client.get('/dashboard', headers={'Accept-Encoding': 'gzip'})
    assert gz_resp.status_code == 200
    assert gz_resp.headers.get('Content-Encoding') == 'gzip'

    # get_api_user resolution via Bearer token + invalid token fallback
    from flask import g
    hdr = auth_headers(u)
    with app.test_request_context('/api/v1/auth/me', headers=hdr):
        g.pop('_resolved_api_user', None)
        resolved = get_api_user()
        assert resolved is not None and resolved.id == u.id
    with app.test_request_context('/api/v1/auth/me', headers={'Authorization': 'Bearer invalid.tok'}):
        g.pop('_resolved_api_user', None)
        assert get_api_user() is None
    with app.test_request_context('/api/v1/auth/me'):
        g.pop('_resolved_api_user', None)
        g.pop('_login_user', None)
        assert get_api_user() is None

    # Additional CSV headerless, bad-column & Windows-1252/latin1 fallback import coverage
    from services.expense_service import ExpenseService
    with app.app_context():
        u_obj = db.session.get(User, u.id)
        cnt, errs = ExpenseService.import_csv_bytes(
            u_obj,
            b'2026-12-01,Food,45.00\n2026-12-02,Travel\n2026-12-03,Bills,Water,12.00,ZZZ\n',
        )
        assert cnt == 1 and len(errs) == 2
        # Latin-1 fallback decoding branch
        cnt_l, _ = ExpenseService.import_csv_bytes(
            u_obj,
            '2026-12-04,Food,Caf\xe9,9.50,USD\n'.encode('latin-1'),
        )
        assert cnt_l == 1

    # Cover 400 and 403 error handler JSON & HTML responses
    from flask import abort

    from app import create_app as _mk_app
    err_app = _mk_app('test')

    @err_app.route('/api/e400')
    def _api400():
        abort(400)

    @err_app.route('/web/e403')
    def _web403():
        abort(403)

    try:
        ec = err_app.test_client()
        assert ec.get('/api/e400').status_code == 400
        assert ec.get('/web/e403').status_code == 403

        # Cover BudgetService.delete_budget_by_id & IncomeService zero-to-nonzero monthly summary
        from services.income_service import IncomeService
        with err_app.app_context():
            db.create_all()
            u2 = User(username='cov_u2', email='covu2@example.com', currency='USD')
            u2.set_password('ValidPass-2026')
            db.session.add(u2)
            db.session.commit()
            b = BudgetService.set_budget(u2, 'Food', 100.0, 'USD')
            BudgetService.delete_budget_by_id(u2, b.id)
            assert BudgetService.list_budgets(u2) == []
            IncomeService.create_income(u2, 200.0, 'USD', 'Salary', 'Test', date(2026, 12, 5))
            assert IncomeService.monthly_income_total(u2, 2026, 12) == 200.0
    finally:
        with err_app.app_context():
            db.session.remove()
            db.engine.dispose()


def test_timezone_asia_kolkata_reporting_boundaries_while_storing_utc(app, client, user_factory, auth_headers, monkeypatch):
    from models.expense import Expense
    from services.expense_service import ExpenseService
    from utils import finance as fin_mod
    from utils.finance import get_user_timezone, local_now

    # 2026-03-31 18:29:59 UTC == 2026-03-31 23:59:59 IST
    # 2026-03-31 18:30:00 UTC == 2026-04-01 00:00:00 IST (daily & monthly boundary!)
    before_midnight_ist = datetime(2026, 3, 31, 18, 29, 59, tzinfo=timezone.utc)
    after_midnight_ist = datetime(2026, 3, 31, 18, 30, 0, tzinfo=timezone.utc)
    year_rollover_ist = datetime(2026, 12, 31, 18, 30, 0, tzinfo=timezone.utc)

    user = user_factory(username='ist_u', email='ist@example.com', currency='INR')
    hdr = auth_headers(user)

    with app.app_context():
        u = db.session.get(User, user.id)
        BudgetService.set_budget(u, 'Food', 1000.0, currency='INR', month=3, year=2026)
        BudgetService.set_budget(u, 'Food', 2000.0, currency='INR', month=4, year=2026)
        exp_mar, _ = ExpenseService.create_expense(u, 300.0, 'INR', 'Food', 'March dinner', date(2026, 3, 31), notify_budget=False)
        exp_apr, _ = ExpenseService.create_expense(u, 500.0, 'INR', 'Food', 'April chai', date(2026, 4, 1), notify_budget=False)
        mar_id, apr_id = exp_mar.id, exp_apr.id
        stored_mar = db.session.get(Expense, mar_id)
        assert stored_mar.created_at is not None and stored_mar.created_at.tzinfo is None  # Stored cleanly as UTC naive timestamp

    # Before 00:00 IST -> still March 31 in Asia/Kolkata
    monkeypatch.setattr(fin_mod, 'utc_now', lambda: before_midnight_ist)
    assert local_now().strftime('%Y-%m-%d %H:%M') == '2026-03-31 18:29'
    with app.test_request_context('/', headers={'X-Timezone': 'Asia/Kolkata'}):
        assert str(get_user_timezone()) == 'Asia/Kolkata'
        assert local_now().strftime('%Y-%m-%d %H:%M') == '2026-03-31 23:59'

    # At 18:30:00 UTC -> UTC is still March 31, but Asia/Kolkata rolled into April 1 (day=1, month=4)
    monkeypatch.setattr(fin_mod, 'utc_now', lambda: after_midnight_ist)
    cache_store.clear_all()

    utc_dash = client.get('/api/v1/dashboard/summary', headers={**hdr, 'X-Timezone': 'UTC'}).get_json()
    ist_dash = client.get('/api/v1/dashboard/summary', headers={**hdr, 'X-Timezone': 'Asia/Kolkata'}).get_json()
    assert utc_dash['current_month_label'] == 'March 2026'
    assert utc_dash['monthly_total'] == 300.0
    assert utc_dash['total_budget_limit'] == 1000.0

    assert ist_dash['current_month_label'] == 'April 2026'
    assert ist_dash['monthly_total'] == 500.0
    assert ist_dash['daily_average'] == 500.0  # Day 1 in Asia/Kolkata, not / 31!
    assert ist_dash['total_budget_limit'] == 2000.0
    assert ist_dash['budget_utilization_pct'] == 25.0

    # Reports summary & cookie-based et_tz also respect Asia/Kolkata boundary cleanly
    client.set_cookie('et_tz', 'Asia/Kolkata')
    rep = client.get('/api/v1/reports/summary', headers=hdr).get_json()
    assert rep['stats']['monthly_total'] == 500.0
    assert rep['stats']['budget_remaining'] == 1500.0
    assert rep['bar']['labels'][-1] == 'Apr 2026'

    # Year boundary crossing: 2026-12-31 18:30:00 UTC -> 2027-01-01 in Asia/Kolkata
    monkeypatch.setattr(fin_mod, 'utc_now', lambda: year_rollover_ist)
    cache_store.clear_all()
    ist_ny = client.get('/api/v1/dashboard/summary', headers={**hdr, 'X-Timezone': 'Asia/Kolkata'}).get_json()
    assert ist_ny['current_month_label'] == 'January 2027'
    assert apr_id > mar_id


def test_production_preflight_boot_migrations_cookies_proxy_and_logging(tmp_path, monkeypatch):
    import json
    import logging

    from flask import jsonify

    from config import ProductionConfig
    from utils.security import JsonLogFormatter, get_client_ip

    # 1. Missing or placeholder production secrets MUST abort startup
    monkeypatch.setattr(ProductionConfig, 'SECRET_KEY', '')
    monkeypatch.setattr(ProductionConfig, 'WTF_CSRF_SECRET_KEY', '')
    monkeypatch.setattr(ProductionConfig, 'JWT_SECRET_KEY', '')
    try:
        create_app('prod')
        assert False, 'Expected RuntimeError when production secrets are missing'
    except RuntimeError as exc:
        assert 'Production startup aborted' in str(exc)

    # 2. Valid ProductionConfig -> Alembic upgrade, Redis fallback, ProxyFix (1 hop), /health 200, Secure cookies, JSON logs
    db_file = tmp_path / 'prod_preflight.db'
    monkeypatch.setattr(ProductionConfig, 'SECRET_KEY', 'prod-preflight-secret-key-at-least-32-chars!')
    monkeypatch.setattr(ProductionConfig, 'WTF_CSRF_SECRET_KEY', 'prod-preflight-csrf-key-at-least-32-chars!')
    monkeypatch.setattr(ProductionConfig, 'JWT_SECRET_KEY', 'prod-preflight-jwt-key-at-least-32-chars!')
    monkeypatch.setattr(ProductionConfig, 'SQLALCHEMY_DATABASE_URI', f'sqlite:///{db_file.as_posix()}')
    monkeypatch.setattr(ProductionConfig, 'REDIS_URL', 'redis://127.0.0.1:6399/0')
    monkeypatch.setattr(ProductionConfig, 'TRUSTED_PROXY_COUNT', 1)
    monkeypatch.setattr(ProductionConfig, 'DEFAULT_TIMEZONE', 'Asia/Kolkata')

    prod_app = create_app('prod')
    try:
        assert prod_app.config['DEBUG'] is False
        assert prod_app.config['SESSION_COOKIE_SECURE'] is True
        assert prod_app.config['REMEMBER_COOKIE_SECURE'] is True
        assert prod_app.config['TRUSTED_PROXY_COUNT'] == 1
        assert prod_app.config['DEFAULT_TIMEZONE'] == 'Asia/Kolkata'

        @prod_app.route('/_ip')
        def _ip_probe():
            return jsonify({'ip': get_client_ip()})

        client = prod_app.test_client()
        health = client.get('/health')
        assert health.status_code == 200 and health.get_json() == {'status': 'ok'}

        # Redis unreachable -> graceful in-memory fallback
        cache_store.set_json('preflight:test', {'ok': 1}, ttl_seconds=30)
        assert cache_store.get_json('preflight:test') == {'ok': 1}
        cache_store.clear_all()

        # Render 1-hop ingress ProxyFix normalizes client IP without trusting spoofed left-most header
        ip_resp = client.get(
            '/_ip',
            environ_base={'REMOTE_ADDR': '10.0.0.2'},
            headers={'X-Forwarded-For': '203.0.113.7, 198.51.100.1'},
        )
        assert ip_resp.get_json()['ip'] == '198.51.100.1'

        # Production logger outputs valid JSON via JsonLogFormatter
        has_json_formatter = any(isinstance(h.formatter, JsonLogFormatter) for h in prod_app.logger.handlers)
        assert has_json_formatter
        rec = logging.LogRecord('expense_tracker', logging.INFO, __file__, 1, 'preflight_ok', (), None)
        parsed = json.loads(prod_app.logger.handlers[0].formatter.format(rec))
        assert parsed['message'] == 'preflight_ok'
        assert db_file.exists()

        # Under multi-worker Gunicorn without Redis, unshared RAM fallback is bypassed cleanly
        monkeypatch.setenv('SERVER_SOFTWARE', 'gunicorn/27.0.1')
        cache_store.set_json('preflight:gunicorn', {'stale': True}, ttl_seconds=60)
        assert cache_store.get_json('preflight:gunicorn') is None
        monkeypatch.delenv('SERVER_SOFTWARE', raising=False)
    finally:
        with prod_app.app_context():
            db.session.remove()
            db.engine.dispose()
