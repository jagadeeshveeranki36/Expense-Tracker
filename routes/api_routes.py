"""Legacy /api/* REST endpoints delegating to the Phase 2 service layer."""

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required
from pydantic import ValidationError

from repositories.expense_repository import ExpenseRepository
from services.budget_service import BudgetService
from services.dashboard_service import DashboardService
from services.expense_service import ExpenseService
from utils.finance import get_current_rates, get_exchange_rates_snapshot
from utils.schemas import BudgetSetSchema, ExpenseCreateSchema, ExpenseUpdateSchema, extract_json_dict

api_bp = Blueprint('api', __name__)


def _pydantic_error_response(exc: ValidationError):
    details = [
        {'field': '.'.join(str(x) for x in err['loc']), 'message': err['msg']}
        for err in exc.errors()
    ]
    return jsonify({'error': 'Validation failed', 'details': details}), 400


@api_bp.route('/api/rates', methods=['GET'])
@login_required
def get_rates():
    """Returns current cached exchange rates and update timestamp."""
    snap = get_exchange_rates_snapshot()
    return jsonify({
        'base': 'USD',
        'rates': snap['rates'],
        'updated_at': snap['updated_at'],
        'source': snap['source'],
    })


@api_bp.route('/api/expenses', methods=['GET'])
@login_required
def get_expenses():
    """List all user expenses in JSON format with read-time currency display."""
    rates = get_current_rates()
    expenses = ExpenseRepository.list_all_for_user(current_user.id)
    return jsonify([ExpenseService.serialize_expense(exp, current_user.currency, rates) for exp in expenses])


@api_bp.route('/api/expenses', methods=['POST'])
@login_required
def create_expense_api():
    """REST API: Add a new expense validated via Pydantic."""
    try:
        raw = extract_json_dict(request)
        payload = ExpenseCreateSchema(**raw)
    except ValueError as exc:
        return jsonify({'error': 'Validation failed', 'message': str(exc)}), 400
    except ValidationError as exc:
        return _pydantic_error_response(exc)

    expense, _overrun = ExpenseService.create_expense(
        user=current_user,
        amount=payload.amount,
        currency=payload.currency,
        category=payload.category,
        description=payload.description or '',
        exp_date=payload.date,
        tag_names=payload.tags,
    )
    rates = get_current_rates()
    return jsonify({
        'success': True,
        'expense': ExpenseService.serialize_expense(expense, current_user.currency, rates),
    }), 201


@api_bp.route('/api/expenses/<int:id>', methods=['PUT'])
@login_required
def update_expense_api(id: int):
    """REST API: Update an existing expense validated via Pydantic."""
    try:
        raw = extract_json_dict(request)
        payload = ExpenseUpdateSchema(**raw)
    except ValueError as exc:
        return jsonify({'error': 'Validation failed', 'message': str(exc)}), 400
    except ValidationError as exc:
        return _pydantic_error_response(exc)

    try:
        ExpenseService.update_expense(
            user=current_user,
            expense_id=id,
            amount=payload.amount,
            currency=payload.currency,
            category=payload.category,
            description=payload.description,
            exp_date=payload.date,
            tag_names=payload.tags,
        )
    except LookupError:
        return jsonify({'error': 'Not found', 'message': 'Expense not found.'}), 404
    return jsonify({'success': True})


@api_bp.route('/api/expenses/<int:id>', methods=['DELETE'])
@login_required
def delete_expense_api(id: int):
    """REST API: Delete an expense."""
    try:
        ExpenseService.delete_expense(current_user, id)
    except LookupError:
        return jsonify({'error': 'Not found', 'message': 'Expense not found.'}), 404
    return jsonify({'success': True})


@api_bp.route('/api/reports/summary', methods=['GET'])
@login_required
def get_reports_summary():
    """Generates DB-agnostic aggregated analytics and currency-safe budget health."""
    return jsonify(DashboardService.get_reports_summary(current_user))


@api_bp.route('/api/budgets', methods=['GET'])
@login_required
def list_budgets():
    """Returns current month budgets for the authenticated user."""
    return jsonify(BudgetService.list_budgets(current_user))


@api_bp.route('/api/budgets', methods=['POST'])
@login_required
def set_budget():
    """Allows setting category-specific monthly budgets validated via Pydantic."""
    try:
        raw = extract_json_dict(request)
        payload = BudgetSetSchema(**raw)
    except ValueError as exc:
        return jsonify({'error': 'Validation failed', 'message': str(exc)}), 400
    except ValidationError as exc:
        return _pydantic_error_response(exc)

    b = BudgetService.set_budget(
        user=current_user,
        category=payload.category,
        limit=payload.limit,
        currency=payload.currency,
        month=payload.month,
        year=payload.year,
    )
    return jsonify({'success': True, 'limit': b.monthly_limit, 'currency': b.currency, 'category': b.category})


@api_bp.route('/api/budgets/<string:category>', methods=['DELETE'])
@login_required
def delete_budget(category: str):
    """Deletes a category's monthly budget for the current month."""
    try:
        BudgetService.delete_budget_by_category(current_user, category)
    except LookupError:
        return jsonify({'error': 'Not found'}), 404
    return jsonify({'success': True})
