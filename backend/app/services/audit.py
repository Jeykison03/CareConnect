from uuid import UUID

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog, User


def client_ip(request: Request | None) -> str | None:
    return request.client.host if request and request.client else None


def record(
    db: Session,
    actor: User | None,
    action: str,
    resource: str,
    resource_id: UUID | str | None = None,
    patient_id: UUID | None = None,
    outcome: str = "success",
    request: Request | None = None,
) -> None:
    """Add an audit entry to the current transaction, so it is saved with the change it describes."""
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            actor_role=actor.role.value if actor else None,
            action=action,
            resource=resource,
            resource_id=str(resource_id) if resource_id else None,
            patient_id=patient_id,
            outcome=outcome,
            ip_address=client_ip(request),
        )
    )
