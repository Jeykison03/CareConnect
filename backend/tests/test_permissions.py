"""Proof that people only reach the records they are allowed to."""

import pytest
from sqlalchemy import select

from app.models import AuditLog
from tests.conftest import Api, check_in, ok

pytestmark = pytest.mark.integration
RECORD_ROUTES = [
    "/patients/{id}",
    "/admissions?patient_id={id}",
    "/discharge?patient_id={id}",
    "/care-plans?patient_id={id}",
    "/care-plans/episodes?patient_id={id}",
    "/medications?patient_id={id}",
    "/check-ins?patient_id={id}",
    "/vitals/series?patient_id={id}",
    "/messages?patient_id={id}",
]
STAFF_ROUTES = [
    "/patients/{id}/notes",
    "/alerts?patient_id={id}",
    "/alerts/contacts?patient_id={id}",
    "/ai/summaries?patient_id={id}",
    "/ai/trends?patient_id={id}",
]


@pytest.mark.parametrize("name", ["doctor", "nurse"])
def test_assigned_staff_can_open_the_record(monitored, as_user, name):
    browser = as_user(name)
    for route in RECORD_ROUTES + STAFF_ROUTES:
        ok(browser.get(route.format(id=monitored.patient.id)))


@pytest.mark.parametrize("name", ["doctor2", "nurse2", "patient2"])
def test_unassigned_people_cannot_open_the_record(monitored, as_user, name):
    browser = as_user(name)
    for route in RECORD_ROUTES:
        assert browser.get(route.format(id=monitored.patient.id)).status_code == 404, route
    for route in STAFF_ROUTES:
        expected = 403 if name == "patient2" else 404
        assert browser.get(route.format(id=monitored.patient.id)).status_code == expected, route


def test_administrator_cannot_open_medical_records(monitored, as_user):
    admin = as_user("admin")
    for route in RECORD_ROUTES + STAFF_ROUTES:
        assert admin.get(route.format(id=monitored.patient.id)).status_code == 403, route
    listing = ok(admin.get("/admin/patients"))
    clinical = {"diagnosis", "episode", "condition", "severity", "pain_history", "date_of_birth"}
    assert not clinical & set(listing["items"][0])


def test_unassigned_staff_cannot_write(monitored, as_user):
    pid, doctor, nurse = str(monitored.patient.id), as_user("doctor2"), as_user("nurse2")
    note = {"content": "x"}
    attempts = [
        doctor.post(f"/patients/{pid}/notes", json=note),
        nurse.post(f"/patients/{pid}/notes", json=note),
        doctor.post("/admissions", json={"patient_id": pid, "admitted_on": "2026-01-01", "reason": "x"}),
        doctor.post("/medications", json={"patient_id": pid, "name": "A", "dosage": "1", "times": ["08:00"]}),
        doctor.post(f"/care-plans/episodes/{monitored.episode_id}/close", json={"outcome": "x"}),
        nurse.post("/messages", json={"patient_id": pid, "body": "hello"}),
        nurse.post(f"/ai/summaries?patient_id={pid}"),
        nurse.post("/alerts/contacts", json={"patient_id": pid, "method": "phone", "outcome": "reached"}),
        nurse.post("/alerts/tasks", json={"patient_id": pid, "title": "x", "due_on": "2099-01-01"}),
    ]
    assert [a.status_code for a in attempts] == [404] * len(attempts)


def test_alert_actions_are_limited_to_the_care_team(monitored, as_user):
    ok(as_user("patient").post("/check-ins", json=check_in(pain_level=8)), 201)
    alert = ok(as_user("nurse").get("/alerts"))["items"][0]["id"]
    outsider = as_user("nurse2")
    assert ok(outsider.get("/alerts"))["total"] == 0
    assert outsider.post(f"/alerts/{alert}/acknowledge").status_code == 404
    assert outsider.post(f"/alerts/{alert}/resolve", json={"note": "x"}).status_code == 404


def test_lists_only_contain_assigned_patients(monitored, as_user):
    assert [p["id"] for p in ok(as_user("doctor").get("/patients"))["items"]] == [str(monitored.patient.id)]
    assert ok(as_user("nurse2").get("/patients"))["total"] == 0
    assert ok(as_user("doctor").get("/patients?search=patient2"))["total"] == 0


def test_removing_an_assignment_ends_access_immediately(monitored, as_user):
    nurse, pid = as_user("nurse"), monitored.patient.id
    ok(nurse.get(f"/patients/{pid}"))
    ok(as_user("admin").delete(f"/admin/assignments?patient_id={pid}&user_id={monitored.nurse.id}"), 204)
    assert nurse.get(f"/patients/{pid}").status_code == 404


def test_deactivated_account_loses_access_immediately(world, as_user):
    nurse = as_user("nurse")
    ok(as_user("admin").patch(f"/admin/users/{world.nurse.id}/status", json={"is_active": False}))
    assert nurse.get("/patients").status_code == 401
    assert nurse.post("/auth/refresh").status_code == 401


def test_nurse_cannot_change_doctor_decisions(monitored, as_user):
    nurse, pid = as_user("nurse"), str(monitored.patient.id)
    medication = ok(nurse.get(f"/medications?patient_id={pid}"))[0]["id"]
    assert nurse.post(f"/medications/{medication}/stop", json={"reason": "x"}).status_code == 403
    assert nurse.post("/medications", json={}).status_code == 403
    assert nurse.post("/discharge", json={}).status_code == 403
    assert nurse.post("/care-plans", json={}).status_code == 403
    assert nurse.post("/appointments", json={}).status_code == 403


@pytest.mark.parametrize("name", ["doctor", "nurse", "patient"])
def test_only_administrators_reach_admin_routes(world, as_user, name):
    browser = as_user(name)
    for route in ("/admin/stats", "/admin/users", "/admin/patients", "/admin/settings", "/audit-logs"):
        assert browser.get(route).status_code == 403
    assert browser.post("/doctors", json={}).status_code == 403


def test_every_route_except_public_ones_requires_sign_in(world):
    from app.main import app

    public = {"/api/health"} | {
        f"/api/auth/{p}"
        for p in (
            "login",
            "register",
            "verify-email",
            "resend-code",
            "forgot-password",
            "reset-password",
            "invitation",
            "activate",
            "refresh",
            "logout",
        )
    }
    client = Api().client
    blank = "00000000-0000-0000-0000-000000000000"
    for path, methods in app.openapi()["paths"].items():
        if path in public:
            continue
        url = path
        while "{" in url:
            url = url[: url.index("{")] + blank + url[url.index("}") + 1 :]
        for method in methods:
            assert client.request(method.upper(), url).status_code == 401, f"{method} {path}"


def test_refused_access_is_audited(monitored, as_user, db):
    as_user("nurse2").get(f"/patients/{monitored.patient.id}")
    entry = db.scalar(select(AuditLog).where(AuditLog.outcome == "denied"))
    assert entry.actor_id == monitored.other_nurse.id and entry.action == "view_record"


def test_doctor_registers_patients_only_when_authorised(world, as_user):
    body = {"email": "p9@example.com", "full_name": "Patient Nine", "date_of_birth": "1990-01-01", "sex": "male"}
    doctor = as_user("doctor")
    assert doctor.post("/patients", json=body).status_code == 403
    ok(as_user("admin").patch(f"/doctors/{world.doctor.id}", json={"can_register_patients": True}))
    created = ok(doctor.post("/patients", json=body), 201)
    ok(doctor.get(f"/patients/{created['id']}"))
    assert as_user("nurse").post("/patients", json=body).status_code == 403


def test_allowed_access_is_audited(monitored, as_user, db):
    as_user("nurse").get(f"/patients/{monitored.patient.id}")
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "view_record", AuditLog.outcome != "denied"))
    assert entry.patient_id == monitored.patient.id
