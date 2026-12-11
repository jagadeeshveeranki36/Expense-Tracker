from models import db
from utils.finance import convert_from_usd


class Budget(db.Model):
    """Monthly budget limits per category database model (currency-safe)."""
    __tablename__ = 'budgets'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'category', 'month', 'year', name='_user_category_month_year_uc'),
        db.Index('ix_budgets_user_year_month', 'user_id', 'year', 'month'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    monthly_limit = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(10), nullable=False, default='USD')
    base_limit_usd = db.Column(db.Float, nullable=False, default=0.0)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)

    def limit_in(self, target_currency, rates=None):
        """Returns monthly limit converted into target_currency at read time."""
        if self.currency == target_currency:
            return float(self.monthly_limit)
        if self.base_limit_usd and self.base_limit_usd > 0:
            return convert_from_usd(self.base_limit_usd, target_currency, rates=rates)
        return float(self.monthly_limit)

    def __repr__(self):
        return f'<Budget {self.category}: {self.monthly_limit} {self.currency} for {self.month}/{self.year}>'
