"""People, organisations, sessions, consent and audit."""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Record, choice
from app.models.enums import CodePurpose, ConsentKind, Role, Sex


class User(Record, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[Role] = mapped_column(choice(Role), index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    email_verified_at: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]
    failed_logins: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None]
    token_version: Mapped[int] = mapped_column(default=1)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    patient: Mapped["Patient | None"] = relationship(back_populates="user", uselist=False)
    doctor: Mapped["Doctor | None"] = relationship(back_populates="user", uselist=False)
    nurse: Mapped["Nurse | None"] = relationship(back_populates="user", uselist=False)

    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)


class EmailCode(Record, Base):
    __tablename__ = "email_codes"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[CodePurpose] = mapped_column(choice(CodePurpose))
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime]
    attempts: Mapped[int] = mapped_column(default=0)
    used_at: Mapped[datetime | None]


class Invitation(Record, Base):
    __tablename__ = "invitations"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class RefreshToken(Record, Base):
    __tablename__ = "refresh_tokens"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    family: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class Hospital(Record, Base):
    __tablename__ = "hospitals"
    name: Mapped[str] = mapped_column(String(160), unique=True)
    city: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(30))
    is_active: Mapped[bool] = mapped_column(default=True)
    departments: Mapped[list["Department"]] = relationship(back_populates="hospital", order_by="Department.name")


class Department(Record, Base):
    __tablename__ = "departments"
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    hospital: Mapped[Hospital] = relationship(back_populates="departments")
    __table_args__ = (UniqueConstraint("hospital_id", "name"),)


class StaffProfile(Record):
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("departments.id"), index=True)
    license_number: Mapped[str | None] = mapped_column(String(40))


class Doctor(StaffProfile, Base):
    __tablename__ = "doctors"
    specialty: Mapped[str] = mapped_column(String(120))
    can_register_patients: Mapped[bool] = mapped_column(default=False)
    user: Mapped[User] = relationship(back_populates="doctor")
    hospital: Mapped[Hospital] = relationship()
    department: Mapped[Department | None] = relationship()


class Nurse(StaffProfile, Base):
    __tablename__ = "nurses"
    user: Mapped[User] = relationship(back_populates="nurse")
    hospital: Mapped[Hospital] = relationship()
    department: Mapped[Department | None] = relationship()


class Patient(Record, Base):
    __tablename__ = "patients"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    # Empty only for people who registered themselves and have not been linked to a hospital yet.
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hospitals.id"), index=True)
    record_number: Mapped[str] = mapped_column(String(24), unique=True)
    date_of_birth: Mapped[date]
    sex: Mapped[Sex] = mapped_column(choice(Sex))
    phone: Mapped[str | None] = mapped_column(String(30))
    emergency_contact_name: Mapped[str | None] = mapped_column(String(120))
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(30))
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    user: Mapped[User] = relationship(back_populates="patient")
    hospital: Mapped[Hospital | None] = relationship()


class CareTeamMember(Record, Base):
    """The single source of truth for which staff may open which patient record."""

    __tablename__ = "patient_care_team"
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    ended_at: Mapped[datetime | None]
    user: Mapped[User] = relationship(foreign_keys=[user_id])
    patient: Mapped[Patient] = relationship()
    __table_args__ = (
        Index("uq_care_team_active", "patient_id", "user_id", unique=True, postgresql_where=text("ended_at IS NULL")),
    )


class ConsentRecord(Record, Base):
    """Append-only history. The newest row for a kind is the current choice."""

    __tablename__ = "consent_records"
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id"), index=True)
    kind: Mapped[ConsentKind] = mapped_column(choice(ConsentKind))
    granted: Mapped[bool]
    notice_version: Mapped[str] = mapped_column(String(20))


class AuditLog(Record, Base):
    """Append-only (enforced by a database trigger). Holds identifiers, never clinical content."""

    __tablename__ = "audit_logs"
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    actor_role: Mapped[str | None] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(80), index=True)
    resource: Mapped[str] = mapped_column(String(60))
    resource_id: Mapped[str | None] = mapped_column(String(60))
    patient_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("patients.id"), index=True)
    outcome: Mapped[str] = mapped_column(String(20), default="success")
    ip_address: Mapped[str | None] = mapped_column(String(45))


class Notification(Record, Base):
    __tablename__ = "notifications"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(String(400))
    link: Mapped[str | None] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(20), default="info")
    read_at: Mapped[datetime | None]


class AppSetting(Record, Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(60), unique=True)
    value: Mapped[dict | list | int | str | bool] = mapped_column(JSONB)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
