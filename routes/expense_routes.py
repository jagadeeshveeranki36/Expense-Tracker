"""Expense CRUD, CSV import/export, Excel/PDF reports, budgets, and analytics view routes."""

import csv
import io
from datetime import datetime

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
from services.budget_service import BudgetService
from services.expense_service import ExpenseService
from utils.finance import CATEGORY_CHOICES, get_current_rates
from utils.spa import render_spa_or_template, spa_available

expense_bp = Blueprint('expense', __name__)


@expense_bp.route('/', methods=['GET'])
@login_required
def list_expenses():
    """Paginated expense ledger with sorting, searching, and summary stats."""
    if spa_available():
        return render_spa_or_template('expenses.html')

    rates = get_current_rates()
    page = request.args.get('page', 1, type=int)
    query, filters = ExpenseRepository.build_filtered_query(
        current_user.id, request.args, current_user.currency, rates
    )

    matching_all = query.all()
    filtered_count = len(matching_all)
    filtered_total = sum(exp.amount_in(current_user.currency, rates) for exp in matching_all)
    filtered_average = (filtered_total / filtered_count) if filtered_count > 0 else 0.0

    pagination = query.paginate(page=page, per_page=10, error_out=False)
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
        if overrun:
            sym = current_user.currency_symbol
            flash(
                f"Overspending Alert! Your '{overrun['category']}' expenses ({sym}{overrun['spend']:,.2f}) "
                f"have exceeded your monthly limit of {sym}{overrun['limit']:,.2f}!",
                "warning",
            )
        flash('Expense recorded successfully!', 'success')
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{getattr(form, field).label.text}: {error}", 'danger')

    return redirect(request.referrer or url_for('dashboard.index'))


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
        if overrun:
            sym = current_user.currency_symbol
            flash(
                f"Overspending Alert! Your '{overrun['category']}' expenses ({sym}{overrun['spend']:,.2f}) "
                f"have exceeded your monthly limit of {sym}{overrun['limit']:,.2f}!",
                "warning",
            )
        flash('Expense updated successfully!', 'success')
        return redirect(url_for('expense.list_expenses'))

    return render_template('edit_expense.html', form=form, expense=expense)


@expense_bp.route('/delete/<int:id>', methods=['POST'])
@login_required
def delete_expense(id: int):
    """CRUD: Delete an expense."""
    try:
        ExpenseService.delete_expense(current_user, id)
        flash('Expense has been deleted.', 'success')
    except LookupError:
        flash('Unauthorized action.', 'danger')
    return redirect(request.referrer or url_for('expense.list_expenses'))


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
    writer.writerow(['Date', 'Category', 'Description', 'Amount', 'Currency'])
    writer.writerow([datetime.now().strftime('%Y-%m-%d'), 'Food', 'Team Lunch', '450.00', current_user.currency])
    writer.writerow([datetime.now().strftime('%Y-%m-%d'), 'Travel', 'Metro Pass', '120.00', current_user.currency])

    response = Response(output.getvalue(), mimetype='text/csv')
    response.headers['Content-Disposition'] = 'attachment; filename=expense_import_template.csv'
    return response


@expense_bp.route('/import/csv', methods=['POST'])
@login_required
def import_csv():
    """Imports CSV expenses and builds a detailed per-row error report for skipped rows."""
    file = request.files.get('file')
    if not file or not (file.filename or '').lower().endswith('.csv'):
        flash('Please upload a valid CSV file.', 'danger')
        return redirect(url_for('expense.list_expenses'))

    try:
        raw_bytes = file.stream.read()
        imported_count, row_errors = ExpenseService.import_csv_bytes(current_user, raw_bytes)
        if request.headers.get('Accept') == 'application/json':
            return jsonify({'imported_count': imported_count, 'errors': row_errors}), 200
        if row_errors:
            session['csv_import_errors'] = row_errors

        if imported_count > 0 and row_errors:
            flash(f'Imported {imported_count} entries with {len(row_errors)} skipped row(s). See error report below.', 'warning')
        elif imported_count > 0:
            flash(f'Successfully imported {imported_count} expense entries!', 'success')
        else:
            flash('No valid expense rows found in the uploaded CSV. Check the row errors below.', 'danger')
    except Exception as e:
        flash(f'Failed to import CSV: {str(e)}', 'danger')

    return redirect(url_for('expense.list_expenses'))


@expense_bp.route('/reports')
@login_required
def reports():
    """Interactive Financial Analytics dashboard view."""
    return render_template('reports.html')


def check_budget_warning(category: str, month: int, year: int, rates=None) -> None:
    """Wrapper preserving direct budget warning flash behavior."""
    overrun = BudgetService.evaluate_overrun(current_user, category, month, year, rates=rates)
    if overrun:
        sym = current_user.currency_symbol
        flash(
            f"Overspending Alert! Your '{category}' expenses ({sym}{overrun['spend']:,.2f}) "
            f"have exceeded your monthly limit of {sym}{overrun['limit']:,.2f}!",
            "warning",
        )
