from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

# Import all models to register metadata
from models.attachment import Attachment  # noqa: E402, F401
from models.audit_log import AuditLog  # noqa: E402, F401
from models.budget import Budget  # noqa: E402, F401
from models.category import CustomCategory  # noqa: E402, F401
from models.expense import Expense  # noqa: E402, F401
from models.goal import SavingsGoal  # noqa: E402, F401
from models.income import Income  # noqa: E402, F401
from models.login_attempt import LoginAttempt  # noqa: E402, F401
from models.recurring import RecurringExpense  # noqa: E402, F401
from models.revoked_token import RevokedToken  # noqa: E402, F401
from models.tag import Tag, expense_tags  # noqa: E402, F401
from models.user import User  # noqa: E402, F401
