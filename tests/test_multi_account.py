"""Multi-account session switcher tests (up to 5 linked accounts)."""

import re


def _solve(client):
    q = client.get('/auth/refresh-captcha').get_json()['question']
    m = re.search(r'(\d+)\s*([+\-*])\s*(\d+)', q)
    a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
    return str(a + b if op == '+' else (a - b if op == '-' else a * b))


def test_multi_account_linking_switching_and_limit_5(app, client, user_factory):
    users = [
        user_factory(
            username=f'acct_{i}',
            email=f'acct{i}@example.com',
            password='MultiPassword!123',
            bank_name=f'Bank {i}',
            currency='USD' if i % 2 == 0 else 'INR',
        )
        for i in range(6)
    ]

    # Log in accounts 0..4 into the same browser session
    for i in range(5):
        ans = _solve(client)
        r = client.post(
            '/auth/login?add_account=1' if i > 0 else '/auth/login',
            data={'email': f'acct{i}@example.com', 'password': 'MultiPassword!123', 'security_answer': ans},
            follow_redirects=False,
        )
        assert r.status_code == 302

    # Active user is acct_4; switch to acct_0 via web route
    sw = client.get(f'/auth/switch-account/{users[0].id}', follow_redirects=True)
    assert sw.status_code == 200
    assert b'Switched to account: acct_0' in sw.data

    # 6th account should be rejected cleanly with max 5 message
    ans = _solve(client)
    r6 = client.post(
        '/auth/login?add_account=1',
        data={'email': 'acct5@example.com', 'password': 'MultiPassword!123', 'security_answer': ans},
        follow_redirects=True,
    )
    assert b'Maximum of 5 logged-in bank accounts reached' in r6.data

    # API list & switch
    accts_resp = client.get('/api/v1/accounts')
    assert accts_resp.status_code == 200
    assert len(accts_resp.get_json()['accounts']) == 5

    sw_api = client.post('/api/v1/accounts/switch', json={'user_id': users[2].id})
    assert sw_api.status_code == 200
    assert sw_api.get_json()['user']['username'] == 'acct_2'

    # Signing out of current account falls back to next active session account
    out = client.post('/auth/logout', follow_redirects=True)
    assert b'Signed out of previous account' in out.data
