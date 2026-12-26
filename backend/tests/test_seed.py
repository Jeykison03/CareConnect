import sys

import pytest
from sqlalchemy import func, select

from app.models import Alert, Patient, User
from scripts import seed
from tests.conftest import Api

pytestmark = pytest.mark.integration


def test_seed_is_synthetic_and_refuses_to_run_twice(db, monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", "demo-password-1")
    monkeypatch.setattr(sys, "argv", ["seed", "--patients", "12"])
    seed.main()
    assert db.scalar(select(func.count()).select_from(Patient)) == 12
    assert db.scalar(select(func.count()).select_from(Patient).where(Patient.is_synthetic.is_(False))) == 0
    assert all(address.endswith("@careconnect.test") for address in db.scalars(select(User.email)))
    assert db.scalar(select(func.count()).select_from(Alert)) > 0
    for role in ("admin", "doctor", "nurse", "patient"):
        login = Api().post("/auth/login", json={"email": f"{role}@careconnect.test", "password": "demo-password-1"})
        assert login.status_code == 200 and login.json()["user"]["role"] == role
    with pytest.raises(SystemExit, match="already has accounts"):
        seed.main()


def test_reset_never_deletes_unmarked_patients(world, db, monkeypatch):
    world.patient.is_synthetic = False
    db.commit()
    monkeypatch.setenv("DEMO_PASSWORD", "demo-password-1")
    monkeypatch.setattr(sys, "argv", ["seed", "--reset"])
    with pytest.raises(SystemExit, match="not marked as synthetic"):
        seed.main()
