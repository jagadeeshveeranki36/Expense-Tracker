"""Shared pytest fixtures for the Expense Tracker test suite."""


import pytest

from app import create_app
from models import db
from models.user import User
from utils.cache import cache_store
from utils.jwt_auth import create_token_pair


@pytest.fixture()
def app(tmp_path):
    cache_store.clear_all()
    application = create_app('test')
    application.config['TESTING'] = True
    application.config['WTF_CSRF_ENABLED'] = False
    application.config['MAIL_SUPPRESS_SEND'] = True
    application.config['CAPTCHA_PROVIDER'] = 'dev'
    application.config['AVATAR_UPLOAD_DIR'] = str(tmp_path / 'avatars')
    application.config['RECEIPT_UPLOAD_DIR'] = str(tmp_path / 'receipts')
    application.config['EXCHANGE_RATE_CACHE_FILE'] = str(tmp_path / 'rates_cache.json')

    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
    cache_store.clear_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def user_factory(app):
    def _create(
        username='alice_fin',
        email='alice@example.com',
        password='StrongPassword!2026',
        currency='USD',
        bank_name='HDFC Bank',
        email_verified=True,
    ) -> User:
        with app.app_context():
            u = User(
                username=username,
                email=email.lower(),
                currency=currency,
                bank_name=bank_name,
                email_verified=email_verified,
            )
            u.set_password(password)
            db.session.add(u)
            db.session.commit()
            user_id = u.id
        with app.app_context():
            return db.session.get(User, user_id)

    return _create


@pytest.fixture()
def auth_headers(app):
    def _headers(user: User) -> dict[str, str]:
        with app.app_context():
            u = db.session.get(User, user.id)
            pair = create_token_pair(u)
            return {
                'Authorization': f"Bearer {pair['access_token']}",
                'X-Refresh-Token': pair['refresh_token'],
            }

    return _headers
