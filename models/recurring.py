from datetime import datetime, timezone

from models import db
from utils.finance import convert_from_usd


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class RecurringExpense(db.Model):
    """Scheduled recurring expense template processed daily/weekly/monthly."""
    __tablename__ = 'recurring_expenses'
    __table_args__ = (
        db.Index('ix_recurring_user_active', 'user_id', 'is_active'),
        db.Index('ix_recurring_active_next', 'is_active', 'next_run_date'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    original_amount = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(10), nullable=False, default='USD')
    base_amount_usd = db.Column(db.Float, nullable=False, default=0.0)
    exchange_rate = db.Column(db.Float, nullable=False, default=1.0)
    category = db.Column(db.String(50), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    frequency = db.Column(db.String(20), nullable=False, default='monthly')  # daily | weekly | monthly
    next_run_date = db.Column(db.Date, nullable=False)
    last_run_at = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=_utcnow)

    def amount_in(self, target_currency, rates=None):
        if self.currency == target_currency and self.original_amount > 0:
            return float(self.original_amount)
        if self.base_amount_usd > 0:
            return convert_from_usd(self.base_amount_usd, target_currency, rates=rates)
        return float(self.original_amount)
