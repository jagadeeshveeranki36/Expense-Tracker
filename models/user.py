from datetime import datetime, timezone

from flask import current_app, has_app_context
from flask_bcrypt import check_password_hash, generate_password_hash
from flask_login import UserMixin

from models import db
from utils.finance import CURRENCY_SYMBOLS


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model, UserMixin):
    """User accounts database model."""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(128), nullable=False)
    created_at = db.Column(db.DateTime, default=_utcnow)
    profile_pic = db.Column(db.String(256), nullable=True, default='avatar-1.svg')
    currency = db.Column(db.String(10), nullable=False, default='USD')
    bank_name = db.Column(db.String(100), nullable=True, default='Primary Bank')
    email_verified = db.Column(db.Boolean, nullable=False, default=False)
    email_verified_at = db.Column(db.DateTime, nullable=True)

    @property
    def currency_symbol(self):
        return CURRENCY_SYMBOLS.get(self.currency, '$')

    @property
    def avatar_url_path(self):
        """Returns static-relative path for preset or uploaded avatars."""
        pic = self.profile_pic or 'avatar-1.svg'
        if pic.startswith('uploads/'):
            return pic
        return f'images/{pic}'

    expenses = db.relationship('Expense', backref='user', lazy=True, cascade="all, delete-orphan")
    budgets = db.relationship('Budget', backref='user', lazy=True, cascade="all, delete-orphan")
    incomes = db.relationship('Income', backref='user', lazy=True, cascade="all, delete-orphan")
    custom_categories = db.relationship('CustomCategory', backref='user', lazy=True, cascade="all, delete-orphan")
    tags = db.relationship('Tag', backref='user', lazy=True, cascade="all, delete-orphan")
    recurring_expenses = db.relationship('RecurringExpense', backref='user', lazy=True, cascade="all, delete-orphan")
    savings_goals = db.relationship('SavingsGoal', backref='user', lazy=True, cascade="all, delete-orphan")
    audit_logs = db.relationship('AuditLog', backref='user', lazy=True, passive_deletes=True)
    attachments = db.relationship('Attachment', backref='user', lazy=True, cascade="all, delete-orphan")

    def set_password(self, password):
        """Hashes the user's password using Bcrypt (cost 12 in dev/prod)."""
        rounds = 12
        if has_app_context():
            rounds = int(current_app.config.get('BCRYPT_LOG_ROUNDS', 12))
        self.password_hash = generate_password_hash(password, rounds=rounds).decode('utf-8')

    def check_password(self, password):
        """Checks the hashed password against user input."""
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username}>'
