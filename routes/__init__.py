# Blueprints package initialization
from routes.api_routes import api_bp
from routes.api_v1_routes import api_v1_bp
from routes.auth_routes import auth_bp
from routes.dashboard_routes import dashboard_bp
from routes.expense_routes import expense_bp
from routes.report_routes import report_bp

__all__ = [
    'api_bp',
    'api_v1_bp',
    'auth_bp',
    'dashboard_bp',
    'expense_bp',
    'report_bp',
]
