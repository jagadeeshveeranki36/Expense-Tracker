"""Landing & authenticated dashboard routes backed by cached DashboardService."""

from flask import Blueprint, redirect, render_template, url_for
from flask_login import current_user, login_required

from forms.expense_form import ExpenseForm
from repositories.expense_repository import ExpenseRepository
from services.dashboard_service import DashboardService
from utils.finance import get_current_rates

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/')
def landing():
    """Renders the landing hero page."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))
    return render_template('index.html')


@dashboard_bp.route('/login')
def login_shortcut():
    return redirect(url_for('auth.login'))


@dashboard_bp.route('/register')
def register_shortcut():
    return redirect(url_for('auth.register'))


@dashboard_bp.route('/forgot-password')
def forgot_password_shortcut():
    return redirect(url_for('auth.forgot_password'))


@dashboard_bp.route('/profile')
def profile_shortcut():
    return redirect(url_for('auth.profile'))


@dashboard_bp.route('/dashboard')
@login_required
def index():
    """Renders the main user dashboard using read-time base-USD currency conversion & cached aggregates."""
    summary = DashboardService.get_dashboard_summary(current_user)
    recent_transactions = ExpenseRepository.list_recent_for_user(current_user.id, limit=6)
    rates = get_current_rates()

    quick_add_form = ExpenseForm()
    if current_user.currency in rates:
        quick_add_form.currency.data = current_user.currency

    return render_template(
        'dashboard.html',
        total_expenses=summary['total_expenses'],
        total_income=summary['total_income'],
        net_balance=summary['net_balance'],
        monthly_income=summary['monthly_income'],
        savings_rate_pct=summary['savings_rate_pct'],
        monthly_total=summary['monthly_total'],
        monthly_count=summary['monthly_count'],
        prev_month_total=summary['prev_month_total'],
        month_delta_pct=summary['month_delta_pct'],
        daily_average=summary['daily_average'],
        recent_transactions=recent_transactions,
        category_summary=summary['category_summary'],
        highest_cat=summary['highest_cat'],
        highest_amt=summary['highest_amt'],
        overspent_categories=summary['overspent_categories'],
        total_budget_limit=summary['total_budget_limit'],
        budget_utilization_pct=summary['budget_utilization_pct'],
        conversions=summary['conversions'],
        current_month_label=summary['current_month_label'],
        form=quick_add_form,
    )
