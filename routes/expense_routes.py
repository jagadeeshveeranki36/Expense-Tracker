"""Expense CRUD, CSV import/export, Excel/PDF reports, budgets, and analytics view routes."""

import csv
import io
import math
from urllib.parse import urlparse

from flask import (
    Blueprint,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from flask_login import current_user, login_required

from forms.expense_form import ExpenseForm
from repositories.expense_repository import ExpenseRepository
from services.expense_service import SUPPORTED_IMPORT_EXTENSIONS, ExpenseService
from utils.finance import CATEGORY_CHOICES, get_current_rates, local_now, round_money

expense_bp = Blueprint('expense', __name__)


class _SlicePagination:
    """In-memory pagination wrapper avoiding duplicate SQL count/limit queries."""

    def __init__(self, items, page: int, per_page: int):
        self.total = len(items)
        self.per_page = per_page
        self.pages = max(1, math.ceil(self.total / per_page)) if self.total else 1
        self.page = min(max(page, 1), self.pages)
        start = (self.page - 1) * per_page
        self.items = items[start:start + per_page]
        self.has_prev = self.page > 1
        self.has_next = self.page < self.pages
        self.prev_num = self.page - 1 if self.has_prev else None
        self.next_num = self.page + 1 if self.has_next else None


def _safe_referrer_or(fallback_endpoint: str) -> str:
    ref = (request.referrer or '').strip()
    if ref:
        parsed = urlparse(ref)
        if not parsed.netloc or parsed.netloc == request.host:
            return ref
    return url_for(fallback_endpoint)


def _flash_budget_overrun(overrun) -> None:
    if not overrun:
        return
    sym = current_user.currency_symbol
    flash(
        f"Overspending Alert! Your '{overrun['category']}' expenses ({sym}{overrun['spend']:,.2f}) "
        f"have exceeded your monthly limit of {sym}{overrun['limit']:,.2f}!",
        "warning",
    )


@expense_bp.route('/', methods=['GET'])
@login_required
def list_expenses():
    """Paginated expense ledger with sorting, searching, and summary stats."""
    rates = get_current_rates()
    page = max(request.args.get('page', 1, type=int) or 1, 1)
    query, filters = ExpenseRepository.build_filtered_query(
        current_user.id, request.args, current_user.currency, rates
    )

    matching_all = query.all()
    filtered_count = len(matching_all)
    filtered_total = round_money(sum(exp.amount_in(current_user.currency, rates) for exp in matching_all))
    filtered_average = round_money(filtered_total / filtered_count) if filtered_count > 0 else 0.0

    pagination = _SlicePagination(matching_all, page=page, per_page=10)
    expenses = pagination.items

    form = ExpenseForm()
    if current_user.currency in rates:
        form.currency.data = current_user.currency

    csv_import_errors = session.pop('csv_import_errors', [])

    return render_template(
        'expenses.html',
        expenses=expenses,
        pagination=pagination,
        form=form,
        categories=CATEGORY_CHOICES,
        selected_category=filters['category'],
        search_query=filters['search'],
        date_from=filters['date_from'],
        date_to=filters['date_to'],
        min_amount=filters['min_amount'],
        max_amount=filters['max_amount'],
        sort_order=filters['sort'],
        filtered_count=filtered_count,
        filtered_total=filtered_total,
        filtered_average=filtered_average,
        csv_import_errors=csv_import_errors,
    )


@expense_bp.route('/add', methods=['POST'])
@login_required
def add_expense():
    """CRUD: Add a new expense storing canonical USD + original currency + entry rate."""
    form = ExpenseForm()
    if form.validate_on_submit():
        _expense, overrun = ExpenseService.create_expense(
            user=current_user,
            amount=float(form.amount.data),
            currency=form.currency.data,
            category=form.category.data,
            description=form.description.data or '',
            exp_date=form.date.data,
        )
        _flash_budget_overrun(overrun)
        flash('Expense recorded successfully!', 'success')
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{getattr(form, field).label.text}: {error}", 'danger')

    return redirect(_safe_referrer_or('dashboard.index'))


@expense_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_expense(id: int):
    """CRUD: Edit existing expense cleanly updating canonical USD and entry rate."""
    expense = ExpenseRepository.get_for_user(id, current_user.id)
    if not expense:
        flash('Expense not found or unauthorized access.', 'danger')
        return redirect(url_for('expense.list_expenses'))

    form = ExpenseForm(obj=expense)
    if request.method == 'GET':
        form.amount.data = expense.original_amount if expense.original_amount > 0 else expense.amount
        form.currency.data = expense.currency or current_user.currency

    if form.validate_on_submit():
        _updated, overrun = ExpenseService.update_expense(
            user=current_user,
            expense_id=id,
            amount=float(form.amount.data),
            currency=form.currency.data,
            category=form.category.data,
            description=form.description.data or '',
            exp_date=form.date.data,
        )
        _flash_budget_overrun(overrun)
        flash('Expense updated successfully!', 'success')
        return redirect(url_for('expense.list_expenses'))

    return render_template('edit_expense.html', form=form, expense=expense)


@expense_bp.route('/delete/<int:id>', methods=['POST'])
@login_required
def delete_expense(id: int):
    """CRUD: Delete an expense (supports JSON in-place deletion to preserve scroll position)."""
    wants_json = request.headers.get('Accept') == 'application/json'
    try:
        ExpenseService.delete_expense(current_user, id)
        if wants_json:
            rates = get_current_rates()
            query, _ = ExpenseRepository.build_filtered_query(
                current_user.id, request.args, current_user.currency, rates
            )
            matching_all = query.all()
            cnt = len(matching_all)
            tot = round_money(sum(exp.amount_in(current_user.currency, rates) for exp in matching_all))
            avg = round_money(tot / cnt) if cnt > 0 else 0.0
            sym = current_user.currency_symbol
            return jsonify({
                'success': True,
                'message': 'Expense has been deleted.',
                'filtered_count': cnt,
                'filtered_total_formatted': f"{sym}{tot:,.2f}",
                'filtered_average_formatted': f"{sym}{avg:,.2f}",
            }), 200
        flash('Expense has been deleted.', 'success')
    except LookupError:
        if wants_json:
            return jsonify({'success': False, 'error': 'Unauthorized action.'}), 404
        flash('Unauthorized action.', 'danger')
    return redirect(_safe_referrer_or('expense.list_expenses'))


@expense_bp.route('/export/csv')
@login_required
def export_csv():
    """Exports CSV with formula-injection protection and dynamic user currency."""
    rates = get_current_rates()
    query, _ = ExpenseRepository.build_filtered_query(
        current_user.id, request.args, current_user.currency, rates
    )
    csv_text = ExpenseService.build_csv_export(current_user, query.all(), rates)
    response = Response(csv_text, mimetype='text/csv')
    response.headers['Content-Disposition'] = 'attachment; filename=expenses_export.csv'
    return response


@expense_bp.route('/export/excel')
@login_required
def export_excel():
    """Exports formatted Excel workbook with formula-injection protection."""
    rates = get_current_rates()
    query, _ = ExpenseRepository.build_filtered_query(
        current_user.id, request.args, current_user.currency, rates
    )
    excel_stream = ExpenseService.build_excel_export(current_user, query.all(), rates)
    return send_file(
        excel_stream,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="Expenses_Report.xlsx",
    )


@expense_bp.route('/export/pdf')
@login_required
def export_pdf():
    """Generates PDF reports using read-time converted amounts and safe Latin-1 text handling."""
    rates = get_current_rates()
    query, _ = ExpenseRepository.build_filtered_query(
        current_user.id, request.args, current_user.currency, rates
    )
    pdf_stream = ExpenseService.build_pdf_export(current_user, query.all(), rates)
    return send_file(
        pdf_stream,
        mimetype="application/pdf",
        as_attachment=True,
        download_name="expenses_report.pdf",
    )


@expense_bp.route('/import/template')
@login_required
def download_csv_template():
    """Downloads a sample CSV template for easy bulk expense import."""
    output = io.StringIO()
    writer = csv.writer(output)
    today_str = local_now(current_user).strftime('%Y-%m-%d')
    writer.writerow(['Date', 'Category', 'Description', 'Amount', 'Currency'])
    writer.writerow([today_str, 'Food', 'Team Lunch', '450.00', current_user.currency])
    writer.writerow([today_str, 'Travel', 'Metro Pass', '120.00', current_user.currency])

    response = Response(output.getvalue(), mimetype='text/csv')
    response.headers['Content-Disposition'] = 'attachment; filename=expense_import_template.csv'
    return response


@expense_bp.route('/import/csv', methods=['POST'])
@login_required
def import_csv():
    """Imports CSV, Excel, Word, or PDF statements with a per-row error report for skipped rows."""
    file = request.files.get('file')
    filename = (file.filename or '').strip() if file else ''
    ext = ''
    if '.' in filename:
        ext = '.' + filename.rsplit('.', 1)[1].lower()
    if not file or ext not in SUPPORTED_IMPORT_EXTENSIONS:
        flash('Unsupported file format. Please upload a CSV, Excel (.xlsx/.xlsm), Word (.docx), or PDF (.pdf) file.', 'danger')
        return redirect(url_for('expense.list_expenses'))

    try:
        raw_bytes = file.stream.read()
        result = ExpenseService.import_statement_with_summary(current_user, raw_bytes, filename)
        imported_count = int(result['imported_expenses'])
        imported_budgets = int(result['imported_budgets'])
        row_errors = list(result['errors'])
        if request.headers.get('Accept') == 'application/json':
            return jsonify({
                'imported_count': imported_count,
                'imported_budgets': imported_budgets,
                'errors': row_errors,
            }), 200
        if row_errors:
            session['csv_import_errors'] = [
                {'row': err['row'], 'reason': str(err['reason'])[:160]}
                for err in row_errors[:25]
            ]

        parts = []
        if imported_count > 0:
            parts.append(f'{imported_count} expense {"entry" if imported_count == 1 else "entries"}')
        if imported_budgets > 0:
            parts.append(f'{imported_budgets} category budget{"s" if imported_budgets != 1 else ""}')

        if parts and row_errors:
            flash(f"Imported {' and '.join(parts)} with {len(row_errors)} skipped row(s). See report below.", 'warning')
        elif parts:
            flash(f"Successfully imported {' and '.join(parts)}!", 'success')
        else:
            flash('No valid expense or budget rows found in the uploaded file. Check the report below.', 'danger')
    except Exception as e:
        flash(f'Failed to import file: {str(e)}', 'danger')

    return redirect(url_for('expense.list_expenses'))


@expense_bp.route('/reports')
@login_required
def reports():
    """Interactive Financial Analytics dashboard view."""
    return render_template('reports.html')
