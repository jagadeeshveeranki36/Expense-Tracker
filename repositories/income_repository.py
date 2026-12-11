"""Repository for Income records."""

from datetime import date
from typing import Optional

from models import db
from models.income import Income


class IncomeRepository:
    @staticmethod
    def get_for_user(income_id: int, user_id: int) -> Optional[Income]:
        return Income.query.filter_by(id=income_id, user_id=user_id).first()

    @staticmethod
    def list_all_for_user(user_id: int) -> list[Income]:
        return list(
            Income.query.filter_by(user_id=user_id)
            .order_by(Income.date.desc(), Income.id.desc())
            .all()
        )

    @staticmethod
    def list_in_range(user_id: int, start_date: date, end_date: date) -> list[Income]:
        return list(
            Income.query.filter(
                Income.user_id == user_id,
                Income.date >= start_date,
                Income.date < end_date,
            )
            .order_by(Income.date.desc(), Income.id.desc())
            .all()
        )

    @staticmethod
    def save(income: Income) -> Income:
        db.session.add(income)
        db.session.commit()
        return income

    @staticmethod
    def delete(income: Income) -> None:
        db.session.delete(income)
        db.session.commit()
