"""Repository for AuditLog persistence."""

from models import db
from models.audit_log import AuditLog


class AuditRepository:
    @staticmethod
    def add(entry: AuditLog) -> AuditLog:
        db.session.add(entry)
        db.session.commit()
        return entry

    @staticmethod
    def list_for_user(user_id: int, limit: int = 100) -> list[AuditLog]:
        return list(
            AuditLog.query.filter_by(user_id=user_id)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
            .all()
        )
