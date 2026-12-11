"""Repository for SavingsGoal persistence."""

from typing import Optional

from models import db
from models.goal import SavingsGoal


class GoalRepository:
    @staticmethod
    def get_for_user(goal_id: int, user_id: int) -> Optional[SavingsGoal]:
        return SavingsGoal.query.filter_by(id=goal_id, user_id=user_id).first()

    @staticmethod
    def list_for_user(user_id: int) -> list[SavingsGoal]:
        return list(
            SavingsGoal.query.filter_by(user_id=user_id)
            .order_by(SavingsGoal.is_completed.asc(), SavingsGoal.created_at.desc())
            .all()
        )

    @staticmethod
    def save(goal: SavingsGoal) -> SavingsGoal:
        db.session.add(goal)
        db.session.commit()
        return goal

    @staticmethod
    def delete(goal: SavingsGoal) -> None:
        db.session.delete(goal)
        db.session.commit()
