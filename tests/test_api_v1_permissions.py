"""Cross-user permission isolation, API v1 pagination/filtering, error handling, and Swagger docs tests."""

import io
from datetime import date


def test_cross_user_isolation_across_all_v1_endpoints(app, client, user_factory, auth_headers):
    alice = user_factory(username='alice_iso', email='alice.iso@example.com', currency='USD')
    bob = user_factory(username='bob_iso', email='bob.iso@example.com', currency='USD')
    alice_hdr = auth_headers(alice)
    bob_hdr = auth_headers(bob)

    # Alice creates one of every user-owned resource
    exp = client.post(
        '/api/v1/expenses',
        headers=alice_hdr,
        json={'amount': 25.0, 'category': 'Food', 'description': 'Secret lunch', 'date': date.today().strftime('%Y-%m-%d')},
    ).get_json()['expense']
    att = client.post(
        f"/api/v1/expenses/{exp['id']}/receipt",
        headers=alice_hdr,
        data={'receipt': (io.BytesIO(b'%PDF-1.4\n%%EOF'), 'secret.pdf')},
        content_type='multipart/form-data',
    ).get_json()['attachment']
    inc = client.post(
        '/api/v1/incomes',
        headers=alice_hdr,
        json={'amount': 5000.0, 'source': 'Salary', 'date': date.today().strftime('%Y-%m-%d')},
    ).get_json()['income']
    bud = client.post(
        '/api/v1/budgets',
        headers=alice_hdr,
        json={'category': 'Food', 'limit': 200.0},
    ).get_json()['budget']
    cat = client.post(
        '/api/v1/categories',
        headers=alice_hdr,
        json={'name': 'Crypto', 'icon': 'cpu', 'color': '#8b5cf6'},
    ).get_json()['category']
    tag = client.post(
        '/api/v1/tags',
        headers=alice_hdr,
        json={'name': 'work-trip', 'color': '#0ea5e9'},
    ).get_json()['tag']
    rec = client.post(
        '/api/v1/recurring',
        headers=alice_hdr,
        json={'amount': 15.0, 'category': 'Bills', 'frequency': 'monthly', 'next_run_date': date.today().strftime('%Y-%m-%d')},
    ).get_json()['recurring']
    goal = client.post(
        '/api/v1/goals',
        headers=alice_hdr,
        json={'title': 'Emergency Fund', 'target_amount': 1000.0},
    ).get_json()['goal']

    # Bob MUST NOT read, modify, or delete any of Alice's resources
    assert client.get('/api/v1/expenses', headers=bob_hdr).get_json()['items'] == []
    assert client.get(f"/api/v1/expenses/{exp['id']}", headers=bob_hdr).status_code == 404
    assert client.put(f"/api/v1/expenses/{exp['id']}", headers=bob_hdr, json={'amount': 1.0}).status_code == 404
    assert client.delete(f"/api/v1/expenses/{exp['id']}", headers=bob_hdr).status_code == 404
    assert client.get(f"/api/v1/expenses/{exp['id']}/receipt/{att['id']}", headers=bob_hdr).status_code == 404
    assert client.delete(f"/api/v1/expenses/{exp['id']}/receipt/{att['id']}", headers=bob_hdr).status_code == 404

    assert client.put(f"/api/v1/incomes/{inc['id']}", headers=bob_hdr, json={'amount': 1.0}).status_code == 404
    assert client.delete(f"/api/v1/incomes/{inc['id']}", headers=bob_hdr).status_code == 404
    assert client.delete(f"/api/v1/budgets/{bud['id']}", headers=bob_hdr).status_code == 404
    assert client.put(f"/api/v1/categories/{cat['id']}", headers=bob_hdr, json={'name': 'Hacked'}).status_code == 404
    assert client.delete(f"/api/v1/categories/{cat['id']}", headers=bob_hdr).status_code == 404
    assert client.delete(f"/api/v1/tags/{tag['id']}", headers=bob_hdr).status_code == 404
    assert client.put(f"/api/v1/recurring/{rec['id']}", headers=bob_hdr, json={'amount': 1.0}).status_code == 404
    assert client.delete(f"/api/v1/recurring/{rec['id']}", headers=bob_hdr).status_code == 404
    assert client.post(f"/api/v1/goals/{goal['id']}/contribute", headers=bob_hdr, json={'amount': 50.0}).status_code == 404
    assert client.delete(f"/api/v1/goals/{goal['id']}", headers=bob_hdr).status_code == 404


def test_api_v1_pagination_filtering_errors_and_swagger_docs(app, client, user_factory, auth_headers):
    user = user_factory(username='page_user', email='page@example.com', currency='USD')
    hdr = auth_headers(user)

    for i in range(5):
        client.post(
            '/api/v1/expenses',
            headers=hdr,
            json={
                'amount': 10.0 + i,
                'category': 'Food' if i % 2 == 0 else 'Travel',
                'description': f'Item {i}',
                'date': '2026-12-01',
                'tags': ['alpha'] if i < 2 else ['beta'],
            },
        )

    p1 = client.get('/api/v1/expenses?page=1&per_page=2', headers=hdr)
    assert p1.status_code == 200
    body = p1.get_json()
    assert len(body['items']) == 2
    assert body['meta']['total'] == 5
    assert body['meta']['pages'] == 3

    filtered = client.get('/api/v1/expenses?tag=alpha&category=Food', headers=hdr)
    assert filtered.status_code == 200
    assert filtered.get_json()['meta']['total'] == 1

    # Validation & Auth error formats
    bad = client.post('/api/v1/expenses', headers=hdr, json={'amount': -5})
    assert bad.status_code == 400
    assert bad.get_json()['error'] == 'ValidationError'
    assert client.get('/api/v1/expenses').status_code == 401

    # OpenAPI spec & Swagger UI
    spec = client.get('/api/apispec.json')
    assert spec.status_code == 200
    assert '/api/v1/expenses' in spec.get_json().get('paths', {})

    docs = client.get('/api/docs/')
    assert docs.status_code == 200
