"""Repository for Budget persistence."""

from typing import Optional

from models import db
from models.budget import Budget


class BudgetRepository:
    @staticmethod
    def get_for_user(budget_id: int, user_id: int) -> Optional[Budget]:
        return Budget.query.filter_by(id=budget_id, user_id=user_id).first()

    @staticmethod
    def get_by_category_period(user_id: int, category: str, month: int, year: int) -> Optional[Budget]:
        return Budget.query.filter_by(
            user_id=user_id, category=category, month=month, year=year
        ).first()

    @staticmethod
    def list_for_period(user_id: int, month: int, year: int) -> list[Budget]:
        return list(Budget.query.filter_by(user_id=user_id, month=month, year=year).all())

    @staticmethod
    def list_all_for_user(user_id: int) -> list[Budget]:
        return list(Budget.query.filter_by(user_id=user_id).all())

    @staticmethod
    def save(budget: Budget) -> Budget:
        db.session.add(budget)
        db.session.commit()
        return budget

    @staticmethod
    def delete(budget: Budget) -> None:
        db.session.delete(budget)
        db.session.commit()
