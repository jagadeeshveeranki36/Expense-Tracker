"""Savings goals tracking & contribution service."""

from datetime import date, datetime, timezone
from typing import Any, Optional

from models.goal import SavingsGoal
from models.user import User
from repositories.goal_repository import GoalRepository
from utils.cache import invalidate_user_cache
from utils.finance import convert_from_usd, convert_to_usd, get_current_rates, round_money


class GoalService:
    @staticmethod
    def serialize(goal: SavingsGoal, target_currency: str, rates: dict[str, float]) -> dict[str, Any]:
        target_disp = goal.target_in(target_currency, rates)
        current_disp = goal.current_in(target_currency, rates)
        pct = round_money(min((current_disp / target_disp) * 100.0, 100.0), 1) if target_disp > 0 else 0.0
        return {
            'id': goal.id,
            'title': goal.title,
            'currency': goal.currency,
            'target_amount': round_money(target_disp),
            'current_amount': round_money(current_disp),
            'remaining_amount': round_money(max(target_disp - current_disp, 0.0)),
            'percent': pct,
            'target_date': goal.target_date.strftime('%Y-%m-%d') if goal.target_date else None,
            'icon': goal.icon,
            'color': goal.color,
            'is_completed': goal.is_completed or (target_disp > 0 and current_disp >= target_disp),
            'completed_at': goal.completed_at.strftime('%Y-%m-%d %H:%M:%S') if goal.completed_at else None,
        }

    @staticmethod
    def list_goals(user: User) -> list[dict[str, Any]]:
        rates = get_current_rates()
        return [GoalService.serialize(g, user.currency, rates) for g in GoalRepository.list_for_user(user.id)]

    @staticmethod
    def create_goal(
        user: User,
        title: str,
        target_amount: float,
        current_amount: float = 0.0,
        currency: Optional[str] = None,
        target_date: Optional[date] = None,
        icon: str = 'target',
        color: str = '#10b981',
    ) -> SavingsGoal:
        rates = get_current_rates()
        cur = (currency or user.currency).upper()
        if cur not in rates:
            cur = user.currency
        base_target = convert_to_usd(target_amount, cur, rates)
        base_current = convert_to_usd(current_amount, cur, rates) if current_amount > 0 else 0.0
        completed = current_amount >= target_amount
        goal = SavingsGoal(
            user_id=user.id,
            title=title.strip()[:100],
            currency=cur,
            target_amount=float(target_amount),
            base_target_usd=base_target,
            current_amount=float(current_amount),
            base_current_usd=base_current,
            target_date=target_date,
            icon=icon.strip()[:50] or 'target',
            color=color.strip()[:20] or '#10b981',
            is_completed=completed,
            completed_at=datetime.now(timezone.utc).replace(tzinfo=None) if completed else None,
        )
        saved = GoalRepository.save(goal)
        invalidate_user_cache(user.id)
        return saved

    @staticmethod
    def update_goal(
        user: User,
        goal_id: int,
        title: Optional[str] = None,
        target_amount: Optional[float] = None,
        currency: Optional[str] = None,
        target_date: Optional[date] = None,
        icon: Optional[str] = None,
        color: Optional[str] = None,
    ) -> SavingsGoal:
        goal = GoalRepository.get_for_user(goal_id, user.id)
        if not goal:
            raise LookupError('Savings goal not found.')
        rates = get_current_rates()
        if title is not None:
            goal.title = title.strip()[:100]
        if currency is not None:
            goal.currency = currency.upper()
        if target_amount is not None:
            goal.target_amount = float(target_amount)
            goal.base_target_usd = convert_to_usd(target_amount, goal.currency, rates)
        if target_date is not None:
            goal.target_date = target_date
        if icon is not None:
            goal.icon = icon.strip()[:50]
        if color is not None:
            goal.color = color.strip()[:20]
        goal.is_completed = goal.base_current_usd >= goal.base_target_usd > 0
        saved = GoalRepository.save(goal)
        invalidate_user_cache(user.id)
        return saved

    @staticmethod
    def contribute(user: User, goal_id: int, amount: float, currency: Optional[str] = None) -> SavingsGoal:
        goal = GoalRepository.get_for_user(goal_id, user.id)
        if not goal:
            raise LookupError('Savings goal not found.')
        rates = get_current_rates()
        src_cur = (currency or user.currency).upper()
        if src_cur not in rates:
            src_cur = user.currency
        added_usd = convert_to_usd(amount, src_cur, rates)
        goal.base_current_usd = float(goal.base_current_usd or 0.0) + added_usd
        goal.current_amount = convert_from_usd(goal.base_current_usd, goal.currency, rates)
        if goal.base_current_usd >= goal.base_target_usd > 0 and not goal.is_completed:
            goal.is_completed = True
            goal.completed_at = datetime.now(timezone.utc).replace(tzinfo=None)
        saved = GoalRepository.save(goal)
        invalidate_user_cache(user.id)
        return saved

    @staticmethod
    def delete_goal(user: User, goal_id: int) -> None:
        goal = GoalRepository.get_for_user(goal_id, user.id)
        if not goal:
            raise LookupError('Savings goal not found.')
        GoalRepository.delete(goal)
        invalidate_user_cache(user.id)
