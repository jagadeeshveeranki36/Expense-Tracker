"""Recurring expense management and scheduled execution service."""

import calendar
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from models.recurring import RecurringExpense
from models.user import User
from repositories.recurring_repository import RecurringRepository
from repositories.user_repository import UserRepository
from services.category_tag_service import CategoryTagService
from services.expense_service import ExpenseService
from utils.cache import invalidate_user_cache
from utils.finance import convert_to_usd, get_current_rates, round_money


def advance_run_date(current_date: date, frequency: str) -> date:
    """Computes the next occurrence date cleanly for daily, weekly, or monthly schedules."""
    if frequency == 'daily':
        return current_date + timedelta(days=1)
    if frequency == 'weekly':
        return current_date + timedelta(days=7)
    # monthly: preserve day clipped to end-of-month
    year = current_date.year + (1 if current_date.month == 12 else 0)
    month = 1 if current_date.month == 12 else current_date.month + 1
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(current_date.day, max_day))


class RecurringService:
    @staticmethod
    def serialize(item: RecurringExpense, target_currency: str, rates: dict[str, float]) -> dict[str, Any]:
        return {
            'id': item.id,
            'amount': round_money(item.amount_in(target_currency, rates)),
            'original_amount': round_money(item.original_amount),
            'currency': item.currency,
            'category': item.category,
            'description': item.description or '',
            'frequency': item.frequency,
            'next_run_date': item.next_run_date.strftime('%Y-%m-%d'),
            'last_run_at': item.last_run_at.strftime('%Y-%m-%d %H:%M:%S') if item.last_run_at else None,
            'is_active': item.is_active,
        }

    @staticmethod
    def list_for_user(user: User) -> list[dict[str, Any]]:
        rates = get_current_rates()
        return [
            RecurringService.serialize(r, user.currency, rates)
            for r in RecurringRepository.list_for_user(user.id)
        ]

    @staticmethod
    def create_recurring(
        user: User,
        amount: float,
        currency: Optional[str],
        category: str,
        description: str,
        frequency: str,
        next_run_date: date,
        is_active: bool = True,
    ) -> RecurringExpense:
        rates = get_current_rates()
        cur = (currency or user.currency).upper()
        if cur not in rates:
            cur = user.currency
        resolved_cat = CategoryTagService.resolve_valid_category(user.id, category)
        entry_rate = float(rates.get(cur, 1.0))
        base_usd = convert_to_usd(amount, cur, rates)

        item = RecurringExpense(
            user_id=user.id,
            original_amount=float(amount),
            currency=cur,
            base_amount_usd=base_usd,
            exchange_rate=entry_rate,
            category=resolved_cat,
            description=(description or '').strip()[:255],
            frequency=frequency,
            next_run_date=next_run_date,
            is_active=is_active,
        )
        saved = RecurringRepository.save(item)
        invalidate_user_cache(user.id)
        return saved

    @staticmethod
    def update_recurring(
        user: User,
        recurring_id: int,
        amount: Optional[float] = None,
        currency: Optional[str] = None,
        category: Optional[str] = None,
        description: Optional[str] = None,
        frequency: Optional[str] = None,
        next_run_date: Optional[date] = None,
        is_active: Optional[bool] = None,
    ) -> RecurringExpense:
        item = RecurringRepository.get_for_user(recurring_id, user.id)
        if not item:
            raise LookupError('Recurring rule not found.')
        rates = get_current_rates()
        orig_amt = amount if amount is not None else item.original_amount
        cur = (currency or item.currency or user.currency).upper()
        if cur not in rates:
            cur = item.currency or user.currency
        item.original_amount = float(orig_amt)
        item.currency = cur
        item.exchange_rate = float(rates.get(cur, 1.0))
        item.base_amount_usd = convert_to_usd(orig_amt, cur, rates)

        if category is not None:
            item.category = CategoryTagService.resolve_valid_category(user.id, category)
        if description is not None:
            item.description = description.strip()[:255]
        if frequency is not None:
            item.frequency = frequency
        if next_run_date is not None:
            item.next_run_date = next_run_date
        if is_active is not None:
            item.is_active = is_active

        saved = RecurringRepository.save(item)
        invalidate_user_cache(user.id)
        return saved

    @staticmethod
    def delete_recurring(user: User, recurring_id: int) -> None:
        item = RecurringRepository.get_for_user(recurring_id, user.id)
        if not item:
            raise LookupError('Recurring rule not found.')
        RecurringRepository.delete(item)
        invalidate_user_cache(user.id)

    @staticmethod
    def process_due(as_of: Optional[date] = None, user_id: Optional[int] = None) -> int:
        """Materializes due recurring expenses up to `as_of` and advances `next_run_date`."""
        target_date = as_of or datetime.now(timezone.utc).date()
        due_items = RecurringRepository.list_due(target_date, user_id=user_id)
        created_count = 0

        for item in due_items:
            owner = UserRepository.get_by_id(item.user_id)
            if not owner:
                continue
            safety_guard = 0
            while item.is_active and item.next_run_date <= target_date and safety_guard < 31:
                run_date = item.next_run_date
                ExpenseService.create_expense(
                    user=owner,
                    amount=item.original_amount,
                    currency=item.currency,
                    category=item.category,
                    description=item.description or f"Recurring: {item.category}",
                    exp_date=run_date,
                    recurring_id=item.id,
                    notify_budget=True,
                )
                item.next_run_date = advance_run_date(run_date, item.frequency)
                item.last_run_at = datetime.now(timezone.utc).replace(tzinfo=None)
                created_count += 1
                safety_guard += 1
            RecurringRepository.save(item)

        return created_count
