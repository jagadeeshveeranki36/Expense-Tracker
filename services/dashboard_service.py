"""Cached dashboard & reports aggregate computation service."""

import calendar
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
    local_now,
    month_date_bounds,
    round_money,
    subtract_months,
)


class DashboardService:
    @staticmethod
    def get_dashboard_summary(user: User) -> dict[str, Any]:
        now = local_now(user)
        tz_label = str(now.tzinfo or 'UTC')
        tz_suffix = '' if tz_label == 'UTC' else f':{tz_label}'
        cache_key = f"{user_cache_prefix(user.id)}dashboard:{user.currency}:{now.strftime('%Y-%m-%d')}{tz_suffix}"
        cached = cache_store.get_json(cache_key)
        if isinstance(cached, dict):
            return cached

        current_month = now.month
        current_year = now.year
        prev_year, prev_month = subtract_months(current_year, current_month, 1)
        cur_start, cur_end = month_date_bounds(current_year, current_month)
        prev_start, prev_end = month_date_bounds(prev_year, prev_month)
        rates = get_current_rates()
        user_cur = user.currency

        # Single indexed fetch for expenses and incomes rather than repeated range scans
        all_expenses = ExpenseRepository.list_all_for_user(user.id)
        total_expenses = 0.0
        monthly_expenses = []
        monthly_total = 0.0
        prev_month_total = 0.0

        for exp in all_expenses:
            val = exp.amount_in(user_cur, rates)
            total_expenses += val
            if cur_start <= exp.date < cur_end:
                monthly_expenses.append(exp)
                monthly_total += val
            elif prev_start <= exp.date < prev_end:
                prev_month_total += val

        monthly_count = len(monthly_expenses)
        month_delta_pct = (
            round_money(((monthly_total - prev_month_total) / prev_month_total) * 100.0, 1)
            if prev_month_total > 0
            else None
        )

        all_incomes = IncomeRepository.list_all_for_user(user.id)
        total_income = 0.0
        monthly_income_total = 0.0
        for inc in all_incomes:
            val = inc.amount_in(user_cur, rates)
            total_income += val
            if cur_start <= inc.date < cur_end:
                monthly_income_total += val

        net_balance = total_income - total_expenses
        monthly_net = monthly_income_total - monthly_total
        savings_rate_pct = (
            round_money((monthly_net / monthly_income_total) * 100.0, 1)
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
                        'spend': round_money(spend),
                        'limit': round_money(limit),
                        'excess': round_money(spend - limit),
                    })
            category_summary.append({
                'name': cat_name,
                'icon': cat['icon'],
                'color': cat['color'],
                'spend': round_money(spend),
                'limit': round_money(limit),
                'remaining': round_money(remaining),
                'percent': round_money(percent, 1),
            })

        highest_cat = "None"
        highest_amt = 0.0
        for c_name, amt in cat_spend_map.items():
            if amt > highest_amt:
                highest_amt = amt
                highest_cat = c_name

        # Compute utilization strictly against budgeted categories
        budgeted_spend = sum(cat_spend_map.get(cat_name, 0.0) for cat_name, lim in budget_map.items() if lim > 0)
        budget_utilization_pct = (
            round_money((budgeted_spend / total_budget_limit) * 100.0, 1)
            if total_budget_limit > 0
            else 0.0
        )

        days_in_month = calendar.monthrange(current_year, current_month)[1]
        daily_sparkline = [0.0] * days_in_month
        for exp in monthly_expenses:
            idx = exp.date.day - 1
            if 0 <= idx < days_in_month:
                daily_sparkline[idx] += exp.amount_in(user_cur, rates)

        payload = {
            'total_expenses': round_money(total_expenses),
            'total_income': round_money(total_income),
            'net_balance': round_money(net_balance),
            'monthly_total': round_money(monthly_total),
            'monthly_income': round_money(monthly_income_total),
            'monthly_net': round_money(monthly_net),
            'savings_rate_pct': savings_rate_pct,
            'monthly_count': monthly_count,
            'prev_month_total': round_money(prev_month_total),
            'month_delta_pct': month_delta_pct,
            'daily_average': round_money(daily_average),
            'highest_cat': highest_cat,
            'highest_amt': round_money(highest_amt),
            'category_summary': category_summary,
            'overspent_categories': overspent_categories,
            'total_budget_limit': round_money(total_budget_limit),
            'budget_utilization_pct': budget_utilization_pct,
            'conversions': [
                {**c, 'amount': round_money(c['amount'])}
                for c in get_conversions(monthly_total, user_cur)
            ],
            'current_month_label': now.strftime('%B %Y'),
            'sparkline': [round_money(v) for v in daily_sparkline],
            'goals': GoalService.list_goals(user),
            'rates_snapshot': get_exchange_rates_snapshot(),
        }
        cache_store.set_json(cache_key, payload)
        return payload

    @staticmethod
    def get_reports_summary(user: User) -> dict[str, Any]:
        now = local_now(user)
        tz_label = str(now.tzinfo or 'UTC')
        tz_suffix = '' if tz_label == 'UTC' else f':{tz_label}'
        cache_key = f"{user_cache_prefix(user.id)}reports:{user.currency}:{now.strftime('%Y-%m-%d')}{tz_suffix}"
        cached = cache_store.get_json(cache_key)
        if isinstance(cached, dict):
            return cached

        current_month = now.month
        current_year = now.year
        rates = get_current_rates()
        user_cur = user.currency

        all_cats = CategoryTagService.get_all_categories_for_user(user.id)
        pie_data = {cat['name']: 0.0 for cat in all_cats}

        # Single 6-month range query for expenses and one for incomes (instead of 14 queries)
        first_y, first_m = subtract_months(current_year, current_month, 5)
        six_start, _ = month_date_bounds(first_y, first_m)
        cur_start, cur_end = month_date_bounds(current_year, current_month)

        six_expenses = ExpenseRepository.list_in_range(user.id, six_start, cur_end)
        six_incomes = IncomeRepository.list_in_range(user.id, six_start, cur_end)

        days_in_month = calendar.monthrange(current_year, current_month)[1]
        trend_labels = [str(d) for d in range(1, days_in_month + 1)]
        trend_spends = [0.0] * days_in_month

        month_spend_buckets: dict[tuple[int, int], float] = {}
        for exp in six_expenses:
            val = exp.amount_in(user_cur, rates)
            ym = (exp.date.year, exp.date.month)
            month_spend_buckets[ym] = month_spend_buckets.get(ym, 0.0) + val
            if exp.date >= cur_start:
                pie_data[exp.category] = pie_data.get(exp.category, 0.0) + val
                day_idx = exp.date.day - 1
                if 0 <= day_idx < days_in_month:
                    trend_spends[day_idx] += val

        month_income_buckets: dict[tuple[int, int], float] = {}
        for inc in six_incomes:
            val = inc.amount_in(user_cur, rates)
            ym = (inc.date.year, inc.date.month)
            month_income_buckets[ym] = month_income_buckets.get(ym, 0.0) + val

        months_labels = []
        months_spends = []
        months_incomes = []
        for i in range(5, -1, -1):
            y, m = subtract_months(current_year, current_month, i)
            months_labels.append(f"{calendar.month_abbr[m]} {y}")
            months_spends.append(round_money(month_spend_buckets.get((y, m), 0.0)))
            months_incomes.append(round_money(month_income_buckets.get((y, m), 0.0)))

        budgets = BudgetRepository.list_for_period(user.id, current_month, current_year)
        budget_items = []
        total_budget_limit = 0.0
        total_budgeted_spend = 0.0
        for b in budgets:
            spent = pie_data.get(b.category, 0.0)
            limit_val = b.limit_in(user_cur, rates)
            total_budget_limit += limit_val
            if limit_val > 0:
                total_budgeted_spend += spent
            pct = round_money(min((spent / limit_val) * 100.0, 100.0), 1) if limit_val > 0 else 0.0
            budget_items.append({
                'id': b.id,
                'category': b.category,
                'limit': round_money(limit_val),
                'currency': b.currency,
                'spent': round_money(spent),
                'remaining': round_money(limit_val - spent),
                'percent': pct,
                'overspent': limit_val > 0 and spent > limit_val,
            })

        monthly_total = sum(pie_data.values())
        monthly_income = months_incomes[-1] if months_incomes else 0.0
        daily_avg = monthly_total / max(now.day, 1)

        highest_cat = "None"
        highest_amt = 0.0
        for c_name, amt in pie_data.items():
            if amt > highest_amt:
                highest_amt = amt
                highest_cat = c_name

        payload = {
            'pie': {'labels': list(pie_data.keys()), 'data': [round_money(v) for v in pie_data.values()]},
            'bar': {'labels': months_labels, 'data': months_spends, 'income': months_incomes},
            'line': {'labels': trend_labels, 'data': [round_money(v) for v in trend_spends]},
            'budgets': budget_items,
            'stats': {
                'monthly_total': round_money(monthly_total),
                'monthly_income': round_money(monthly_income),
                'monthly_net': round_money(monthly_income - monthly_total),
                'daily_average': round_money(daily_avg),
                'highest_category': highest_cat,
                'highest_amount': round_money(highest_amt),
                'total_budget_limit': round_money(total_budget_limit),
                'budget_remaining': round_money(total_budget_limit - total_budgeted_spend) if total_budget_limit > 0 else 0.0,
            },
        }
        cache_store.set_json(cache_key, payload)
        return payload
