"""Shapes of requests and responses shared by several route modules."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

import email_validator
from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.core.config import get_settings
from app.models import Role

# The synthetic accounts use the reserved ".test" domain, so mail can never reach a real person.
# The validator refuses that domain by default. Production keeps refusing it.
if get_settings().app_env != "production" and "test" in email_validator.SPECIAL_USE_DOMAIN_NAMES:
    email_validator.SPECIAL_USE_DOMAIN_NAMES.remove("test")

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
OptionalText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] | None
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[\d\s().-]{6,28}$")]
Email = Annotated[EmailStr, AfterValidator(lambda value: value.lower())]


def strong(password: str) -> str:
    if password.isdigit() or password.isalpha():
        raise ValueError("Use a mix of letters and numbers or symbols.")
    if len(set(password)) < 5:
        raise ValueError("Use a less repetitive password.")
    return password


Password = Annotated[str, Field(min_length=10, max_length=128), AfterValidator(strong)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Person(Output):
    id: UUID
    full_name: str
    role: Role


class HospitalRef(Output):
    id: UUID
    name: str


class PatientHeader(Output):
    id: UUID
    full_name: str
    record_number: str
    date_of_birth: date
    sex: str
    phone: str | None
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    is_synthetic: bool
    hospital: HospitalRef | None


class Stamp(Output):
    id: UUID
    created_at: datetime
