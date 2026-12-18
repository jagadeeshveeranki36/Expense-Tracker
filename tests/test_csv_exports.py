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


def test_multiformat_statement_imports_report_csv_excel_word_and_pdf(app, client, user_factory):
    from datetime import date

    from docx import Document as DocxDocument
    from openpyxl import Workbook

    from models.expense import Expense

    user = user_factory(username='fmt_user', email='fmt@example.com', password='ValidPassword!123', currency='USD')
    _login_web(client, 'fmt@example.com', 'ValidPassword!123')

    # 1. Multi-section Monthly Expense Report CSV with banner currency hint, budget table, TOTAL row & Payment Method
    report_csv = (
        "Monthly Expense Report - December 2026 (amounts in INR)\n\n"
        "Category,Budget,Actual,Difference,% of Total Spend,Status\n"
        "Food & Groceries,8000,1850,6150,100.0%,Within budget\n"
        "Entertainment,2500,0,2500,0.0%,Within budget\n"
        "TOTAL,42500,1850,40650,100.0%,Within budget\n\n"
        "Transactions\n"
        "Date,Category,Description,Amount,Payment Method\n"
        "2026-12-03,Food & Groceries,Weekly vegetables and groceries (example row),1850,UPI\n"
        "2026-12-04,,,,\n"
        "2026-12-05,Food,,-,\n"
        "2026-12-06,,Sample blank row,N/A,\n"
        ",,,,\n"
        "Notes: Replace the example row above before uploading\n"
        "Prepared for monthly statement review\n"
    ).encode('utf-8')
    r_csv = client.post(
        '/expenses/import/csv',
        data={'file': (io.BytesIO(report_csv), 'monthly_report.csv')},
        headers={'Accept': 'application/json'},
        content_type='multipart/form-data',
    )
    assert r_csv.status_code == 200
    j_csv = r_csv.get_json()
    assert j_csv['imported_count'] == 1
    assert j_csv['imported_budgets'] == 2
    assert j_csv['errors'] == []

    # 1b. Summary-only report (no Transactions table) + short dates/UTF-16/no-date items
    summary_only_csv = (
        "Monthly Expense Report - November 2026 (amounts in INR)\n\n"
        "Category,Budget,Actual,Difference,% of Total Spend,Status\n"
        "Travel & Transport,3000,950,2050,100.0%,Within budget\n"
        "TOTAL,3000,950,2050,100.0%,Within budget\n"
    ).encode('utf-16')
    r_sum = client.post(
        '/expenses/import/csv',
        data={'file': (io.BytesIO(summary_only_csv), 'summary_nov.csv')},
        headers={'Accept': 'application/json'},
        content_type='multipart/form-data',
    )
    assert r_sum.status_code == 200
    assert r_sum.get_json()['imported_count'] == 1
    assert r_sum.get_json()['imported_budgets'] == 1
    assert r_sum.get_json()['errors'] == []

    # 1c. No-date Item/Price table + grouped short-date statement rows
    nodate_csv = (
        "Item,Category,Cost,Currency\n"
        "Team Coffee,Food & Groceries,450,INR\n"
        "Desk Lamp,Shopping,1200,INR\n"
    ).encode('utf-8')
    r_nd = client.post(
        '/expenses/import/csv',
        data={'file': (io.BytesIO(nodate_csv), 'items.csv')},
        headers={'Accept': 'application/json'},
        content_type='multipart/form-data',
    )
    assert r_nd.status_code == 200
    assert r_nd.get_json()['imported_count'] == 2
    assert r_nd.get_json()['errors'] == []

    # 2. Excel (.xlsx) import with banner, native date cell, and Debit/Credit columns
    wb = Workbook()
    ws = wb.active
    ws.append(['Monthly Expense Summary (amounts in USD)'])
    ws.append(['Date', 'Category', 'Merchant', 'Debit', 'Credit'])
    ws.append([date(2026, 12, 4), 'Travel & Transport', 'Metro Card', 25.50, None])
    ws.append([date(2026, 12, 5), 'Bills & Utilities', 'Cashback Credit', None, 10.00])
    xlsx_buf = io.BytesIO()
    wb.save(xlsx_buf)
    r_xlsx = client.post(
        '/expenses/import/csv',
        data={'file': (io.BytesIO(xlsx_buf.getvalue()), 'statement.xlsx')},
        headers={'Accept': 'application/json'},
        content_type='multipart/form-data',
    )
    assert r_xlsx.status_code == 200
    assert r_xlsx.get_json()['imported_count'] == 1
    assert r_xlsx.get_json()['errors'] == []

    # 3. Word (.docx) import with paragraph currency hint + structured table
    doc = DocxDocument()
    doc.add_paragraph('Expenses Ledger - Q4 (amounts in EUR)')
    tbl = doc.add_table(rows=2, cols=4)
    for col_i, title in enumerate(['Date', 'Category', 'Description', 'Amount']):
        tbl.cell(0, col_i).text = title
    for col_i, val in enumerate(['2026-12-06', 'Shopping & Retail', 'Bookstore', '32.00']):
        tbl.cell(1, col_i).text = val
    docx_buf = io.BytesIO()
    doc.save(docx_buf)
    r_docx = client.post(
        '/expenses/import/csv',
        data={'file': (io.BytesIO(docx_buf.getvalue()), 'ledger.docx')},
        headers={'Accept': 'application/json'},
        content_type='multipart/form-data',
    )
    assert r_docx.status_code == 200
    assert r_docx.get_json()['imported_count'] == 1
    assert r_docx.get_json()['errors'] == []

    # 4. PDF (.pdf) round-trip import using app's own exported PDF ledger
    pdf_bytes = client.get('/expenses/export/pdf').data
    assert pdf_bytes.startswith(b'%PDF-')
    r_pdf = client.post(
        '/expenses/import/csv',
        data={'file': (io.BytesIO(pdf_bytes), 'expenses_report.pdf')},
        headers={'Accept': 'application/json'},
        content_type='multipart/form-data',
    )
    assert r_pdf.status_code == 200
    assert r_pdf.get_json()['imported_count'] == 6
    assert r_pdf.get_json()['errors'] == []

    # 5. Unsupported extension rejected cleanly
    bad_ext = client.post(
        '/expenses/import/csv',
        data={'file': (io.BytesIO(b'bad'), 'malware.exe')},
        content_type='multipart/form-data',
        follow_redirects=True,
    )
    assert bad_ext.status_code == 200
    assert b'Unsupported file format' in bad_ext.data

    from models.budget import Budget

    with app.app_context():
        exps = Expense.query.filter_by(user_id=user.id).order_by(Expense.id.asc()).all()
        assert len(exps) == 12
        assert exps[0].category == 'Food'
        assert exps[0].currency == 'INR'
        assert exps[0].original_amount == 1850.0
        assert 'UPI' in exps[0].description
        assert exps[1].category == 'Travel'
        assert exps[1].original_amount == 950.0
        assert exps[4].category == 'Travel'
        assert exps[5].category == 'Shopping'
        assert exps[5].currency == 'EUR'
        dec_budgets = Budget.query.filter_by(user_id=user.id, month=12, year=2026).all()
        assert len(dec_budgets) == 2
