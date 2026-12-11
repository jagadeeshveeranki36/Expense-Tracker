from datetime import datetime, timezone

from models import db


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class LoginAttempt(db.Model):
    """Server-side login throttling and exponential backoff lockouts keyed by IP + email."""
    __tablename__ = 'login_attempts'
    __table_args__ = (
        db.UniqueConstraint('ip_address', 'email', name='_ip_email_uc'),
        db.Index('ix_login_attempts_ip_email', 'ip_address', 'email'),
    )

    id = db.Column(db.Integer, primary_key=True)
    ip_address = db.Column(db.String(64), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    failed_count = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime, nullable=True)
    last_attempt_at = db.Column(db.DateTime, default=_utcnow)

    def __repr__(self):
        return f'<LoginAttempt {self.ip_address} {self.email} count={self.failed_count}>'
