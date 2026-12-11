"""GDPR full personal data export service."""

from datetime import datetime, timezone
from typing import Any

from models.user import User
from repositories.budget_repository import BudgetRepository
from repositories.category_tag_repository import CategoryTagRepository
from repositories.expense_repository import ExpenseRepository
from services.audit_service import AuditService
from services.expense_service import ExpenseService
from services.goal_service import GoalService
from services.income_service import IncomeService
from services.recurring_service import RecurringService
from utils.finance import get_current_rates


def build_gdpr_export(user: User) -> dict[str, Any]:
    """Exports all personal financial, configuration, and audit data for a user."""
    rates = get_current_rates()
    expenses = ExpenseRepository.list_all_for_user(user.id)
    budgets = BudgetRepository.list_all_for_user(user.id)

    AuditService.log_event('gdpr_data_export', user_id=user.id)

    return {
        'exported_at': datetime.now(timezone.utc).isoformat(),
        'account': {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'bank_name': user.bank_name,
            'currency': user.currency,
            'email_verified': bool(user.email_verified),
            'created_at': user.created_at.strftime('%Y-%m-%d %H:%M:%S') if user.created_at else None,
        },
        'custom_categories': [c.to_dict() for c in CategoryTagRepository.list_categories(user.id)],
        'tags': [t.to_dict() for t in CategoryTagRepository.list_tags(user.id)],
        'expenses': [ExpenseService.serialize_expense(e, user.currency, rates) for e in expenses],
        'incomes': IncomeService.list_incomes(user),
        'budgets': [
            {
                'id': b.id,
                'category': b.category,
                'monthly_limit': b.monthly_limit,
                'currency': b.currency,
                'base_limit_usd': b.base_limit_usd,
                'month': b.month,
                'year': b.year,
            }
            for b in budgets
        ],
        'recurring_expenses': RecurringService.list_for_user(user),
        'savings_goals': GoalService.list_goals(user),
        'audit_logs': AuditService.list_for_user(user.id, limit=500),
    }
