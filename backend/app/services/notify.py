from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CareTeamMember, Notification, Role, User


def team(db: Session, patient_id: UUID, *roles: Role) -> list[User]:
    query = (
        select(User)
        .join(CareTeamMember, CareTeamMember.user_id == User.id)
        .where(CareTeamMember.patient_id == patient_id, CareTeamMember.ended_at.is_(None), User.is_active.is_(True))
    )
    if roles:
        query = query.where(User.role.in_(roles))
    return list(db.scalars(query))


def send(
    db: Session, users: Iterable[User | UUID], title: str, body: str, link: str | None = None, severity: str = "info"
) -> None:
    for user in users:
        db.add(
            Notification(
                user_id=user if isinstance(user, UUID) else user.id,
                title=title,
                body=body,
                link=link,
                severity=severity,
            )
        )
