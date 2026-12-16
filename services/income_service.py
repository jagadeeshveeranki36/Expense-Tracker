"""Income management & net balance / savings rate calculations."""

from datetime import date
from typing import Any, Optional

from models.income import Income
from models.user import User
from repositories.income_repository import IncomeRepository
from utils.cache import invalidate_user_cache
from utils.finance import convert_from_usd, convert_to_usd, get_current_rates, month_date_bounds, round_money


class IncomeService:
    @staticmethod
    def serialize_income(inc: Income, target_currency: str, rates: dict[str, float]) -> dict[str, Any]:
        return {
            'id': inc.id,
            'amount': round_money(inc.amount_in(target_currency, rates)),
            'original_amount': round_money(inc.original_amount if inc.original_amount > 0 else inc.amount),
            'currency': inc.currency or target_currency,
            'base_amount_usd': round_money(inc.base_amount_usd, 4),
            'exchange_rate': inc.exchange_rate,
            'source': inc.source,
            'description': inc.description or '',
            'date': inc.date.strftime('%Y-%m-%d'),
            'created_at': inc.created_at.strftime('%Y-%m-%d %H:%M:%S') if inc.created_at else None,
        }

    @staticmethod
    def list_incomes(user: User) -> list[dict[str, Any]]:
        rates = get_current_rates()
        items = IncomeRepository.list_all_for_user(user.id)
        return [IncomeService.serialize_income(i, user.currency, rates) for i in items]

    @staticmethod
    def create_income(
        user: User,
        amount: float,
        currency: Optional[str],
        source: str,
        description: str,
        inc_date: date,
    ) -> Income:
        rates = get_current_rates()
        inc_cur = (currency or user.currency).upper()
        if inc_cur not in rates:
            inc_cur = user.currency
        entry_rate = float(rates.get(inc_cur, 1.0))
        base_usd = convert_to_usd(amount, inc_cur, rates)
        disp_amt = convert_from_usd(base_usd, user.currency, rates)

        inc = Income(
            user_id=user.id,
            original_amount=amount,
            currency=inc_cur,
            exchange_rate=entry_rate,
            base_amount_usd=base_usd,
            amount=disp_amt,
            source=(source or 'Salary').strip()[:80],
            description=(description or '').strip()[:255],
            date=inc_date,
        )
        saved = IncomeRepository.save(inc)
        invalidate_user_cache(user.id)
        return saved

    @staticmethod
    def update_income(
        user: User,
        income_id: int,
        amount: Optional[float] = None,
        currency: Optional[str] = None,
        source: Optional[str] = None,
        description: Optional[str] = None,
        inc_date: Optional[date] = None,
    ) -> Income:
        inc = IncomeRepository.get_for_user(income_id, user.id)
        if not inc:
            raise LookupError('Income record not found.')

        rates = get_current_rates()
        orig_amt = amount if amount is not None else (inc.original_amount if inc.original_amount > 0 else inc.amount)
        inc_cur = (currency or inc.currency or user.currency).upper()
        if inc_cur not in rates:
            inc_cur = inc.currency or user.currency
        entry_rate = float(rates.get(inc_cur, 1.0))
        base_usd = convert_to_usd(orig_amt, inc_cur, rates)

        inc.original_amount = orig_amt
        inc.currency = inc_cur
        inc.exchange_rate = entry_rate
        inc.base_amount_usd = base_usd
        inc.amount = convert_from_usd(base_usd, user.currency, rates)
        if source is not None:
            inc.source = source.strip()[:80]
        if description is not None:
            inc.description = description.strip()[:255]
        if inc_date is not None:
            inc.date = inc_date

        saved = IncomeRepository.save(inc)
        invalidate_user_cache(user.id)
        return saved

    @staticmethod
    def delete_income(user: User, income_id: int) -> None:
        inc = IncomeRepository.get_for_user(income_id, user.id)
        if not inc:
            raise LookupError('Income record not found.')
        IncomeRepository.delete(inc)
        invalidate_user_cache(user.id)

    @staticmethod
    def monthly_income_total(user: User, year: int, month: int, rates: Optional[dict[str, float]] = None) -> float:
        rate_map = rates or get_current_rates()
        start_d, end_d = month_date_bounds(year, month)
        items = IncomeRepository.list_in_range(user.id, start_d, end_d)
        return round_money(sum(i.amount_in(user.currency, rate_map) for i in items))
