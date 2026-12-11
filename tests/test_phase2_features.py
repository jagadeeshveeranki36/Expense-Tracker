"""Phase 2 features tests: recurring automation, income & savings rate, custom categories/tags, receipts, goals, GDPR export & deletion, cache, and audit logs."""

import io
import os
from datetime import date

from PIL import Image

from models import db
from models.user import User
from services.recurring_service import advance_run_date
from utils.cache import cache_store, user_cache_prefix


def test_recurring_expense_automation_and_month_end_advancement(app, client, user_factory, auth_headers):
    assert advance_run_date(date(2026, 1, 31), 'monthly') == date(2026, 2, 28)
    assert advance_run_date(date(2026, 3, 1), 'weekly') == date(2026, 3, 8)
    assert advance_run_date(date(2026, 3, 1), 'daily') == date(2026, 3, 2)

    user = user_factory(username='rec_user', email='rec@example.com', currency='USD')
    hdr = auth_headers(user)
    due_date = date.today().strftime('%Y-%m-%d')

    r = client.post(
        '/api/v1/recurring',
        headers=hdr,
        json={
            'amount': 19.99,
            'category': 'Bills',
            'description': 'Cloud Hosting',
            'frequency': 'monthly',
            'next_run_date': due_date,
        },
    )
    assert r.status_code == 201

    run_res = client.post('/api/v1/recurring/run-due', headers=hdr, json={'as_of': due_date})
    assert run_res.status_code == 200
    assert run_res.get_json()['created_count'] == 1

    # Second run on same day should be idempotent (next_run_date moved to next month)
    run_res2 = client.post('/api/v1/recurring/run-due', headers=hdr, json={'as_of': due_date})
    assert run_res2.get_json()['created_count'] == 0

    exps = client.get('/api/v1/expenses', headers=hdr).get_json()['items']
    assert len(exps) == 1
    assert exps[0]['recurring_id'] is not None


def test_income_net_balance_savings_rate_and_dashboard_cache(app, client, user_factory, auth_headers):
    user = user_factory(username='inc_user', email='inc@example.com', currency='USD')
    hdr = auth_headers(user)
    today_str = date.today().strftime('%Y-%m-%d')

    inc = client.post(
        '/api/v1/incomes',
        headers=hdr,
        json={'amount': 4000.0, 'source': 'Payroll', 'description': 'December Salary', 'date': today_str},
    )
    assert inc.status_code == 201
    client.post(
        '/api/v1/expenses',
        headers=hdr,
        json={'amount': 1000.0, 'category': 'Bills', 'description': 'Rent', 'date': today_str},
    )

    dash = client.get('/api/v1/dashboard/summary', headers=hdr)
    assert dash.status_code == 200
    d = dash.get_json()
    assert d['monthly_income'] == 4000.0
    assert d['monthly_total'] == 1000.0
    assert d['net_balance'] == 3000.0
    assert d['savings_rate_pct'] == 75.0

    # Verify cache key was populated
    now = date.today().strftime('%Y-%m-%d')
    assert cache_store.get_json(f"{user_cache_prefix(user.id)}dashboard:USD:{now}") is not None

    # Adding another expense invalidates cache and updates net_balance
    client.post(
        '/api/v1/expenses',
        headers=hdr,
        json={'amount': 500.0, 'category': 'Food', 'description': 'Groceries', 'date': today_str},
    )
    d2 = client.get('/api/v1/dashboard/summary', headers=hdr).get_json()
    assert d2['net_balance'] == 2500.0


def test_custom_categories_tags_receipts_and_goals(app, client, user_factory, auth_headers):
    user = user_factory(username='cat_user', email='cat@example.com', currency='USD')
    hdr = auth_headers(user)

    c_res = client.post(
        '/api/v1/categories',
        headers=hdr,
        json={'name': 'Pets', 'icon': 'heart', 'color': '#f43f5e'},
    )
    assert c_res.status_code == 201

    e_res = client.post(
        '/api/v1/expenses',
        headers=hdr,
        json={
            'amount': 65.0,
            'category': 'Pets',
            'description': 'Vet visit',
            'date': date.today().strftime('%Y-%m-%d'),
            'tags': ['dog', 'annual'],
        },
    )
    assert e_res.status_code == 201
    exp = e_res.get_json()['expense']
    assert exp['category'] == 'Pets'
    assert {t['name'] for t in exp['tags']} == {'dog', 'annual'}

    # Upload PNG receipt (re-encoded) and download; reject fake PDF
    bad_pdf = client.post(
        f"/api/v1/expenses/{exp['id']}/receipt",
        headers=hdr,
        data={'receipt': (io.BytesIO(b'not a real pdf'), 'bad.pdf')},
        content_type='multipart/form-data',
    )
    assert bad_pdf.status_code == 400

    img_buf = io.BytesIO()
    Image.new('RGB', (30, 30), color=(16, 185, 129)).save(img_buf, format='PNG')
    img_buf.seek(0)
    up_ok = client.post(
        f"/api/v1/expenses/{exp['id']}/receipt",
        headers=hdr,
        data={'receipt': (img_buf, 'receipt.png')},
        content_type='multipart/form-data',
    )
    assert up_ok.status_code == 201
    att_id = up_ok.get_json()['attachment']['id']
    dl = client.get(f"/api/v1/expenses/{exp['id']}/receipt/{att_id}", headers=hdr)
    assert dl.status_code == 200
    assert dl.mimetype == 'image/png'

    # Savings Goal + Contribution reaching 100%
    g_res = client.post(
        '/api/v1/goals',
        headers=hdr,
        json={'title': 'Laptop Upgrade', 'target_amount': 1200.0, 'current_amount': 200.0},
    )
    assert g_res.status_code == 201
    gid = g_res.get_json()['goal']['id']

    contrib = client.post(f'/api/v1/goals/{gid}/contribute', headers=hdr, json={'amount': 1000.0})
    assert contrib.status_code == 200
    goal_data = contrib.get_json()['goal']
    assert goal_data['is_completed'] is True
    assert goal_data['percent'] == 100.0


def test_gdpr_export_audit_log_and_full_account_deletion(app, client, user_factory, auth_headers):
    user = user_factory(username='gdpr_u', email='gdpr@example.com', password='ValidPassword!123', currency='USD')
    hdr = auth_headers(user)

    e = client.post(
        '/api/v1/expenses',
        headers=hdr,
        json={'amount': 33.0, 'category': 'Shopping', 'description': 'Book', 'date': date.today().strftime('%Y-%m-%d')},
    ).get_json()['expense']

    buf = io.BytesIO()
    Image.new('RGB', (20, 20), color=(0, 0, 0)).save(buf, format='PNG')
    buf.seek(0)
    client.post(
        f"/api/v1/expenses/{e['id']}/receipt",
        headers=hdr,
        data={'receipt': (buf, 'r.png')},
        content_type='multipart/form-data',
    )

    export_res = client.get('/api/v1/account/export', headers=hdr)
    assert export_res.status_code == 200
    archive = export_res.get_json()
    assert archive['account']['email'] == 'gdpr@example.com'
    assert len(archive['expenses']) == 1
    assert len(archive['audit_logs']) >= 1

    logs_res = client.get('/api/v1/audit-logs', headers=hdr)
    assert logs_res.status_code == 200
    assert any(item['action'] == 'gdpr_data_export' for item in logs_res.get_json()['items'])

    # Receipt file currently exists on disk
    receipt_files = os.listdir(app.config['RECEIPT_UPLOAD_DIR'])
    assert len(receipt_files) == 1

    # Wrong password refuses delete
    bad_del = client.delete('/api/v1/account', headers=hdr, json={'password': 'WrongPassword!1'})
    assert bad_del.status_code == 403

    # Correct password permanently deletes account and receipt files
    ok_del = client.delete('/api/v1/account', headers=hdr, json={'password': 'ValidPassword!123'})
    assert ok_del.status_code == 200
    assert os.listdir(app.config['RECEIPT_UPLOAD_DIR']) == []
    with app.app_context():
        assert db.session.get(User, user.id) is None


def test_v1_crud_complete_coverage_reports_and_scheduler(app, client, user_factory, auth_headers):
    from services.scheduler import run_recurring_job

    user = user_factory(username='full_u', email='full@example.com', password='ValidPassword!123', currency='USD')
    hdr = auth_headers(user)
    today_str = date.today().strftime('%Y-%m-%d')

    # Reports summary & scheduler job
    assert client.get('/api/v1/reports/summary', headers=hdr).status_code == 200
    assert run_recurring_job(app) == 0

    # Category update & delete
    cat_id = client.post('/api/v1/categories', headers=hdr, json={'name': 'Hobby', 'icon': 'star', 'color': '#eab308'}).get_json()['category']['id']
    assert client.put(f'/api/v1/categories/{cat_id}', headers=hdr, json={'name': 'Hobbies', 'icon': 'star', 'color': '#ca8a04'}).status_code == 200
    assert client.get('/api/v1/categories', headers=hdr).status_code == 200
    assert client.delete(f'/api/v1/categories/{cat_id}', headers=hdr).status_code == 200

    # Tag list & delete
    tag_id = client.post('/api/v1/tags', headers=hdr, json={'name': 'vacation'}).get_json()['tag']['id']
    assert len(client.get('/api/v1/tags', headers=hdr).get_json()['items']) == 1
    assert client.delete(f'/api/v1/tags/{tag_id}', headers=hdr).status_code == 200

    # Income list, update, delete
    inc_id = client.post('/api/v1/incomes', headers=hdr, json={'amount': 300.0, 'source': 'Bonus', 'date': today_str}).get_json()['income']['id']
    assert client.get('/api/v1/incomes', headers=hdr).status_code == 200
    assert client.put(f'/api/v1/incomes/{inc_id}', headers=hdr, json={'amount': 350.0}).status_code == 200
    assert client.delete(f'/api/v1/incomes/{inc_id}', headers=hdr).status_code == 200

    # Recurring update & delete
    rec_id = client.post('/api/v1/recurring', headers=hdr, json={'amount': 12.0, 'category': 'Bills', 'frequency': 'weekly', 'next_run_date': today_str}).get_json()['recurring']['id']
    assert client.get('/api/v1/recurring', headers=hdr).status_code == 200
    assert client.put(f'/api/v1/recurring/{rec_id}', headers=hdr, json={'amount': 15.0, 'is_active': False}).status_code == 200
    assert client.delete(f'/api/v1/recurring/{rec_id}', headers=hdr).status_code == 200

    # Goal list, update, delete
    goal_id = client.post('/api/v1/goals', headers=hdr, json={'title': 'Trip', 'target_amount': 500.0}).get_json()['goal']['id']
    assert client.get('/api/v1/goals', headers=hdr).status_code == 200
    assert client.put(f'/api/v1/goals/{goal_id}', headers=hdr, json={'title': 'Euro Trip', 'target_amount': 800.0}).status_code == 200
    assert client.delete(f'/api/v1/goals/{goal_id}', headers=hdr).status_code == 200

    # Avatar upload via v1 API
    buf = io.BytesIO()
    Image.new('RGB', (32, 32), color=(59, 130, 246)).save(buf, format='PNG')
    buf.seek(0)
    up = client.post('/api/v1/account/avatar', headers=hdr, data={'avatar_file': (buf, 'a.png')}, content_type='multipart/form-data')
    assert up.status_code == 200
    assert up.get_json()['user']['avatar_url_path'].startswith('uploads/avatars/')

    # Delete budget by category via v1 API
    client.post('/api/v1/budgets', headers=hdr, json={'category': 'Food', 'limit': 120.0})
    assert client.delete('/api/v1/budgets/by-category/Food', headers=hdr).status_code == 200
