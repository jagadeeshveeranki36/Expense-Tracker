import os

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

INSECURE_PLACEHOLDER_SECRETS = {
    '',
    'dev_secret_key_change_me_in_production_12345',
    'csrf_secret_key_change_me_54321',
    'super-secret-floating-antigravity-key',
    'another-super-secret-csrf-token-key',
    'replace-with-a-64-char-random-secret-key',
    'replace-with-a-64-char-random-csrf-key',
    'replace-with-a-64-char-random-jwt-key',
}


class Config:
    """Base application configurations."""
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-only-insecure-secret-key-local-32b'
    WTF_CSRF_ENABLED = True
    WTF_CSRF_SECRET_KEY = os.environ.get('WTF_CSRF_SECRET_KEY') or 'dev-only-insecure-csrf-key-local-32b'
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY') or 'dev-only-insecure-jwt-key-local-32b'

    HOST = os.environ.get('HOST', '127.0.0.1')
    PORT = int(os.environ.get('PORT', '5000'))
    DEBUG = os.environ.get('FLASK_DEBUG', 'false').lower() in ('1', 'true', 'yes')
    TRUSTED_PROXY_COUNT = max(int(os.environ.get('TRUSTED_PROXY_COUNT', '0')), 0)
    DEFAULT_TIMEZONE = os.environ.get('DEFAULT_TIMEZONE', 'UTC')
    CORS_ORIGINS = [
        origin.strip()
        for origin in os.environ.get('CORS_ORIGINS', '').split(',')
        if origin.strip()
    ]

    # Database (normalize legacy postgres:// scheme for SQLAlchemy 2+)
    DATABASE_DIR = os.path.join(BASE_DIR, 'database')
    os.makedirs(DATABASE_DIR, exist_ok=True)
    _raw_db_url = os.environ.get(
        'DATABASE_URL',
        f'sqlite:///{os.path.join(DATABASE_DIR, "expense.db")}'
    )
    if _raw_db_url.startswith('postgres://'):
        _raw_db_url = _raw_db_url.replace('postgres://', 'postgresql://', 1)
    SQLALCHEMY_DATABASE_URI = _raw_db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = (
        {'pool_pre_ping': True, 'pool_recycle': 280}
        if not _raw_db_url.startswith('sqlite:')
        else {}
    )

    # Session & Upload Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_DURATION = 86400 * 30
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB request cap
    AVATAR_MAX_BYTES = 2 * 1024 * 1024    # 2 MB avatar cap
    AVATAR_UPLOAD_DIR = os.path.join(BASE_DIR, 'static', 'uploads', 'avatars')

    # Bcrypt cost factor (12 in dev & prod)
    BCRYPT_LOG_ROUNDS = 12

    # JWT Authentication
    JWT_ACCESS_EXPIRES_SECONDS = int(os.environ.get('JWT_ACCESS_EXPIRES_SECONDS', '900'))
    JWT_REFRESH_EXPIRES_SECONDS = int(os.environ.get('JWT_REFRESH_EXPIRES_SECONDS', str(86400 * 7)))
    JWT_ALGORITHM = 'HS256'

    # Email Verification Policy (optional in dev; can enforce via env)
    REQUIRE_EMAIL_VERIFICATION = os.environ.get('REQUIRE_EMAIL_VERIFICATION', 'false').lower() == 'true'

    # Receipt Attachments
    RECEIPT_MAX_BYTES = 5 * 1024 * 1024  # 5 MB receipt cap
    RECEIPT_UPLOAD_DIR = os.path.join(BASE_DIR, 'static', 'uploads', 'receipts')

    # Caching (Redis with in-memory fallback)
    REDIS_URL = os.environ.get('REDIS_URL', '')
    CACHE_DEFAULT_TTL = int(os.environ.get('CACHE_DEFAULT_TTL', '60'))

    # Email / Flask-Mail
    MAIL_SERVER = os.environ.get('MAIL_SERVER', '')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', '587'))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'true').lower() == 'true'
    MAIL_USE_SSL = os.environ.get('MAIL_USE_SSL', 'false').lower() == 'true'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME', '')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD', '')
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER', 'noreply@expensetracker.local')
    MAIL_SUPPRESS_SEND = os.environ.get(
        'MAIL_SUPPRESS_SEND',
        'true' if not os.environ.get('MAIL_SERVER') else 'false'
    ).lower() == 'true'

    # Scheduler
    ENABLE_SCHEDULER = os.environ.get('ENABLE_SCHEDULER', 'false').lower() == 'true'
    SCHEDULER_INTERVAL_MINUTES = int(os.environ.get('SCHEDULER_INTERVAL_MINUTES', '60'))

    # Rate Limiting
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = os.environ.get('REDIS_URL') or 'memory://'
    RATELIMIT_HEADERS_ENABLED = True

    # Captcha Provider: none (default, disabled) | dev | turnstile | hcaptcha
    CAPTCHA_PROVIDER = os.environ.get('CAPTCHA_PROVIDER', 'none').lower()
    TURNSTILE_SITE_KEY = os.environ.get('TURNSTILE_SITE_KEY', '')
    TURNSTILE_SECRET_KEY = os.environ.get('TURNSTILE_SECRET_KEY', '')
    HCAPTCHA_SITE_KEY = os.environ.get('HCAPTCHA_SITE_KEY', '')
    HCAPTCHA_SECRET_KEY = os.environ.get('HCAPTCHA_SECRET_KEY', '')

    # Live Exchange Rates
    EXCHANGE_RATE_API_URL = os.environ.get(
        'EXCHANGE_RATE_API_URL',
        'https://api.frankfurter.app/latest?from=USD'
    )
    EXCHANGE_RATE_CACHE_FILE = os.path.join(DATABASE_DIR, 'exchange_rates_cache.json')
    EXCHANGE_RATE_TTL_SECONDS = 86400  # 24 hours

    @classmethod
    def validate(cls):
        """Hook for environment-specific startup validation."""
        return


class DevelopmentConfig(Config):
    """Development configuration."""
    ENV = 'development'


class ProductionConfig(Config):
    """Production configuration with strict secret enforcement."""
    DEBUG = False
    ENV = 'production'
    TRUSTED_PROXY_COUNT = max(int(os.environ.get('TRUSTED_PROXY_COUNT', '1')), 0)
    SECRET_KEY = os.environ.get('SECRET_KEY', '')
    WTF_CSRF_SECRET_KEY = os.environ.get('WTF_CSRF_SECRET_KEY', '')
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY', '')
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'true').lower() == 'true'
    REMEMBER_COOKIE_SECURE = os.environ.get('REMEMBER_COOKIE_SECURE', 'true').lower() == 'true'

    @classmethod
    def validate(cls):
        for var_name in ('SECRET_KEY', 'WTF_CSRF_SECRET_KEY', 'JWT_SECRET_KEY'):
            val = getattr(cls, var_name, '')
            if not val or val in INSECURE_PLACEHOLDER_SECRETS or len(val) < 16:
                raise RuntimeError(
                    f"Production startup aborted: {var_name} must be set to a strong secret (>=16 chars)."
                )


class TestingConfig(Config):
    """Isolated in-memory testing configuration."""
    TESTING = True
    DEBUG = False
    TRUSTED_PROXY_COUNT = 0
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    BCRYPT_LOG_ROUNDS = 4
    RATELIMIT_STORAGE_URI = 'memory://'
    MAIL_SUPPRESS_SEND = True
    ENABLE_SCHEDULER = False
    EXCHANGE_RATE_CACHE_FILE = os.path.join(Config.DATABASE_DIR, 'test_rates_cache.json')


config_by_name = {
    'dev': DevelopmentConfig,
    'development': DevelopmentConfig,
    'prod': ProductionConfig,
    'production': ProductionConfig,
    'test': TestingConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig,
}
