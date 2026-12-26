"""Tests run against a real PostgreSQL database whose name must end in _test.

With `pytest -n 4`, every worker gets its own database, so they cannot disturb each other.
"""

import os
import re
from datetime import timedelta

import psycopg
import pytest

_url, _name = os.environ["DATABASE_URL"].rsplit("/", 1)
if worker := os.environ.get("PYTEST_XDIST_WORKER"):
    assert _name.endswith("_test"), "Refusing to run tests against a non-test database"
    _worker_name = f"{_name.removesuffix('_test')}_{worker}_test"
    with psycopg.connect(f"{_url}/{_name}", autocommit=True) as _connection:
        if not _connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", [_worker_name]).fetchone():
            _connection.execute(f'CREATE DATABASE "{_worker_name}"')
    os.environ["DATABASE_URL"] = f"{_url}/{_worker_name}"

from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from alembic import command
from app.core import email
from app.core.clock import now, today
from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.main import app
from app.models import Base, Department, Doctor, Hospital, Nurse, Patient, Role, Sex, User
from app.services import accounts
from app.services.rules import RULE_TEMPLATE

PASSWORD = "correct-horse-42"
HASH = hash_password(PASSWORD)


@pytest.fixture(scope="session", autouse=True)
def schema(request):
    if not any(item.get_closest_marker("integration") for item in request.session.items):
        yield
        return
    assert engine.url.database.endswith("_test"), "Refusing to run tests against a non-test database"
    command.upgrade(Config("alembic.ini"), "head")
    yield
    engine.dispose()


@pytest.fixture
def db():
    tables = ", ".join(Base.metadata.tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))
    email.outbox.clear()
    with SessionLocal() as session:
        yield session


class World:
    """A small hospital: one admin, two doctors, two nurses and two patients."""

    def __init__(self, db):
        self.db = db
        self.hospital = Hospital(name="Test Hospital", city="Dublin")
        db.add(self.hospital)
        db.flush()
        self.department = Department(hospital_id=self.hospital.id, name="Surgery")
        db.add(self.department)
        self.admin = self.user("admin", Role.ADMIN)
        self.doctor, self.other_doctor = self.staff("doctor", Role.DOCTOR), self.staff("doctor2", Role.DOCTOR)
        self.nurse, self.other_nurse = self.staff("nurse", Role.NURSE), self.staff("nurse2", Role.NURSE)
        self.patient, self.other_patient = self.new_patient("patient"), self.new_patient("patient2")
        for staff in (self.doctor, self.nurse):
            accounts.assign(db, self.patient, staff, self.admin.id)
        accounts.assign(db, self.other_patient, self.other_doctor, self.admin.id)
        db.commit()

    def user(self, name, role):
        user = User(
            email=f"{name}@example.com",
            full_name=f"{name.title()} Person",
            role=role,
            password_hash=HASH,
            email_verified_at=now(),
        )
        self.db.add(user)
        self.db.flush()
        return user

    def staff(self, name, role):
        user = self.user(name, role)
        shared = {"user_id": user.id, "hospital_id": self.hospital.id}
        self.db.add(Doctor(specialty="Surgery", **shared) if role is Role.DOCTOR else Nurse(**shared))
        self.db.flush()
        return user

    def new_patient(self, name):
        user = self.user(name, Role.PATIENT)
        patient = Patient(
            user_id=user.id,
            hospital_id=self.hospital.id,
            sex=Sex.OTHER,
            record_number=accounts.new_record_number(self.db),
            date_of_birth=today() - timedelta(days=15000),
            is_synthetic=True,
        )
        self.db.add(patient)
        self.db.flush()
        return patient


@pytest.fixture
def world(db):
    return World(db)


class Api:
    """A signed-in browser for one user."""

    def __init__(self, address=None):
        self.client = TestClient(app)
        self.address = address
        if address:
            result = self.client.post("/api/auth/login", json={"email": address, "password": PASSWORD})
            assert result.status_code == 200, result.text
            self.client.headers["Authorization"] = f"Bearer {result.json()['access_token']}"

    def __getattr__(self, method):
        call = getattr(self.client, method)
        return lambda path, *args, **kwargs: call(f"/api{path}", *args, **kwargs)


@pytest.fixture
def anon(world):
    return Api()


@pytest.fixture
def as_user(world):
    return lambda name: Api(f"{name}@example.com")


def ok(response, status=200):
    assert response.status_code == status, f"{response.status_code}: {response.text}"
    return response.json() if response.content else None


def code_from_email():
    body = email.outbox[-1].get_body(("plain",)).get_content()
    return re.search(r"\b(\d{6})\b", body).group(1)


def token_from_email():
    body = email.outbox[-1].get_body(("plain",)).get_content()
    return re.search(r"#token=(\S+)", body).group(1)


def discharge_body(admission_id, **changes):
    return {
        "admission_id": admission_id,
        "discharged_on": str(today()),
        "diagnosis": "Synthetic: recovery after knee surgery",
        "instructions": "Rest and keep the wound dry.",
        "monitoring_days": 14,
        "care_plan": {
            "title": "Knee recovery",
            "goals": ["Walk daily"],
            "instructions": "Rest, ice, elevate.",
            "rules": RULE_TEMPLATE,
        },
        "medications": [{"name": "Medicine A", "dosage": "1 tablet", "times": ["20:00", "08:00"]}],
    } | changes


@pytest.fixture
def monitored(world, as_user):
    """The first patient, discharged by their doctor and being monitored."""
    doctor = as_user("doctor")
    admission = ok(
        doctor.post(
            "/admissions",
            json={"patient_id": str(world.patient.id), "admitted_on": str(today()), "reason": "Planned surgery"},
        ),
        201,
    )
    world.discharge = ok(doctor.post("/discharge", json=discharge_body(admission["id"])), 201)
    world.episode_id = world.discharge["episode"]["id"]
    return world


def check_in(**changes):
    return {
        "condition": "better",
        "pain_level": 2,
        "adherence": "taken",
        "vitals": {"temperature": 36.8, "systolic": 120, "diastolic": 78, "heart_rate": 72},
    } | changes
