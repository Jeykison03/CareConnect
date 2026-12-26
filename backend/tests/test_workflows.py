from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.core.clock import now, today
from app.models import AISummary, Alert, AuditLog, CheckIn, Episode, VitalSign
from app.services import ai
from app.services.ai import providers
from app.services.monitoring import scan_missed_check_ins
from tests.conftest import check_in, discharge_body, ok

pytestmark = pytest.mark.integration


# ---------- administration ----------
def test_admin_manages_hospitals_staff_and_assignments(world, as_user):
    admin = as_user("admin")
    hospital = ok(admin.post("/hospitals", json={"name": "New Hospital", "city": "Cork"}), 201)
    assert admin.post("/hospitals", json={"name": "new hospital", "city": "Cork"}).status_code == 409
    department = ok(admin.post(f"/hospitals/{hospital['id']}/departments", json={"name": "Cardiology"}), 201)
    doctor = {
        "email": "new.doc@example.com",
        "full_name": "New Doctor",
        "specialty": "Cardiology",
        "hospital_id": hospital["id"],
        "department_id": department["id"],
    }
    created = ok(admin.post("/doctors", json=doctor), 201)
    assert created["activated"] is False
    assert admin.post("/doctors", json=doctor).status_code == 409
    wrong = {"patient_id": str(world.patient.id), "user_id": created["id"]}
    assert admin.post("/admin/assignments", json=wrong).json()["detail"]["code"] == "wrong_hospital"
    right = wrong | {"user_id": str(world.other_nurse.id)}
    ok(admin.post("/admin/assignments", json=right), 201)
    assert admin.post("/admin/assignments", json=right).status_code == 409
    assert ok(admin.get("/admin/stats"))["doctors"] == 3
    assert ok(admin.get("/admin/users?search=new&role=doctor"))["total"] == 1
    assert admin.patch(f"/admin/users/{world.admin.id}/status", json={"is_active": False}).status_code == 400


# ---------- discharge and care plan ----------
def test_discharge_starts_monitoring_with_plan_and_medication(monitored, as_user):
    patient, pid = as_user("patient"), monitored.patient.id
    dashboard = ok(patient.get("/patients/me/dashboard"))
    assert dashboard["episode"]["total_days"] == 14 and dashboard["plan"]["title"] == "Knee recovery"
    assert dashboard["medications"][0]["times"] == ["08:00", "20:00"]
    assert ok(patient.get(f"/discharge?patient_id={pid}"))[0]["diagnosis"].startswith("Synthetic")
    form = ok(patient.get("/check-ins/form"))
    assert {m["metric"]: m["required"] for m in form["measurements"]}["oxygen_saturation"] is False


def test_discharge_validation(world, as_user):
    doctor = as_user("doctor")
    admission = ok(
        doctor.post(
            "/admissions", json={"patient_id": str(world.patient.id), "admitted_on": str(today()), "reason": "x"}
        ),
        201,
    )["id"]
    early = discharge_body(admission, discharged_on=str(today() - timedelta(days=1)))
    assert doctor.post("/discharge", json=early).status_code == 422
    bad = discharge_body(admission)
    bad["care_plan"] = bad["care_plan"] | {"rules": [{"metric": "temperature", "low": 38, "high": 36}]}
    assert doctor.post("/discharge", json=bad).status_code == 422
    ok(doctor.post("/discharge", json=discharge_body(admission)), 201)
    assert doctor.post("/discharge", json=discharge_body(admission)).status_code == 409


def test_new_care_plan_version_keeps_the_old_one(monitored, as_user):
    doctor, pid = as_user("doctor"), monitored.patient.id
    new = {
        "episode_id": monitored.episode_id,
        "title": "Knee recovery",
        "instructions": "Start stairs.",
        "change_reason": "Good progress",
        "rules": [{"metric": "pain", "high": 4, "critical_high": 8}],
    }
    assert ok(doctor.post("/care-plans", json=new), 201)["version"] == 2
    assert [p["version"] for p in ok(doctor.get(f"/care-plans?patient_id={pid}"))] == [2, 1]
    assert len(ok(as_user("patient").get("/check-ins/form"))["measurements"]) == 1


def test_medication_can_be_added_and_stopped(monitored, as_user):
    doctor, pid = as_user("doctor"), str(monitored.patient.id)
    body = {"patient_id": pid, "name": "Medicine B", "dosage": "5 ml", "times": ["09:00"]}
    added = ok(doctor.post("/medications", json=body), 201)
    assert ok(doctor.post(f"/medications/{added['id']}/stop", json={"reason": "Finished"}))["active"] is False
    assert doctor.post(f"/medications/{added['id']}/stop", json={"reason": "again"}).status_code == 409
    assert doctor.post("/medications", json=body | {"times": ["25:00"]}).status_code == 422


# ---------- check-ins ----------
def test_normal_check_in_creates_summary_but_no_alert(monitored, as_user, db):
    result = ok(as_user("patient").post("/check-ins", json=check_in()), 201)
    assert result["team_notified"] is False and result["urgent_guidance"] is None
    assert db.scalar(select(func.count()).select_from(Alert)) == 0
    summary = db.scalar(select(AISummary))
    assert summary.provider == "demo" and "getting better" in summary.content


def test_measurements_are_optional(monitored, as_user):
    result = ok(as_user("patient").post("/check-ins", json={"condition": "same", "adherence": "taken"}), 201)
    assert result["team_notified"] is False


@pytest.mark.parametrize(
    "change",
    [
        {"pain_level": 11},
        {"vitals": {"temperature": 98.6}},
        {"vitals": {"systolic": 120}},
        {"vitals": {"systolic": 80, "diastolic": 120}},
        {"vitals": {"heart_rate": 500}},
        {"condition": "great"},
        {"symptoms": [{"code": "fever"}, {"code": "fever"}]},
        {"adherence": None},
    ],
)
def test_impossible_values_are_rejected(monitored, as_user, db, change):
    assert as_user("patient").post("/check-ins", json=check_in(**change)).status_code == 422
    assert db.scalar(select(func.count()).select_from(CheckIn)) == 0


def test_check_in_needs_an_active_plan(world, as_user):
    assert as_user("patient").post("/check-ins", json=check_in()).status_code == 409


def test_worsening_trend_alerts_nurse_once_with_all_reasons(monitored, as_user, db):
    patient = as_user("patient")
    for pain, temperature in [(3, 36.8), (4, 37.0), (6, 37.8), (7, 38.2)]:
        ok(
            patient.post(
                "/check-ins", json=check_in(pain_level=pain, vitals={"temperature": temperature}, condition="same")
            ),
            201,
        )
        db.execute(update(CheckIn).values(submitted_at=CheckIn.submitted_at - timedelta(days=1)))
        db.execute(update(VitalSign).values(recorded_at=VitalSign.recorded_at - timedelta(days=1)))
        db.commit()
    nurse = as_user("nurse")
    newest = max(ok(nurse.get("/alerts"))["items"], key=lambda a: a["created_at"])
    assert {"temperature_high", "temperature_rising", "pain_high", "pain_rising"} <= {
        f["code"] for f in newest["findings"]
    }
    assert ok(nurse.get("/notifications"))["unread"] >= 1
    assert ok(as_user("doctor").get("/notifications"))["unread"] == 0, "non-urgent alerts go to the nurse first"
    pid = monitored.patient.id
    trends = {t["metric"]: t["direction"] for t in ok(nurse.get(f"/ai/trends?patient_id={pid}"))["trends"]}
    assert trends["pain"] == trends["temperature"] == "rising"
    summary = ok(nurse.get(f"/ai/summaries?patient_id={pid}"))["items"][0]
    assert "Pain level has increased" in summary["content"]


@pytest.mark.parametrize(
    "change",
    [
        {"symptoms": [{"code": "shortness_of_breath"}]},
        {"vitals": {"temperature": 39.4}},
        {"comments": "I have chest pain when I lie down"},
    ],
)
def test_urgent_check_in_tells_patient_to_get_help_and_notifies_doctor(monitored, as_user, change):
    result = ok(as_user("patient").post("/check-ins", json=check_in(**change)), 201)
    assert "112" in result["urgent_guidance"]
    alerts = ok(as_user("doctor").get("/alerts"))
    assert alerts["total"] == 1 and alerts["items"][0]["severity"] == "urgent"
    assert ok(as_user("doctor").get("/notifications"))["unread"] == 1


def test_correction_is_traceable_and_checked_again(monitored, as_user, db):
    patient = as_user("patient")
    cid = ok(patient.post("/check-ins", json=check_in()), 201)["id"]
    fixed = ok(
        patient.post(
            f"/check-ins/{cid}/corrections", json={"field": "temperature", "value": 38.6, "reason": "Typing mistake"}
        ),
        201,
    )
    assert fixed["vitals"]["temperature"] == 38.6
    assert fixed["corrections"][0]["old_value"] == "36.8" and fixed["corrections"][0]["new_value"] == "38.6"
    assert db.scalar(select(func.count()).select_from(Alert)) == 1
    bad = patient.post(f"/check-ins/{cid}/corrections", json={"field": "systolic", "value": 60, "reason": "x"})
    assert bad.status_code == 422
    outsider = as_user("patient2").post(
        f"/check-ins/{cid}/corrections", json={"field": "pain", "value": 1, "reason": "x"}
    )
    assert outsider.status_code == 404


def test_missed_check_ins_raise_one_alert(monitored, db):
    assert scan_missed_check_ins(db) == 0
    db.execute(update(Episode).values(starts_on=today() - timedelta(days=4)))
    db.commit()
    assert scan_missed_check_ins(db) == 1
    assert scan_missed_check_ins(db) == 0


# ---------- follow-up ----------
def test_nurse_follow_up_escalation_and_doctor_review(monitored, as_user, db):
    ok(as_user("patient").post("/check-ins", json=check_in(pain_level=8)), 201)
    nurse, doctor, pid = as_user("nurse"), as_user("doctor"), str(monitored.patient.id)
    alert = ok(nurse.get("/alerts?status=unresolved"))["items"][0]["id"]
    ok(
        nurse.post(
            "/alerts/contacts",
            json={
                "patient_id": pid,
                "alert_id": alert,
                "method": "phone",
                "outcome": "reached",
                "notes": "Pain at night",
            },
        ),
        201,
    )
    assert ok(nurse.get("/alerts"))["items"][0]["status"] == "acknowledged"
    task = ok(
        nurse.post(
            "/alerts/tasks", json={"patient_id": pid, "alert_id": alert, "title": "Call again", "due_on": str(today())}
        ),
        201,
    )
    ok(nurse.patch(f"/alerts/tasks/{task['id']}", json={"status": "completed"}))
    note = ok(nurse.post(f"/patients/{pid}/notes", json={"content": "Swollen", "kind": "clinical_assessment"}), 201)
    assert note["kind"] == "nursing_observation", "nurses cannot record clinical assessments"
    ok(nurse.post(f"/alerts/{alert}/escalate", json={"note": "Please review"}))
    assert nurse.post(f"/alerts/{alert}/resolve", json={"note": "done"}).status_code == 403
    assert "escalated" in ok(doctor.get("/notifications"))["items"][0]["title"]
    ok(doctor.post(f"/patients/{pid}/notes", json={"content": "Reviewed", "kind": "clinical_assessment"}), 201)
    blocked = doctor.post(f"/care-plans/episodes/{monitored.episode_id}/close", json={"outcome": "Recovered"})
    assert blocked.status_code == 409
    ok(doctor.post(f"/alerts/{alert}/resolve", json={"note": "Reviewed by phone"}))
    closed = ok(doctor.post(f"/care-plans/episodes/{monitored.episode_id}/close", json={"outcome": "Recovered"}))
    assert closed["status"] == "completed"
    patient = as_user("patient")
    assert ok(patient.get("/notifications"))["items"][0]["title"] == "Monitoring completed"
    assert patient.post("/check-ins", json=check_in()).status_code == 409
    assert ok(patient.get(f"/check-ins?patient_id={pid}"))["total"] == 1, "history stays available"
    actions = set(db.scalars(select(AuditLog.action)))
    assert {"escalate", "resolve", "close", "view_record", "create"} - {"view_record"} <= actions


def test_dashboards(monitored, as_user):
    ok(as_user("patient").post("/check-ins", json=check_in(pain_level=8)), 201)
    for role in ("doctor", "nurse"):
        data = ok(as_user(role).get(f"/{role}s/dashboard"))
        assert data["counts"]["needs_review"] == 1 and data["counts"]["check_ins_today"] == 1
        assert data["review_queue"][0]["severity"] == "warning" and data["activity"][-1]["count"] == 1


def test_assistance_request(monitored, as_user, db):
    patient = as_user("patient")
    ok(patient.post("/patients/me/assistance"), 201)
    ok(patient.post("/patients/me/assistance"), 201)
    assert db.scalar(select(func.count()).select_from(Alert)) == 1


# ---------- appointments ----------
def test_appointments(monitored, as_user):
    doctor = as_user("doctor")
    start = now() + timedelta(days=2)
    body = {
        "patient_id": str(monitored.patient.id),
        "starts_at": start.isoformat(),
        "kind": "video",
        "reason": "Wound check",
    }
    created = ok(doctor.post("/appointments", json=body), 201)
    clash = body | {"starts_at": (start + timedelta(minutes=10)).isoformat()}
    assert doctor.post("/appointments", json=clash).status_code == 409
    past = body | {"starts_at": (now() - timedelta(days=1)).isoformat()}
    assert doctor.post("/appointments", json=past).status_code == 422
    assert ok(as_user("patient").get("/appointments?upcoming=true"))["total"] == 1
    ok(doctor.patch(f"/appointments/{created['id']}", json={"status": "cancelled"}))
    assert doctor.patch(f"/appointments/{created['id']}", json={"status": "completed"}).status_code == 409


# ---------- messages and AI ----------
def test_message_is_sorted_and_routed(monitored, as_user):
    body = {
        "patient_id": str(monitored.patient.id),
        "body": "I am experiencing more pain today and have difficulty walking.",
    }
    sent = ok(as_user("patient").post("/messages", json=body), 201)
    assert sent["urgent_guidance"] is None and "analysis" not in sent
    nurse = as_user("nurse")
    assert ok(nurse.get("/messages/threads"))["items"][0]["unread"] == 1
    received = ok(nurse.get(f"/messages?patient_id={monitored.patient.id}"))["items"][0]
    assert received["analysis"]["category"] == "symptom" and received["analysis"]["analyzed_by"] == "demo"
    assert ok(nurse.get("/messages/threads"))["items"][0]["unread"] == 0


def test_urgent_message_gives_guidance_and_raises_alert(monitored, as_user):
    sent = ok(
        as_user("patient").post(
            "/messages", json={"patient_id": str(monitored.patient.id), "body": "I have chest pain and I feel unwell"}
        ),
        201,
    )
    assert "112" in sent["urgent_guidance"]
    assert ok(as_user("nurse").get("/alerts"))["items"][0]["source"] == "message"


class FakeAI:
    name, model = "fake", "fake-1"

    def __init__(self, reply=None):
        self.reply, self.seen = reply, []

    def summarize(self, facts):
        self.seen.append(facts)
        if self.reply is None:
            raise providers.AIUnavailable("down")
        return providers.SummaryResult(summary=self.reply)

    def analyze_message(self, text):
        self.seen.append(text)
        return providers.MessageResult(concern="Pain", category="symptom", summary="Patient reports pain.")


def use(monkeypatch, fake):
    monkeypatch.setattr(ai.providers, "get_provider", lambda: fake)
    return fake


def test_external_ai_needs_consent(monitored, as_user, db, monkeypatch):
    fake = use(monkeypatch, FakeAI("The patient described their recovery as getting better."))
    patient = as_user("patient")
    ok(patient.post("/check-ins", json=check_in()), 201)
    assert fake.seen == [] and db.scalar(select(AISummary.provider)) == "demo"
    ok(patient.put("/patients/me/consent", json={"ai_analysis": True}))
    ok(patient.post("/check-ins", json=check_in(comments="My name is Patient Person")), 201)
    assert len(fake.seen) == 1
    sent = str(fake.seen[0])
    assert "Person" not in sent and monitored.patient.record_number not in sent
    ok(patient.post("/messages", json={"patient_id": str(monitored.patient.id), "body": "More pain"}), 201)
    assert len(fake.seen) == 1, "free text is not shared unless AI_SEND_FREE_TEXT is on"


@pytest.mark.parametrize("reply", [None, "The patient likely has an infection and is getting worse."])
def test_ai_failure_or_unsafe_text_falls_back(monitored, as_user, db, monkeypatch, reply):
    patient = as_user("patient")
    ok(patient.put("/patients/me/consent", json={"ai_analysis": True}))
    use(monkeypatch, FakeAI(reply))
    ok(patient.post("/check-ins", json=check_in(pain_level=8)), 201)
    summary = db.scalar(select(AISummary))
    assert summary.provider == "demo" and summary.note
    assert db.scalar(select(func.count()).select_from(Alert)) == 1, "alerts never depend on the AI"


def test_settings_change_applies_to_new_check_ins(monitored, as_user, db):
    admin = as_user("admin")
    levels = ok(admin.get("/admin/settings"))["symptom_severity"]
    ok(admin.put("/admin/settings/symptom_severity", json={"value": levels | {"nausea": "warning"}}))
    unsafe = levels | {"shortness_of_breath": "info"}
    assert admin.put("/admin/settings/symptom_severity", json={"value": unsafe}).status_code == 422
    ok(as_user("patient").post("/check-ins", json=check_in(symptoms=[{"code": "nausea"}])), 201)
    assert db.scalar(select(func.count()).select_from(Alert)) == 1
