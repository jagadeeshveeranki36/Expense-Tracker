"""CSV import/export, formula injection sanitization, Excel and PDF ledger download tests."""

import io
import re

from openpyxl import load_workbook


def _login_web(client, email, password):
    q = client.get('/auth/refresh-captcha').get_json()['question']
    m = re.search(r'(\d+)\s*([+\-*])\s*(\d+)', q)
    a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
    ans = str(a + b if op == '+' else (a - b if op == '-' else a * b))
    client.post('/auth/login', data={'email': email, 'password': password, 'security_answer': ans})


def test_csv_import_error_report_and_formula_exports(app, client, user_factory):
    user_factory(username='csv_user', email='csv@example.com', password='ValidPassword!123', currency='USD')
    _login_web(client, 'csv@example.com', 'ValidPassword!123')

    # CSV with 1 valid formula-like row and 2 bad rows
    csv_body = (
        "Date,Category,Description,Amount,Currency\n"
        "2026-12-01,Food,=CMD|'/C calc'!A0,42.50,USD\n"
        "bad-date,Travel,Taxi,10.00,USD\n"
        "2026-12-02,Bills,Electric,-5,USD\n"
    ).encode('utf-8')

    imp = client.post(
        '/expenses/import/csv',
        data={'file': (io.BytesIO(csv_body), 'test.csv')},
        content_type='multipart/form-data',
        follow_redirects=True,
    )
    assert imp.status_code == 200
    assert b'Row 3' in imp.data
    assert b'Row 4' in imp.data

    # CSV export must escape leading '=' with a single quote
    csv_out = client.get('/expenses/export/csv')
    assert csv_out.status_code == 200
    assert b"'=CMD" in csv_out.data

    # Excel export must escape leading '=' with a single quote
    xlsx_out = client.get('/expenses/export/excel')
    assert xlsx_out.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_out.data))
    ws = wb.active
    assert str(ws.cell(row=2, column=4).value).startswith("'=")

    # PDF export & CSV template
    pdf_out = client.get('/expenses/export/pdf')
    assert pdf_out.status_code == 200
    assert pdf_out.data.startswith(b'%PDF-')

    tmpl = client.get('/expenses/import/template')
    assert tmpl.status_code == 200
    assert b'Date,Category,Description,Amount,Currency' in tmpl.data

    # Exercise web filtering/sorting, add/edit/delete, dashboard, reports, and profile routes
    client.post(
        '/expenses/add',
        data={
            'amount': '19.50',
            'currency': 'USD',
            'category': 'Travel',
            'description': 'Airport train',
            'date': '2026-12-03',
        },
        follow_redirects=True,
    )
    for sort_key in ('latest', 'oldest', 'highest', 'lowest'):
        f_resp = client.get(
            f'/expenses/?category=Travel&search=train&date_from=2026-12-01&date_to=2026-12-31&min_amount=1&max_amount=1000&sort={sort_key}'
        )
        assert f_resp.status_code == 200

    assert client.get('/dashboard').status_code == 200
    assert client.get('/reports/').status_code == 200

    # Legacy /api/* compatibility endpoints
    assert client.get('/api/rates').status_code == 200
    assert client.get('/api/reports/summary').status_code == 200
    assert client.post('/api/budgets', json={'category': 'Travel', 'limit': 150.0, 'currency': 'USD'}).status_code == 200
    assert client.get('/api/budgets').status_code == 200
    assert client.delete('/api/budgets/Travel').status_code == 200

    c_api = client.post(
        '/api/expenses',
        json={'amount': 12.0, 'category': 'Food', 'description': 'Snack', 'date': '2026-12-03'},
    )
    assert c_api.status_code == 201
    eid = c_api.get_json()['expense']['id']
    assert len(client.get('/api/expenses').get_json()) >= 1
    assert client.put(f'/api/expenses/{eid}', json={'amount': 14.0, 'description': 'Snack2'}).status_code == 200
    assert client.delete(f'/api/expenses/{eid}').status_code == 200

    # Web GDPR download & profile
    assert client.get('/auth/profile').status_code == 200
    assert client.get('/auth/export-data').status_code == 200
