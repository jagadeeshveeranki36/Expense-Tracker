"""Flask Application Factory for Expense Tracker."""

import gzip
import os
import secrets

from flasgger import Swagger
from flask import Flask, g, jsonify, render_template, request
from flask_bcrypt import Bcrypt
from flask_cors import CORS
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_migrate import upgrade as alembic_upgrade
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import text
from werkzeug.middleware.proxy_fix import ProxyFix

from config import config_by_name
from models import db
from models.user import User
from services.mail_service import mail
from services.scheduler import init_scheduler
from utils.security import configure_structured_logging, get_captcha_context, limiter


def create_app(config_name='dev'):
    """Application factory building the Flask stack."""
    app = Flask(__name__)
    config_class = config_by_name.get(config_name, config_by_name['default'])
    config_class.validate()
    app.config.from_object(config_class)

    proxy_count = app.config.get('TRUSTED_PROXY_COUNT', 1)
    if proxy_count > 0:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=proxy_count,
            x_proto=proxy_count,
            x_host=proxy_count,
            x_prefix=proxy_count,
        )

    configure_structured_logging(app)

    # Core Extensions
    db.init_app(app)
    Bcrypt(app)
    Migrate(app, db)
    cors_origins = app.config.get('CORS_ORIGINS', [])
    if cors_origins:
        CORS(app, resources={r"/api/*": {"origins": cors_origins}})
    limiter.init_app(app)
    mail.init_app(app)

    login_manager = LoginManager()
    login_manager.login_view = 'auth.login'
    login_manager.login_message_category = 'info'
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return None
        return db.session.get(User, uid)

    @login_manager.unauthorized_handler
    def handle_unauthorized():
        if request.path.startswith('/api/'):
            return jsonify({'error': 'Unauthorized', 'message': 'Authentication required.'}), 401
        from flask import flash, redirect, url_for
        flash('Please sign in to access this page.', 'info')
        return redirect(url_for('auth.login', next=request.path))

    csrf = CSRFProtect(app)

    # Register Blueprints
    from routes.api_routes import api_bp
    from routes.api_v1_routes import api_v1_bp
    from routes.auth_routes import auth_bp
    from routes.dashboard_routes import dashboard_bp
    from routes.expense_routes import expense_bp
    from routes.report_routes import report_bp

    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(dashboard_bp, url_prefix='/')
    app.register_blueprint(expense_bp, url_prefix='/expenses')
    app.register_blueprint(report_bp, url_prefix='/reports')
    app.register_blueprint(api_bp)
    app.register_blueprint(api_v1_bp)
    csrf.exempt(api_v1_bp)

    # OpenAPI / Swagger UI at /api/docs
    swagger_config = {
        "headers": [],
        "specs": [
            {
                "endpoint": "apispec_1",
                "route": "/api/apispec.json",
                "rule_filter": lambda rule: rule.rule.startswith("/api/v1"),
                "model_filter": lambda tag: True,
            }
        ],
        "static_url_path": "/flasgger_static",
        "swagger_ui": True,
        "specs_route": "/api/docs/",
    }
    swagger_template = {
        "openapi": "3.0.2",
        "info": {
            "title": "Expense Tracker REST API",
            "version": "1.0.0",
            "description": "Multi-currency personal finance & analytics API with JWT auth.",
        },
        "components": {
            "securitySchemes": {
                "BearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "JWT",
                }
            }
        },
        "security": [{"BearerAuth": []}],
    }
    Swagger(app, config=swagger_config, template=swagger_template)

    @app.route('/health', methods=['GET'])
    def health():
        return jsonify({'status': 'ok'}), 200

    @app.route('/favicon.ico', methods=['GET'])
    def favicon():
        from flask import send_from_directory
        return send_from_directory(os.path.join(app.root_path, 'static', 'images'), 'logo.png', mimetype='image/png', max_age=86400)

    @app.route('/assets/<path:filename>', methods=['GET'])
    def serve_spa_assets(filename):
        from flask import send_from_directory

        from utils.spa import DIST_DIR
        return send_from_directory(os.path.join(DIST_DIR, 'assets'), filename, max_age=31536000)

    @app.before_request
    def generate_csp_nonce():
        g.csp_nonce = secrets.token_urlsafe(16)

    @app.context_processor
    def inject_global_context():
        """Injects quick expense form, finance metadata, live rates timestamp, and CSP nonce."""
        from flask_login import current_user

        from forms.expense_form import ExpenseForm
        from utils.finance import CATEGORIES, CURRENCY_SYMBOLS, get_exchange_rates_snapshot

        snap = get_exchange_rates_snapshot()
        form = ExpenseForm()
        if current_user.is_authenticated and current_user.currency in snap['rates']:
            form.currency.data = current_user.currency

        return dict(
            quick_expense_form=form,
            finance_categories=CATEGORIES,
            currency_rates=snap['rates'],
            currency_symbols=CURRENCY_SYMBOLS,
            rates_updated_at=snap['updated_at'],
            rates_source=snap['source'],
            csp_nonce=getattr(g, 'csp_nonce', ''),
            captcha_ctx=get_captcha_context(),
        )

    @app.context_processor
    def inject_active_accounts():
        """Injects active logged-in bank accounts details globally for the switcher."""
        from flask import session
        from flask_login import current_user

        logged_in_ids = session.get('logged_in_user_ids', [])
        if not isinstance(logged_in_ids, list):
            logged_in_ids = []

        if current_user.is_authenticated and current_user.id not in logged_in_ids:
            logged_in_ids.append(current_user.id)
            session['logged_in_user_ids'] = logged_in_ids

        active_accounts = []
        valid_ids = []
        for uid in logged_in_ids:
            u = db.session.get(User, uid)
            if u:
                active_accounts.append(u)
                valid_ids.append(uid)
        if valid_ids != logged_in_ids:
            session['logged_in_user_ids'] = valid_ids
        return dict(active_accounts=active_accounts)

    @app.after_request
    def set_security_headers(response):
        """Enforces strict nonce-based CSP on app routes without 'unsafe-inline' scripts."""
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'

        # Swagger UI requires inline bootstrap JS inside /api/docs/ only; app routes stay strict nonce-only
        if request.path.startswith('/api/docs') or request.path.startswith('/flasgger_static'):
            response.headers['Content-Security-Policy'] = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; "
                "connect-src 'self';"
            )
            return response

        nonce = getattr(g, 'csp_nonce', '')
        captcha_ctx = get_captcha_context()
        extra_script = ''
        extra_frame = ''
        if captcha_ctx['provider'] == 'turnstile':
            extra_script = ' https://challenges.cloudflare.com'
            extra_frame = ' https://challenges.cloudflare.com'
        elif captcha_ctx['provider'] == 'hcaptcha':
            extra_script = ' https://js.hcaptcha.com'
            extra_frame = ' https://newassets.hcaptcha.com https://hcaptcha.com'

        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; "
            f"script-src 'self' 'nonce-{nonce}'{extra_script}; "
            "style-src 'self' 'unsafe-inline'; "
            "font-src 'self' data:; "
            "img-src 'self' data: blob:; "
            "worker-src 'self' blob:; "
            "connect-src 'self'; "
            f"frame-src 'self'{extra_frame};"
        )

        # Gzip compress compressible responses (> 1KB) when client supports gzip
        accept_enc = request.headers.get('Accept-Encoding', '')
        if (
            'gzip' in accept_enc
            and response.status_code < 300
            and 'Content-Encoding' not in response.headers
            and response.mimetype in {'text/html', 'text/css', 'application/javascript', 'text/javascript', 'application/json'}
        ):
            response.direct_passthrough = False
            data = response.get_data()
            if len(data) > 1024:
                compressed = gzip.compress(data, compresslevel=5)
                response.set_data(compressed)
                response.headers['Content-Encoding'] = 'gzip'
                response.headers['Content-Length'] = str(len(compressed))
                response.headers['Vary'] = 'Accept-Encoding'

        return response

    @app.errorhandler(400)
    def bad_request(e):
        if request.path.startswith('/api/'):
            return jsonify({'error': 'BadRequest', 'message': 'Invalid request payload or CSRF token.'}), 400
        return render_template('errors/404.html'), 400

    @app.errorhandler(403)
    def forbidden(e):
        if request.path.startswith('/api/'):
            return jsonify({'error': 'Forbidden', 'message': 'You do not have permission to perform this action.'}), 403
        return render_template('errors/404.html'), 403

    @app.errorhandler(404)
    def page_not_found(e):
        if request.path.startswith('/api/'):
            return jsonify({'error': 'NotFound', 'message': 'Resource not found.'}), 404
        from utils.spa import render_spa_or_template
        return render_spa_or_template('errors/404.html', status_code=404)

    @app.errorhandler(429)
    def rate_limit_exceeded(e):
        if request.path.startswith('/api/'):
            return jsonify({'error': 'RateLimitExceeded', 'message': 'Too many requests, please slow down.'}), 429
        return render_template('errors/429.html'), 429

    @app.errorhandler(500)
    def internal_server_error(e):
        db.session.rollback()
        app.logger.error(
            "Unhandled server error",
            exc_info=e,
            extra={'extra_fields': {'path': request.path}},
        )
        if request.path.startswith('/api/'):
            return jsonify({'error': 'InternalServerError', 'message': 'Internal server error.'}), 500
        from utils.spa import render_spa_or_template
        return render_spa_or_template('errors/500.html', status_code=500)

    # Schema management: Alembic migrations in dev/prod (locked on Postgres); fast schema in TestingConfig
    with app.app_context():
        if app.config.get('TESTING'):
            db.create_all()
        else:
            migrations_dir = os.path.join(os.path.dirname(__file__), 'migrations')
            if os.path.isdir(migrations_dir):
                if db.engine.dialect.name == 'postgresql':
                    with db.engine.connect() as lock_conn:
                        lock_conn.execute(text("SELECT pg_advisory_lock(7249103)"))
                        lock_conn.commit()
                        try:
                            alembic_upgrade(directory=migrations_dir)
                        finally:
                            lock_conn.execute(text("SELECT pg_advisory_unlock(7249103)"))
                            lock_conn.commit()
                else:
                    alembic_upgrade(directory=migrations_dir)
            else:
                db.create_all()

    init_scheduler(app)
    return app


app = create_app(os.environ.get('FLASK_ENV', 'dev'))

if __name__ == '__main__':
    app.run(
        host=app.config.get('HOST', '127.0.0.1'),
        port=app.config.get('PORT', 5000),
        debug=app.config.get('DEBUG', False),
    )
