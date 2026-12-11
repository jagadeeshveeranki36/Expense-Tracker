"""JWT access/refresh authentication and timed signed email/password tokens."""

import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Any, Callable, Optional, Tuple

import jwt
from flask import current_app, g, jsonify, request
from flask_login import current_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from models import db
from models.revoked_token import RevokedToken
from models.user import User


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _jwt_secret() -> str:
    return str(current_app.config.get('JWT_SECRET_KEY') or current_app.config['SECRET_KEY'])


def _jwt_alg() -> str:
    return str(current_app.config.get('JWT_ALGORITHM', 'HS256'))


def create_token_pair(user: User) -> dict[str, Any]:
    """Issues JWT access + refresh tokens for a user."""
    now = _utcnow()
    access_ttl = int(current_app.config.get('JWT_ACCESS_EXPIRES_SECONDS', 900))
    refresh_ttl = int(current_app.config.get('JWT_REFRESH_EXPIRES_SECONDS', 86400 * 7))

    access_jti = uuid.uuid4().hex
    refresh_jti = uuid.uuid4().hex

    access_payload = {
        'sub': str(user.id),
        'type': 'access',
        'jti': access_jti,
        'iat': int(now.timestamp()),
        'exp': int((now + timedelta(seconds=access_ttl)).timestamp()),
    }
    refresh_payload = {
        'sub': str(user.id),
        'type': 'refresh',
        'jti': refresh_jti,
        'iat': int(now.timestamp()),
        'exp': int((now + timedelta(seconds=refresh_ttl)).timestamp()),
    }

    secret = _jwt_secret()
    alg = _jwt_alg()
    return {
        'access_token': jwt.encode(access_payload, secret, algorithm=alg),
        'refresh_token': jwt.encode(refresh_payload, secret, algorithm=alg),
        'token_type': 'Bearer',
        'expires_in': access_ttl,
    }


def is_token_revoked(jti: str) -> bool:
    if not jti:
        return True
    return db.session.query(RevokedToken.id).filter_by(jti=jti).first() is not None


def revoke_token_payload(payload: dict[str, Any]) -> None:
    jti = payload.get('jti')
    if not jti or is_token_revoked(jti):
        return
    exp_ts = payload.get('exp')
    if exp_ts:
        exp_dt = datetime.fromtimestamp(int(exp_ts), tz=timezone.utc).replace(tzinfo=None)
    else:
        exp_dt = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=7)

    db.session.add(
        RevokedToken(
            jti=str(jti),
            token_type=str(payload.get('type', 'refresh')),
            expires_at=exp_dt,
        )
    )
    db.session.commit()


def decode_token(token: str, expected_type: str = 'access') -> dict[str, Any]:
    """Decodes and validates a JWT token against type and revocation list."""
    payload = jwt.decode(token, _jwt_secret(), algorithms=[_jwt_alg()])
    if payload.get('type') != expected_type:
        raise jwt.InvalidTokenError(f"Expected {expected_type} token.")
    if is_token_revoked(str(payload.get('jti', ''))):
        raise jwt.InvalidTokenError("Token has been revoked.")
    return dict(payload)


def get_api_user() -> Optional[User]:
    """Resolves authenticated user from Bearer JWT first, falling back to session."""
    if hasattr(g, '_resolved_api_user') and g._resolved_api_user is not None:
        return g._resolved_api_user

    auth_header = request.headers.get('Authorization', '').strip()
    if auth_header.lower().startswith('bearer '):
        raw_token = auth_header[7:].strip()
        try:
            payload = decode_token(raw_token, expected_type='access')
            user_id = int(payload['sub'])
            user = db.session.get(User, user_id)
            if user:
                g._resolved_api_user = user
                g.jwt_payload = payload
                return user
        except (jwt.PyJWTError, ValueError, KeyError):
            return None

    if current_user and getattr(current_user, 'is_authenticated', False):
        return current_user
    return None


def api_auth_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator enforcing valid Bearer JWT or active Flask-Login session on API endpoints."""
    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        auth_header = request.headers.get('Authorization', '').strip()
        if auth_header.lower().startswith('bearer '):
            raw_token = auth_header[7:].strip()
            try:
                payload = decode_token(raw_token, expected_type='access')
                user = db.session.get(User, int(payload['sub']))
                if not user:
                    return jsonify({'error': 'Unauthorized', 'message': 'Account not found.'}), 401
                g._resolved_api_user = user
                g.jwt_payload = payload
                return fn(*args, **kwargs)
            except jwt.ExpiredSignatureError:
                return jsonify({'error': 'Token expired', 'message': 'Access token has expired.'}), 401
            except (jwt.PyJWTError, ValueError, KeyError) as exc:
                return jsonify({'error': 'Invalid token', 'message': str(exc)}), 401

        if current_user and getattr(current_user, 'is_authenticated', False):
            g._resolved_api_user = current_user
            return fn(*args, **kwargs)

        return jsonify({'error': 'Unauthorized', 'message': 'Authentication required.'}), 401

    return wrapper


def generate_signed_token(purpose: str, user_id: int, email: str) -> str:
    """Creates a signed expiring token for email verification or password reset."""
    serializer = URLSafeTimedSerializer(str(current_app.config['SECRET_KEY']))
    return serializer.dumps({'uid': user_id, 'email': email, 'purpose': purpose}, salt=f'et-{purpose}')


def verify_signed_token(purpose: str, token: str, max_age: int = 3600) -> Tuple[Optional[dict[str, Any]], Optional[str]]:
    """Verifies an expiring timed token, returning (payload, error_message)."""
    serializer = URLSafeTimedSerializer(str(current_app.config['SECRET_KEY']))
    try:
        data = serializer.loads(token, salt=f'et-{purpose}', max_age=max_age)
        if not isinstance(data, dict) or data.get('purpose') != purpose:
            return None, 'Invalid security token.'
        return data, None
    except SignatureExpired:
        return None, 'This link has expired. Please request a new one.'
    except BadSignature:
        return None, 'Invalid or tampered security link.'
