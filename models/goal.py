from datetime import datetime, timezone

from models import db
from utils.finance import convert_from_usd


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class SavingsGoal(db.Model):
    """User savings goal with canonical USD target/current tracking."""
    __tablename__ = 'savings_goals'
    __table_args__ = (
        db.Index('ix_savings_goals_user_id', 'user_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    currency = db.Column(db.String(10), nullable=False, default='USD')
    target_amount = db.Column(db.Float, nullable=False)
    base_target_usd = db.Column(db.Float, nullable=False, default=0.0)
    current_amount = db.Column(db.Float, nullable=False, default=0.0)
    base_current_usd = db.Column(db.Float, nullable=False, default=0.0)
    target_date = db.Column(db.Date, nullable=True)
    icon = db.Column(db.String(50), nullable=False, default='target')
    color = db.Column(db.String(20), nullable=False, default='#10b981')
    is_completed = db.Column(db.Boolean, nullable=False, default=False)
    completed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow)

    def target_in(self, target_currency, rates=None):
        if self.currency == target_currency and self.target_amount > 0:
            return float(self.target_amount)
        if self.base_target_usd > 0:
            return convert_from_usd(self.base_target_usd, target_currency, rates=rates)
        return float(self.target_amount or 0.0)

    def current_in(self, target_currency, rates=None):
        if self.currency == target_currency:
            return float(self.current_amount or 0.0)
        if self.base_current_usd > 0:
            return convert_from_usd(self.base_current_usd, target_currency, rates=rates)
        return float(self.current_amount or 0.0)
