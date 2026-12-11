"""Security & sensitive-action audit logging service."""

import json
from typing import Any, Optional

from flask import has_request_context, request

from models.audit_log import AuditLog
from repositories.audit_repository import AuditRepository


class AuditService:
    @staticmethod
    def log_event(
        action: str,
        user_id: Optional[int] = None,
        details: Optional[dict[str, Any]] = None,
    ) -> AuditLog:
        ip_addr = None
        ua = None
        if has_request_context():
            ip_addr = (request.remote_addr or '')[:64]
            ua = (request.headers.get('User-Agent') or '')[:255]

        entry = AuditLog(
            user_id=user_id,
            action=action[:64],
            ip_address=ip_addr,
            user_agent=ua,
            details=json.dumps(details) if details else None,
        )
        return AuditRepository.add(entry)

    @staticmethod
    def list_for_user(user_id: int, limit: int = 100) -> list[dict[str, Any]]:
        return [e.to_dict() for e in AuditRepository.list_for_user(user_id, limit=limit)]
