"""Repository for RecurringExpense schedules."""

from datetime import date
from typing import Optional

from models import db
from models.recurring import RecurringExpense


class RecurringRepository:
    @staticmethod
    def get_for_user(recurring_id: int, user_id: int) -> Optional[RecurringExpense]:
        return RecurringExpense.query.filter_by(id=recurring_id, user_id=user_id).first()

    @staticmethod
    def list_for_user(user_id: int) -> list[RecurringExpense]:
        return list(
            RecurringExpense.query.filter_by(user_id=user_id)
            .order_by(RecurringExpense.next_run_date.asc(), RecurringExpense.id.desc())
            .all()
        )

    @staticmethod
    def list_due(as_of: date, user_id: Optional[int] = None) -> list[RecurringExpense]:
        q = RecurringExpense.query.filter(
            RecurringExpense.is_active.is_(True),
            RecurringExpense.next_run_date <= as_of,
        )
        if user_id is not None:
            q = q.filter(RecurringExpense.user_id == user_id)
        return list(q.all())

    @staticmethod
    def save(item: RecurringExpense) -> RecurringExpense:
        db.session.add(item)
        db.session.commit()
        return item

    @staticmethod
    def delete(item: RecurringExpense) -> None:
        db.session.delete(item)
        db.session.commit()
