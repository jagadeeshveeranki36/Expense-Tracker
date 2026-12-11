"""Repository for Expense & Attachment persistence with user isolation."""

from datetime import date, datetime
from typing import Any, Optional, Tuple

from models import db
from models.attachment import Attachment
from models.expense import Expense
from models.tag import Tag
from utils.finance import convert_to_usd


class ExpenseRepository:
    @staticmethod
    def get_for_user(expense_id: int, user_id: int) -> Optional[Expense]:
        return Expense.query.filter_by(id=expense_id, user_id=user_id).first()

    @staticmethod
    def list_all_for_user(user_id: int) -> list[Expense]:
        return list(
            Expense.query.filter_by(user_id=user_id)
            .order_by(Expense.date.desc(), Expense.id.desc())
            .all()
        )

    @staticmethod
    def list_recent_for_user(user_id: int, limit: int = 6) -> list[Expense]:
        return list(
            Expense.query.filter_by(user_id=user_id)
            .order_by(Expense.date.desc(), Expense.id.desc())
            .limit(limit)
            .all()
        )

    @staticmethod
    def list_in_range(user_id: int, start_date: date, end_date: date, category: Optional[str] = None) -> list[Expense]:
        q = Expense.query.filter(
            Expense.user_id == user_id,
            Expense.date >= start_date,
            Expense.date < end_date,
        )
        if category:
            q = q.filter(Expense.category == category)
        return list(q.all())

    @staticmethod
    def build_filtered_query(
        user_id: int,
        args: Any,
        user_currency: str = 'USD',
        rates: Optional[dict[str, float]] = None,
    ) -> Tuple[Any, dict[str, str]]:
        q_category = (args.get('category') or '').strip()
        q_search = (args.get('search') or '').strip()
        q_date_from = (args.get('date_from') or '').strip()
        q_date_to = (args.get('date_to') or '').strip()
        q_min_amount = (args.get('min_amount') or '').strip()
        q_max_amount = (args.get('max_amount') or '').strip()
        q_tag = (args.get('tag') or '').strip()
        q_sort = (args.get('sort') or 'latest').strip()

        query = Expense.query.filter_by(user_id=user_id)

        if q_category:
            query = query.filter(Expense.category == q_category)

        if q_search:
            query = query.filter(Expense.description.ilike(f'%{q_search}%'))

        if q_tag:
            query = query.filter(Expense.tags.any(Tag.name == q_tag))

        if q_date_from:
            try:
                d_from = datetime.strptime(q_date_from, '%Y-%m-%d').date()
                query = query.filter(Expense.date >= d_from)
            except ValueError:
                pass

        if q_date_to:
            try:
                d_to = datetime.strptime(q_date_to, '%Y-%m-%d').date()
                query = query.filter(Expense.date <= d_to)
            except ValueError:
                pass

        if q_min_amount:
            try:
                min_usd = convert_to_usd(float(q_min_amount), user_currency, rates=rates)
                query = query.filter(Expense.base_amount_usd >= min_usd)
            except ValueError:
                pass

        if q_max_amount:
            try:
                max_usd = convert_to_usd(float(q_max_amount), user_currency, rates=rates)
                query = query.filter(Expense.base_amount_usd <= max_usd)
            except ValueError:
                pass

        if q_sort == 'oldest':
            query = query.order_by(Expense.date.asc(), Expense.id.asc())
        elif q_sort == 'highest':
            query = query.order_by(Expense.base_amount_usd.desc(), Expense.id.desc())
        elif q_sort == 'lowest':
            query = query.order_by(Expense.base_amount_usd.asc(), Expense.id.asc())
        else:
            query = query.order_by(Expense.date.desc(), Expense.id.desc())

        filters = {
            'category': q_category,
            'search': q_search,
            'tag': q_tag,
            'date_from': q_date_from,
            'date_to': q_date_to,
            'min_amount': q_min_amount,
            'max_amount': q_max_amount,
            'sort': q_sort,
        }
        return query, filters

    @staticmethod
    def save(expense: Expense) -> Expense:
        db.session.add(expense)
        db.session.commit()
        return expense

    @staticmethod
    def delete(expense: Expense) -> None:
        db.session.delete(expense)
        db.session.commit()

    @staticmethod
    def get_attachment_for_user(attachment_id: int, expense_id: int, user_id: int) -> Optional[Attachment]:
        return Attachment.query.filter_by(
            id=attachment_id, expense_id=expense_id, user_id=user_id
        ).first()

    @staticmethod
    def save_attachment(attachment: Attachment) -> Attachment:
        db.session.add(attachment)
        db.session.commit()
        return attachment

    @staticmethod
    def delete_attachment(attachment: Attachment) -> None:
        db.session.delete(attachment)
        db.session.commit()
