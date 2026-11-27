"""Every critical state change goes through here."""
from sqlalchemy.orm import Session

from ..database.models import AuditLog
from .clock import now


def log(db: Session, actor: str, action: str, entity_type: str, entity_id, details: dict | None = None) -> AuditLog:
    row = AuditLog(ts=now(), actor=actor, action=action, entity_type=entity_type, entity_id=str(entity_id),
                   details=details or {})
    db.add(row)
    return row
