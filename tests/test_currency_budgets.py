"""Currency normalization, currency-safe budgets, live rates caching, budget alerts, and Alembic tests."""

import os
import tempfile
from datetime import date

from flask_migrate import upgrade as alembic_upgrade

from app import create_app
from models import db
from services.mail_service import mail
from utils.finance import convert_currency, get_exchange_rates_snapshot


def test_currency_normalization_across_profile_switches(app, client, user_factory, auth_headers):
    user = user_factory(username='fx_user', email='fx@example.com', currency='USD')
    headers = auth_headers(user)

    # Create expense of 100 EUR
    res = client.post(
        '/api/v1/expenses',
        headers=headers,
        json={
            'amount': 100.0,
            'currency': 'EUR',
            'category': 'Travel',
            'description': 'Train ticket',
            'date': date.today().strftime('%Y-%m-%d'),
        },
    )
    assert res.status_code == 201
    exp_data = res.get_json()['expense']
    assert exp_data['original_amount'] == 100.0
    assert exp_data['currency'] == 'EUR'
    usd_equiv = exp_data['amount']

    # Switch profile currency to INR -> displayed amount updates, original remains 100 EUR
    prof = client.patch('/api/v1/account/profile', headers=headers, json={'currency': 'INR'})
    assert prof.status_code == 200

    list_res = client.get('/api/v1/expenses', headers=headers)
    assert list_res.status_code == 200
    fetched = list_res.get_json()['items'][0]
    assert fetched['original_amount'] == 100.0
    assert fetched['currency'] == 'EUR'
    assert fetched['amount'] > usd_equiv * 50

    # Switch back to EUR -> recovers exact original 100 EUR
    client.patch('/api/v1/account/profile', headers=headers, json={'currency': 'EUR'})
    fetched_eur = client.get('/api/v1/expenses', headers=headers).get_json()['items'][0]
    assert fetched_eur['amount'] == 100.0


def test_budget_currency_safety_and_overrun_email_alert(app, client, user_factory, auth_headers):
    user = user_factory(username='bud_user', email='bud@example.com', currency='USD')
    headers = auth_headers(user)

    # Set monthly Food budget = 50 USD
    b_res = client.post(
        '/api/v1/budgets',
        headers=headers,
        json={'category': 'Food', 'limit': 50.0, 'currency': 'USD'},
    )
    assert b_res.status_code == 200

    # Switch profile to INR; 50 USD limit should convert dynamically (~4165 INR)
    client.patch('/api/v1/account/profile', headers=headers, json={'currency': 'INR'})
    b_list = client.get('/api/v1/budgets', headers=headers).get_json()['items']
    assert b_list[0]['limit'] > 3000.0

    # Switch back to USD and exceed budget -> verifies Flask-Mail overrun alert
    client.patch('/api/v1/account/profile', headers=headers, json={'currency': 'USD'})
    with mail.record_messages() as outbox:
        exp_res = client.post(
            '/api/v1/expenses',
            headers=headers,
            json={
                'amount': 75.0,
                'currency': 'USD',
                'category': 'Food',
                'description': 'Team Dinner',
                'date': date.today().strftime('%Y-%m-%d'),
            },
        )
        assert exp_res.status_code == 201
        payload = exp_res.get_json()
        assert payload['budget_overrun'] is not None
        assert payload['budget_overrun']['excess'] == 25.0
        assert len(outbox) == 1
        assert "Budget Alert: 'Food'" in outbox[0].subject


def test_live_rates_snapshot_and_endpoint(app, client):
    snap = get_exchange_rates_snapshot()
    assert 'rates' in snap and 'USD' in snap['rates']
    assert 'updated_at' in snap
    res = client.get('/api/v1/rates')
    assert res.status_code == 200
    assert res.get_json()['base'] == 'USD'
    assert convert_currency(100, 'USD', 'USD') == 100.0


def test_alembic_0001_and_0002_migrations_on_temp_sqlite():
    fd, path = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    old_url = os.environ.get('DATABASE_URL')
    try:
        os.environ['DATABASE_URL'] = f'sqlite:///{path}'
        migrated_app = create_app('dev')
        with migrated_app.app_context():
            alembic_upgrade(directory='migrations')
            from sqlalchemy import inspect
            tables = set(inspect(db.engine).get_table_names())
            assert {'users', 'expenses', 'budgets', 'incomes', 'recurring_expenses', 'savings_goals', 'audit_logs'}.issubset(tables)
            migrated_app.extensions['sqlalchemy'].engine.dispose()
    finally:
        if old_url is None:
            os.environ.pop('DATABASE_URL', None)
        else:
            os.environ['DATABASE_URL'] = old_url
        if os.path.exists(path):
            os.remove(path)
