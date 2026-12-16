"""Budget management and overspend alerting service."""

from datetime import datetime, timezone
from typing import Any, Optional

from models.budget import Budget
from models.user import User
from repositories.budget_repository import BudgetRepository
from repositories.expense_repository import ExpenseRepository
from services.category_tag_service import CategoryTagService
from services.mail_service import send_budget_overrun_email
from utils.cache import budget_alert_key, cache_store, invalidate_user_cache
from utils.finance import convert_to_usd, get_current_rates, month_date_bounds, round_money


class BudgetService:
    @staticmethod
    def list_budgets(user: User, month: Optional[int] = None, year: Optional[int] = None) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        m = month or now.month
        y = year or now.year
        rates = get_current_rates()
        budgets = BudgetRepository.list_for_period(user.id, m, y)
        return [
            {
                'id': b.id,
                'category': b.category,
                'limit': round_money(b.limit_in(user.currency, rates)),
                'original_limit': round_money(b.monthly_limit),
                'currency': b.currency,
                'month': b.month,
                'year': b.year,
            }
            for b in budgets
        ]

    @staticmethod
    def set_budget(
        user: User,
        category: str,
        limit: float,
        currency: Optional[str] = None,
        month: Optional[int] = None,
        year: Optional[int] = None,
    ) -> Budget:
        now = datetime.now(timezone.utc)
        m = month or now.month
        y = year or now.year
        rates = get_current_rates()
        resolved_cat = CategoryTagService.resolve_valid_category(user.id, category)
        budget_cur = (currency or user.currency).upper()
        if budget_cur not in rates:
            budget_cur = user.currency
        base_usd = convert_to_usd(limit, budget_cur, rates)

        budget = BudgetRepository.get_by_category_period(user.id, resolved_cat, m, y)
        if budget:
            budget.monthly_limit = limit
            budget.currency = budget_cur
            budget.base_limit_usd = base_usd
        else:
            budget = Budget(
                user_id=user.id,
                category=resolved_cat,
                monthly_limit=limit,
                currency=budget_cur,
                base_limit_usd=base_usd,
                month=m,
                year=y,
            )

        saved = BudgetRepository.save(budget)
        invalidate_user_cache(user.id)
        cache_store.delete_key(budget_alert_key(user.id, y, m, resolved_cat))
        return saved

    @staticmethod
    def delete_budget_by_id(user: User, budget_id: int) -> None:
        budget = BudgetRepository.get_for_user(budget_id, user.id)
        if not budget:
            raise LookupError('Budget not found.')
        cache_store.delete_key(budget_alert_key(user.id, budget.year, budget.month, budget.category))
        BudgetRepository.delete(budget)
        invalidate_user_cache(user.id)

    @staticmethod
    def delete_budget_by_category(user: User, category: str, month: Optional[int] = None, year: Optional[int] = None) -> None:
        now = datetime.now(timezone.utc)
        m = month or now.month
        y = year or now.year
        budget = BudgetRepository.get_by_category_period(user.id, category, m, y)
        if not budget:
            raise LookupError('Budget not found.')
        cache_store.delete_key(budget_alert_key(user.id, y, m, category))
        BudgetRepository.delete(budget)
        invalidate_user_cache(user.id)

    @staticmethod
    def evaluate_overrun(
        user: User,
        category: str,
        month: int,
        year: int,
        rates: Optional[dict[str, float]] = None,
        notify_email: bool = True,
    ) -> Optional[dict[str, Any]]:
        """Checks if a category monthly budget is exceeded; deduplicates overrun emails within the current month."""
        budget = BudgetRepository.get_by_category_period(user.id, category, month, year)
        if not budget or budget.monthly_limit <= 0:
            return None

        rate_map = rates or get_current_rates()
        start_date, end_date = month_date_bounds(year, month)
        expenses = ExpenseRepository.list_in_range(user.id, start_date, end_date, category=category)
        total_spend = sum(exp.amount_in(user.currency, rate_map) for exp in expenses)
        limit_display = budget.limit_in(user.currency, rate_map)

        if total_spend > limit_display:
            now = datetime.now(timezone.utc)
            alert_key = budget_alert_key(user.id, year, month, category)
            is_current_month = (month == now.month and year == now.year)
            if notify_email and user.email and is_current_month and cache_store.get_json(alert_key) is None:
                sent = send_budget_overrun_email(
                    user_email=user.email,
                    username=user.username,
                    category=category,
                    spend_display=total_spend,
                    limit_display=limit_display,
                    currency_symbol=user.currency_symbol,
                    currency_code=user.currency,
                )
                if sent:
                    cache_store.set_json(alert_key, {'sent': True}, ttl_seconds=86400 * 32)
            return {
                'category': category,
                'spend': round_money(total_spend),
                'limit': round_money(limit_display),
                'excess': round_money(total_spend - limit_display),
            }
        return None
