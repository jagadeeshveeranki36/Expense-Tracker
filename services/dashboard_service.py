"""Cached dashboard & reports aggregate computation service."""

import calendar
from datetime import datetime
from typing import Any

from models.user import User
from repositories.budget_repository import BudgetRepository
from repositories.expense_repository import ExpenseRepository
from repositories.income_repository import IncomeRepository
from services.category_tag_service import CategoryTagService
from services.goal_service import GoalService
from utils.cache import cache_store, user_cache_prefix
from utils.finance import (
    get_conversions,
    get_current_rates,
    get_exchange_rates_snapshot,
    month_date_bounds,
    subtract_months,
)


class DashboardService:
    @staticmethod
    def get_dashboard_summary(user: User) -> dict[str, Any]:
        now = datetime.now()
        cache_key = f"{user_cache_prefix(user.id)}dashboard:{user.currency}:{now.strftime('%Y-%m-%d')}"
        cached = cache_store.get_json(cache_key)
        if isinstance(cached, dict):
            return cached

        current_month = now.month
        current_year = now.year
        prev_year, prev_month = subtract_months(current_year, current_month, 1)
        rates = get_current_rates()
        user_cur = user.currency

        all_expenses = ExpenseRepository.list_all_for_user(user.id)
        total_expenses = sum(exp.amount_in(user_cur, rates) for exp in all_expenses)

        cur_start, cur_end = month_date_bounds(current_year, current_month)
        monthly_expenses = ExpenseRepository.list_in_range(user.id, cur_start, cur_end)
        monthly_total = sum(exp.amount_in(user_cur, rates) for exp in monthly_expenses)
        monthly_count = len(monthly_expenses)

        prev_start, prev_end = month_date_bounds(prev_year, prev_month)
        prev_expenses = ExpenseRepository.list_in_range(user.id, prev_start, prev_end)
        prev_month_total = sum(exp.amount_in(user_cur, rates) for exp in prev_expenses)
        month_delta_pct = (
            round(((monthly_total - prev_month_total) / prev_month_total) * 100, 1)
            if prev_month_total > 0
            else None
        )

        # Incomes & Net Balance / Savings Rate
        monthly_incomes = IncomeRepository.list_in_range(user.id, cur_start, cur_end)
        monthly_income_total = sum(i.amount_in(user_cur, rates) for i in monthly_incomes)
        all_incomes = IncomeRepository.list_all_for_user(user.id)
        total_income = sum(i.amount_in(user_cur, rates) for i in all_incomes)

        net_balance = total_income - total_expenses
        monthly_net = monthly_income_total - monthly_total
        savings_rate_pct = (
            round((monthly_net / monthly_income_total) * 100.0, 1)
            if monthly_income_total > 0
            else 0.0
        )

        daily_average = monthly_total / max(now.day, 1)
        budgets = BudgetRepository.list_for_period(user.id, current_month, current_year)
        budget_map = {b.category: b.limit_in(user_cur, rates) for b in budgets}
        total_budget_limit = sum(v for v in budget_map.values() if v > 0)

        cat_spend_map: dict[str, float] = {}
        for exp in monthly_expenses:
            cat_spend_map[exp.category] = cat_spend_map.get(exp.category, 0.0) + exp.amount_in(user_cur, rates)

        categories = CategoryTagService.get_all_categories_for_user(user.id)
        overspent_categories = []
        category_summary = []

        for cat in categories:
            cat_name = cat['name']
            spend = cat_spend_map.get(cat_name, 0.0)
            limit = budget_map.get(cat_name, 0.0)
            percent = 0.0
            remaining = 0.0
            if limit > 0:
                percent = min((spend / limit) * 100.0, 100.0)
                remaining = limit - spend
                if spend > limit:
                    overspent_categories.append({
                        'category': cat_name,
                        'icon': cat['icon'],
                        'spend': round(spend, 2),
                        'limit': round(limit, 2),
                        'excess': round(spend - limit, 2),
                    })
            category_summary.append({
                'name': cat_name,
                'icon': cat['icon'],
                'color': cat['color'],
                'spend': round(spend, 2),
                'limit': round(limit, 2),
                'remaining': round(remaining, 2),
                'percent': round(percent, 1),
            })

        highest_cat = "None"
        highest_amt = 0.0
        for c_name, amt in cat_spend_map.items():
            if amt > highest_amt:
                highest_amt = amt
                highest_cat = c_name

        budget_utilization_pct = (
            round(min((monthly_total / total_budget_limit) * 100.0, 100.0), 1)
            if total_budget_limit > 0
            else 0.0
        )

        # Daily sparkline for current month
        days_in_month = calendar.monthrange(current_year, current_month)[1]
        daily_sparkline = [0.0] * days_in_month
        for exp in monthly_expenses:
            idx = exp.date.day - 1
            if 0 <= idx < days_in_month:
                daily_sparkline[idx] += exp.amount_in(user_cur, rates)

        payload = {
            'total_expenses': round(total_expenses, 2),
            'total_income': round(total_income, 2),
            'net_balance': round(net_balance, 2),
            'monthly_total': round(monthly_total, 2),
            'monthly_income': round(monthly_income_total, 2),
            'monthly_net': round(monthly_net, 2),
            'savings_rate_pct': savings_rate_pct,
            'monthly_count': monthly_count,
            'prev_month_total': round(prev_month_total, 2),
            'month_delta_pct': month_delta_pct,
            'daily_average': round(daily_average, 2),
            'highest_cat': highest_cat,
            'highest_amt': round(highest_amt, 2),
            'category_summary': category_summary,
            'overspent_categories': overspent_categories,
            'total_budget_limit': round(total_budget_limit, 2),
            'budget_utilization_pct': budget_utilization_pct,
            'conversions': get_conversions(monthly_total, user_cur),
            'current_month_label': now.strftime('%B %Y'),
            'sparkline': [round(v, 2) for v in daily_sparkline],
            'goals': GoalService.list_goals(user),
            'rates_snapshot': get_exchange_rates_snapshot(),
        }
        cache_store.set_json(cache_key, payload)
        return payload

    @staticmethod
    def get_reports_summary(user: User) -> dict[str, Any]:
        now = datetime.now()
        cache_key = f"{user_cache_prefix(user.id)}reports:{user.currency}:{now.strftime('%Y-%m-%d')}"
        cached = cache_store.get_json(cache_key)
        if isinstance(cached, dict):
            return cached

        current_month = now.month
        current_year = now.year
        rates = get_current_rates()
        user_cur = user.currency

        all_cats = CategoryTagService.get_all_categories_for_user(user.id)
        pie_data = {cat['name']: 0.0 for cat in all_cats}

        cur_start, cur_end = month_date_bounds(current_year, current_month)
        cur_expenses = ExpenseRepository.list_in_range(user.id, cur_start, cur_end)

        days_in_month = calendar.monthrange(current_year, current_month)[1]
        trend_labels = [str(d) for d in range(1, days_in_month + 1)]
        trend_spends = [0.0] * days_in_month

        for exp in cur_expenses:
            val = exp.amount_in(user_cur, rates)
            pie_data[exp.category] = pie_data.get(exp.category, 0.0) + val
            day_idx = exp.date.day - 1
            if 0 <= day_idx < days_in_month:
                trend_spends[day_idx] += val

        months_labels = []
        months_spends = []
        months_incomes = []
        for i in range(5, -1, -1):
            y, m = subtract_months(current_year, current_month, i)
            m_start, m_end = month_date_bounds(y, m)
            m_exps = ExpenseRepository.list_in_range(user.id, m_start, m_end)
            m_incs = IncomeRepository.list_in_range(user.id, m_start, m_end)
            months_labels.append(f"{calendar.month_abbr[m]} {y}")
            months_spends.append(round(sum(e.amount_in(user_cur, rates) for e in m_exps), 2))
            months_incomes.append(round(sum(inc.amount_in(user_cur, rates) for inc in m_incs), 2))

        budgets = BudgetRepository.list_for_period(user.id, current_month, current_year)
        budget_items = []
        total_budget_limit = 0.0
        for b in budgets:
            spent = pie_data.get(b.category, 0.0)
            limit_val = b.limit_in(user_cur, rates)
            total_budget_limit += limit_val
            pct = round(min((spent / limit_val) * 100.0, 100.0), 1) if limit_val > 0 else 0.0
            budget_items.append({
                'id': b.id,
                'category': b.category,
                'limit': round(limit_val, 2),
                'currency': b.currency,
                'spent': round(spent, 2),
                'remaining': round(limit_val - spent, 2),
                'percent': pct,
                'overspent': limit_val > 0 and spent > limit_val,
            })

        monthly_total = sum(pie_data.values())
        monthly_income = months_incomes[-1] if months_incomes else 0.0
        daily_avg = monthly_total / now.day if now.day > 0 else 0.0

        highest_cat = "None"
        highest_amt = 0.0
        for c_name, amt in pie_data.items():
            if amt > highest_amt:
                highest_amt = amt
                highest_cat = c_name

        payload = {
            'pie': {'labels': list(pie_data.keys()), 'data': [round(v, 2) for v in pie_data.values()]},
            'bar': {'labels': months_labels, 'data': months_spends, 'income': months_incomes},
            'line': {'labels': trend_labels, 'data': [round(v, 2) for v in trend_spends]},
            'budgets': budget_items,
            'stats': {
                'monthly_total': round(monthly_total, 2),
                'monthly_income': round(monthly_income, 2),
                'monthly_net': round(monthly_income - monthly_total, 2),
                'daily_average': round(daily_avg, 2),
                'highest_category': highest_cat,
                'highest_amount': round(highest_amt, 2),
                'total_budget_limit': round(total_budget_limit, 2),
                'budget_remaining': round(total_budget_limit - monthly_total, 2) if total_budget_limit > 0 else 0.0,
            },
        }
        cache_store.set_json(cache_key, payload)
        return payload
