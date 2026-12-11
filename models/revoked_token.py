from datetime import datetime, timezone

from models import db


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class RevokedToken(db.Model):
    """Blacklist of revoked JWT access and refresh JTIs."""
    __tablename__ = 'revoked_tokens'

    id = db.Column(db.Integer, primary_key=True)
    jti = db.Column(db.String(64), unique=True, nullable=False, index=True)
    token_type = db.Column(db.String(16), nullable=False, default='refresh')
    expires_at = db.Column(db.DateTime, nullable=False)
    revoked_at = db.Column(db.DateTime, default=_utcnow)
