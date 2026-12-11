from datetime import datetime, timezone

from models import db
from utils.finance import CURRENCY_SYMBOLS, convert_from_usd


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Expense(db.Model):
    """Expense record database model with canonical USD normalization."""
    __tablename__ = 'expenses'
    __table_args__ = (
        db.Index('ix_expenses_user_date', 'user_id', 'date'),
        db.Index('ix_expenses_user_cat_date', 'user_id', 'category', 'date'),
    )

    id = db.Column(db.Integer, primary_key=True)
    amount = db.Column(db.Float, nullable=False, default=0.0)
    currency = db.Column(db.String(10), nullable=False, default='USD')
    original_amount = db.Column(db.Float, nullable=False, default=0.0)
    base_amount_usd = db.Column(db.Float, nullable=False, default=0.0)
    exchange_rate = db.Column(db.Float, nullable=False, default=1.0)
    category = db.Column(db.String(50), nullable=False, index=True)
    description = db.Column(db.String(255), nullable=True)
    date = db.Column(db.Date, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    recurring_id = db.Column(db.Integer, db.ForeignKey('recurring_expenses.id', ondelete='SET NULL'), nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow)

    tags = db.relationship('Tag', secondary='expense_tags', lazy='subquery', backref=db.backref('expenses', lazy=True))
    attachments = db.relationship('Attachment', backref='expense', lazy=True, cascade="all, delete-orphan")

    @property
    def currency_symbol(self):
        return CURRENCY_SYMBOLS.get(self.currency, '$')

    def amount_in(self, target_currency, rates=None):
        """Computes display value dynamically at read time from canonical base_amount_usd."""
        if self.currency == target_currency and self.original_amount and self.original_amount > 0:
            return float(self.original_amount)
        if self.base_amount_usd and self.base_amount_usd > 0:
            return convert_from_usd(self.base_amount_usd, target_currency, rates=rates)
        return float(self.amount or 0.0)

    def __repr__(self):
        return f'<Expense {self.category}: {self.original_amount} {self.currency}>'
