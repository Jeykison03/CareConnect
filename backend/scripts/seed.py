"""Fill the database with SYNTHETIC demo data. No real people are described.

    python -m scripts.seed                      # built-in fictional patients
    python -m scripts.seed --synthea DIR        # patients and admissions from a Synthea CSV export
    python -m scripts.seed --reset              # delete existing synthetic data first

Synthea has no daily home-monitoring data, so check-ins are always simulated here. They run through
the application's own rules engine, so every alert is one the real system would raise.
"""

import argparse
import csv
import random
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select, text

from app.core.clock import now, start_of_day, today
from app.core.config import get_settings
from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.models import (
    Adherence,
    Admission,
    AISummary,
    Alert,
    AlertSource,
    AlertStatus,
    Appointment,
    AppointmentKind,
    AuditLog,
    Base,
    CarePlan,
    CareTeamMember,
    CheckIn,
    ClinicalNote,
    Condition,
    ConsentKind,
    ConsentRecord,
    ContactAttempt,
    ContactMethod,
    ContactOutcome,
    Department,
    DischargeRecord,
    Doctor,
    Episode,
    EpisodeStatus,
    FollowUpTask,
    Hospital,
    Medication,
    Message,
    Metric,
    MonitoringRule,
    NoteKind,
    Notification,
    Nurse,
    Patient,
    Role,
    Severity,
    Sex,
    Symptom,
    SymptomCode,
    User,
    VitalSign,
)
from app.services import accounts, ai, rules, settings_store
from app.services.monitoring import scan_missed_check_ins

DOMAIN = "careconnect.test"  # .test can never be a real address
FIRST = {
    Sex.FEMALE: [
        "Aoife",
        "Niamh",
        "Ciara",
        "Maeve",
        "Orla",
        "Grace",
        "Hannah",
        "Priya",
        "Amara",
        "Sofia",
        "Lena",
        "Zofia",
        "Fatima",
        "Ingrid",
        "Clara",
        "Ruth",
    ],
    Sex.MALE: [
        "Cian",
        "Declan",
        "Eoin",
        "Fergal",
        "Ronan",
        "Liam",
        "Tomas",
        "Arjun",
        "Kofi",
        "Mateo",
        "Jonas",
        "Piotr",
        "Omar",
        "Henrik",
        "Victor",
        "Samuel",
    ],
}
LAST = [
    "Ashdown",
    "Brannock",
    "Calloway",
    "Dunmore",
    "Everhart",
    "Fairley",
    "Garrick",
    "Ivers",
    "Jarrow",
    "Kilbane",
    "Larkspur",
    "Merrin",
    "Northcote",
    "Oakhurst",
    "Penhale",
    "Quillan",
    "Rosdale",
    "Stanmore",
    "Thornbury",
    "Underhay",
    "Verran",
    "Westcombe",
    "Yarwood",
]
HOSPITALS = [
    ("Harbourview General Hospital (demo)", "Dublin", ["Orthopaedics", "General Surgery", "Cardiology"]),
    ("Lakeside University Hospital (demo)", "Cork", ["Orthopaedics", "Respiratory Medicine", "General Surgery"]),
    ("Northfield Community Hospital (demo)", "Galway", ["General Surgery", "Cardiology"]),
]
CASES = {
    "Orthopaedics": [
        ("Planned knee replacement", "Recovery after total knee replacement"),
        ("Planned hip replacement", "Recovery after total hip replacement"),
        ("Wrist fracture after a fall", "Recovery after wrist fracture repair"),
    ],
    "General Surgery": [
        ("Acute appendicitis", "Recovery after keyhole appendix removal"),
        ("Planned gallbladder removal", "Recovery after keyhole gallbladder removal"),
        ("Planned hernia repair", "Recovery after hernia repair"),
    ],
    "Cardiology": [
        ("Planned pacemaker implant", "Recovery after pacemaker implant"),
        ("Irregular heartbeat for assessment", "Recovery after cardiac assessment"),
    ],
    "Respiratory Medicine": [("Chest infection", "Recovery after a chest infection")],
}
SCENARIOS = {  # share of generated patients
    "normal": 30,
    "increasing_pain": 11,
    "temperature_change": 9,
    "missing": 9,
    "missed_medication": 9,
    "swelling": 10,
    "follow_up": 8,
    "completed": 14,
}
COMMENTS = {
    "normal": ["Slept well and walked to the shop.", "Feeling a bit stronger today.", "Managed the stairs."],
    "increasing_pain": ["The pain is worse in the evening.", "Harder to walk today.", "Painkillers wear off quickly."],
    "temperature_change": ["Felt hot during the night.", "A bit shivery this morning."],
    "missed_medication": ["Forgot my morning tablet.", "Ran out and need to collect more."],
    "swelling": ["More swelling around the joint today.", "The area looks puffy."],
    "follow_up": ["I would like someone to call me.", "Not sure if this is expected."],
}


def pick(rng: random.Random, scenario: str) -> str | None:
    options = COMMENTS.get(scenario, COMMENTS["normal"])
    return rng.choice(options) if rng.random() < 0.45 else None


def simulate_day(rng: random.Random, scenario: str, day: int, last_day: int) -> dict | None:
    """One day of patient-reported data. Problems appear in the last few days of a scenario."""
    late = max(0, day - (last_day - 4))  # 0 until four days before the end, then 1, 2, 3, 4
    if scenario == "missing" and late:
        return None
    if day < last_day and rng.random() < 0.06:
        return None
    base_pain = max(1.0, 6 - day * 0.45)
    data = {
        "pain": base_pain + rng.uniform(-0.6, 0.6),
        "temperature": rng.gauss(36.7, 0.15),
        "systolic": rng.gauss(124, 5),
        "diastolic": rng.gauss(78, 4),
        "heart_rate": rng.gauss(74, 4),
        "oxygen": rng.gauss(97.3, 0.6),
        "symptoms": [],
        "adherence": Adherence.TAKEN,
        "contact": False,
        "condition": Condition.BETTER if rng.random() < 0.7 else Condition.SAME,
    }
    if scenario == "increasing_pain" and late:
        data["pain"] = max(2.0, base_pain) + late * 1.4
        data["temperature"] += late * 0.15
        data["condition"] = Condition.SAME if late < 3 else Condition.WORSE
    elif scenario == "temperature_change" and late:
        data["temperature"] = 36.8 + late * 0.42
        data["heart_rate"] += late * 4
        data["symptoms"] = [SymptomCode.FEVER] if late >= 3 else []
        data["condition"] = Condition.SAME
    elif scenario == "missed_medication" and late:
        data["adherence"] = Adherence.MISSED if late >= 3 else Adherence.PARTIAL
    elif scenario == "swelling" and late >= 2:
        data["symptoms"] = [SymptomCode.SWELLING]
        data["pain"] += 1
        data["condition"] = Condition.SAME
    elif scenario == "follow_up" and late >= 3:
        data["contact"], data["condition"] = True, Condition.WORSE if late == 4 else Condition.SAME
        data["symptoms"] = [SymptomCode.DIZZINESS]
    data["pain"] = round(min(10, max(0, data["pain"])))
    data["temperature"] = round(data["temperature"], 1)
    return data


class Seeder:
    def __init__(self, db, rng: random.Random):
        self.db, self.rng = db, rng
        password = get_settings_demo_password()
        self.hash = hash_password(password)
        self.levels = settings_store.DEFAULTS["symptom_severity"]
        self.template = [rules.Rule(**(r | {"metric": Metric(r["metric"])})) for r in rules.RULE_TEMPLATE]
        self.staff: dict[tuple, dict[str, list[User]]] = {}
        self.serial = 0

    def user(self, address: str, name: str, role: Role) -> User:
        user = User(
            email=f"{address}@{DOMAIN}",
            full_name=name,
            role=role,
            password_hash=self.hash,
            email_verified_at=now(),
            created_at=now() - timedelta(days=90),
        )
        self.db.add(user)
        self.db.flush()
        return user

    def name(self, sex: Sex) -> str:
        return f"{self.rng.choice(FIRST[sex])} {self.rng.choice(LAST)}"

    def organisation(self) -> None:
        self.user("admin", "Alex Northcote", Role.ADMIN)
        doctor_number = nurse_number = 0
        for name, city, departments in HOSPITALS:
            hospital = Hospital(name=name, city=city, phone="+353 1 555 0100")
            self.db.add(hospital)
            self.db.flush()
            nurses = []
            for _ in range(4):
                nurse_number += 1
                nurse = self.user(
                    "nurse" if nurse_number == 1 else f"nurse{nurse_number}",
                    "Clara Merrin" if nurse_number == 1 else self.name(Sex.FEMALE),
                    Role.NURSE,
                )
                self.db.add(Nurse(user_id=nurse.id, hospital_id=hospital.id))
                nurses.append(nurse)
            for department_name in departments:
                department = Department(hospital_id=hospital.id, name=department_name)
                self.db.add(department)
                self.db.flush()
                doctors = []
                for _ in range(2):
                    doctor_number += 1
                    doctor = self.user(
                        "doctor" if doctor_number == 1 else f"doctor{doctor_number}",
                        "Dr Ronan Everhart"
                        if doctor_number == 1
                        else f"Dr {self.name(self.rng.choice([Sex.FEMALE, Sex.MALE]))}",
                        Role.DOCTOR,
                    )
                    self.db.add(
                        Doctor(
                            user_id=doctor.id,
                            hospital_id=hospital.id,
                            department_id=department.id,
                            specialty=department_name,
                            can_register_patients=doctor_number == 1,
                        )
                    )
                    doctors.append(doctor)
                self.staff[(hospital.id, department.id, department_name)] = {"doctors": doctors, "nurses": nurses}
        self.db.flush()

    def patient(self, scenario: str, source: dict | None = None, demo: bool = False) -> None:
        rng, db = self.rng, self.db
        self.serial += 1
        keys = list(self.staff)
        key = keys[0] if demo else rng.choice(keys)
        hospital_id, department_id, department = key
        doctor = self.staff[key]["doctors"][0] if demo else rng.choice(self.staff[key]["doctors"])
        nurse = self.staff[key]["nurses"][0] if demo else rng.choice(self.staff[key]["nurses"])
        sex = source["sex"] if source else Sex.FEMALE if demo else rng.choice([Sex.FEMALE, Sex.MALE])
        name = source["name"] if source else "Maeve Holloway" if demo else self.name(sex)
        born = source["born"] if source else today() - timedelta(days=rng.randint(26 * 365, 84 * 365))
        reason, diagnosis = rng.choice(CASES[department])
        if source and source["reason"]:
            reason, diagnosis = source["reason"], f"Recovery after hospital care for: {source['reason']}"
        if demo:
            reason, diagnosis = CASES["Orthopaedics"][0]

        completed, length = scenario == "completed", 14
        last_day = 14 if completed else 10 if demo else rng.randint(5, 13)
        discharged = today() - timedelta(days=last_day + (rng.randint(3, 30) if completed else 0))
        if demo:
            discharged = today() - timedelta(days=10)  # yesterday was the last check-in, today's is still to do
        admitted = discharged - timedelta(days=rng.randint(1, 7))
        created = start_of_day(discharged) + timedelta(hours=11)

        user = self.user("patient" if demo else f"patient{self.serial:03d}", name, Role.PATIENT)
        patient = Patient(
            user_id=user.id,
            hospital_id=hospital_id,
            sex=sex,
            date_of_birth=born,
            is_synthetic=True,
            record_number=accounts.new_record_number(db),
            phone=f"+353 1 555 {self.serial % 10000:04d}",
            emergency_contact_name=self.name(rng.choice([Sex.FEMALE, Sex.MALE])),
            emergency_contact_phone="+353 1 555 0199",
            created_at=created,
        )
        db.add(patient)
        db.flush()
        db.add_all(CareTeamMember(patient_id=patient.id, user_id=s.id, created_at=created) for s in (doctor, nurse))
        db.add_all(
            ConsentRecord(
                patient_id=patient.id,
                kind=kind,
                granted=kind is ConsentKind.DATA_PROCESSING or rng.random() < 0.7,
                notice_version="2026-12",
                created_at=created,
            )
            for kind in ConsentKind
        )
        admission = Admission(
            patient_id=patient.id,
            hospital_id=hospital_id,
            department_id=department_id,
            admitted_on=admitted,
            discharged_on=discharged,
            reason=reason,
        )
        db.add(admission)
        db.flush()
        record = DischargeRecord(
            patient_id=patient.id,
            admission_id=admission.id,
            doctor_id=doctor.id,
            nurse_id=nurse.id,
            diagnosis=diagnosis,
            created_at=created,
            follow_up_on=discharged + timedelta(days=length),
            instructions="Rest for the first days and increase activity gradually. Keep any wound clean and dry.",
            medication_instructions="Take each medicine at the times shown in your schedule.",
            recommendations="Drink enough water and take short walks several times a day.",
            monitoring_requirements="Daily check-in with pain, temperature, blood pressure and heart rate.",
        )
        db.add(record)
        db.flush()
        episode = Episode(
            patient_id=patient.id,
            discharge_id=record.id,
            starts_on=discharged,
            created_at=created,
            ends_on=discharged + timedelta(days=length - 1),
        )
        db.add(episode)
        db.flush()
        plan = CarePlan(
            patient_id=patient.id,
            episode_id=episode.id,
            author_id=doctor.id,
            created_at=created,
            title=diagnosis[:150],
            goals=["Walk a little further each day", "Keep pain at a manageable level", "Take every dose on time"],
            instructions="Complete one check-in every day. Raise the area when resting. "
            "Contact your care team if something changes.",
        )
        db.add(plan)
        db.flush()
        db.add_all(MonitoringRule(care_plan_id=plan.id, **r) for r in rules.RULE_TEMPLATE)
        db.add_all(
            Medication(
                patient_id=patient.id,
                episode_id=episode.id,
                prescriber_id=doctor.id,
                starts_on=discharged,
                created_at=created,
                name=n,
                dosage=d,
                times=t,
                instructions=i,
            )
            for n, d, t, i in [
                ("Demo pain relief A", "1 tablet", ["08:00", "14:00", "20:00"], "Take with food."),
                ("Demo medicine B", "1 capsule", ["09:00"], "Take in the morning."),
            ]
        )
        db.flush()
        self.check_ins(patient, user, episode, scenario, 9 if demo else last_day, doctor, nurse, discharged)
        self.extras(patient, user, doctor, nurse, scenario, demo)
        if completed:
            closed = start_of_day(min(episode.ends_on + timedelta(days=2), today() - timedelta(days=1))) + timedelta(
                hours=15
            )
            episode.status, episode.closed_at, episode.closed_by = EpisodeStatus.COMPLETED, closed, doctor.id
            episode.outcome = "Recovery goals met. No further home monitoring needed. Routine follow-up arranged."
            db.add(
                Notification(
                    user_id=user.id,
                    title="Monitoring completed",
                    link="/recovery",
                    created_at=closed,
                    body="Your doctor has completed your recovery monitoring.",
                )
            )
        db.flush()

    def check_ins(self, patient, user, episode, scenario, last_day, doctor, nurse, discharged) -> None:
        rng, db = self.rng, self.db
        history: dict[Metric, list[float]] = defaultdict(list)
        latest_id = None
        for day in range(1, last_day + 1):
            data = simulate_day(rng, scenario, day, last_day)
            if data is None:
                continue
            moment = start_of_day(discharged + timedelta(days=day)) + timedelta(
                hours=rng.randint(7, 11), minutes=rng.randint(0, 59)
            )
            moment = min(moment, now() - timedelta(minutes=rng.randint(5, 90)))
            values = {
                Metric.TEMPERATURE: data["temperature"],
                Metric.SYSTOLIC: round(data["systolic"]),
                Metric.DIASTOLIC: round(data["diastolic"]),
                Metric.HEART_RATE: round(data["heart_rate"]),
                Metric.OXYGEN: min(100, round(data["oxygen"])),
            }
            symptoms = data["symptoms"]
            findings = rules.evaluate(
                rules=self.template,
                values=values | {Metric.PAIN: float(data["pain"])},
                history=history,
                symptoms=[s.value for s in symptoms],
                condition=data["condition"],
                adherence=data["adherence"],
                contact_requested=data["contact"],
                symptom_severity=self.levels,
            )
            check_in = CheckIn(
                patient_id=patient.id,
                episode_id=episode.id,
                submitted_at=moment,
                created_at=moment,
                condition=data["condition"],
                pain_level=data["pain"],
                adherence=data["adherence"],
                comments=pick(rng, scenario if day > last_day - 4 else "normal"),
                contact_requested=data["contact"],
                findings=[f.as_dict() for f in findings],
                vitals=[
                    VitalSign(patient_id=patient.id, metric=m, value=v, recorded_at=moment) for m, v in values.items()
                ],
                symptoms=[Symptom(patient_id=patient.id, code=s) for s in symptoms],
            )
            db.add(check_in)
            db.flush()
            latest_id = check_in.id
            for metric, value in (values | {Metric.PAIN: float(data["pain"])}).items():
                history[metric].append(float(value))
            self.alert(patient, user, check_in, findings, moment, last_day - day, scenario, doctor, nurse)
        if latest_id:
            facts = ai.build_facts(db, patient.id)
            db.add(
                AISummary(
                    patient_id=patient.id,
                    check_in_id=latest_id,
                    provider=ai.providers.LOCAL.name,
                    model=ai.providers.LOCAL.model,
                    content=ai.providers.LOCAL.summarize(facts).summary,
                    created_at=check_in.submitted_at + timedelta(seconds=4),
                )
            )

    def alert(self, patient, user, check_in, findings, moment: datetime, age: int, scenario, doctor, nurse) -> None:
        db, rng = self.db, self.rng
        severity = rules.overall(findings)
        if severity not in (Severity.WARNING, Severity.URGENT):
            return
        urgent = severity is Severity.URGENT
        alert = Alert(
            patient_id=patient.id,
            check_in_id=check_in.id,
            source=AlertSource.CHECK_IN,
            severity=severity,
            title="Urgent check-in" if urgent else "Check-in needs review",
            created_at=moment,
            findings=[f.as_dict() for f in findings if f.severity is not Severity.INFO],
        )
        later = min(moment + timedelta(hours=rng.randint(1, 5)), now() - timedelta(minutes=2))
        if age >= 1 or scenario == "completed":
            alert.status, alert.resolved_by, alert.resolved_at = AlertStatus.RESOLVED, nurse.id, later
            alert.acknowledged_by, alert.acknowledged_at = nurse.id, later
            alert.resolution_note = "Called the patient. Advised to continue daily check-ins. Will review tomorrow."
        elif scenario == "follow_up":
            alert.status, alert.escalated_by, alert.escalated_at = AlertStatus.ESCALATED, nurse.id, later
            alert.acknowledged_by, alert.acknowledged_at = nurse.id, later
            alert.escalation_note = "Patient feels worse and asked for a call. Please review."
        db.add(alert)
        db.flush()
        if alert.status is AlertStatus.OPEN:
            for staff in (nurse, doctor) if urgent else (nurse,):
                db.add(
                    Notification(
                        user_id=staff.id,
                        title=alert.title,
                        body=f"{user.full_name} needs a review.",
                        link=f"/patients/{patient.id}?tab=alerts",
                        severity=severity.value,
                        created_at=moment,
                    )
                )
        else:
            db.add(
                ContactAttempt(
                    patient_id=patient.id,
                    alert_id=alert.id,
                    staff_id=nurse.id,
                    method=ContactMethod.PHONE,
                    outcome=ContactOutcome.REACHED,
                    notes="Discussed the latest check-in.",
                    created_at=later,
                )
            )
        if alert.status is AlertStatus.ESCALATED:
            db.add(
                Notification(
                    user_id=doctor.id,
                    title="Case escalated to you",
                    severity=severity.value,
                    created_at=later,
                    body=f"{user.full_name} was escalated by {nurse.full_name}.",
                    link=f"/patients/{patient.id}?tab=alerts",
                )
            )
            db.add(
                FollowUpTask(
                    patient_id=patient.id,
                    alert_id=alert.id,
                    title="Call patient after doctor review",
                    assignee_id=nurse.id,
                    created_by=nurse.id,
                    due_on=today() + timedelta(days=1),
                )
            )

    def extras(self, patient, user, doctor, nurse, scenario, demo) -> None:
        db, rng = self.db, self.rng
        if demo or rng.random() < 0.35:
            body = (
                "I am experiencing more pain today and have difficulty walking."
                if demo
                else rng.choice(
                    [
                        "Is it normal to feel tired in the afternoon?",
                        "Can I move my appointment to another day?",
                        "The tablets make me feel a little sick.",
                        "The swelling went down, thank you for the call.",
                    ]
                )
            )
            moment = now() - timedelta(hours=rng.randint(2, 60), minutes=rng.randint(0, 59))
            message = Message(patient_id=patient.id, sender_id=user.id, body=body, created_at=moment)
            ai.analyze_message(db, message, patient)
            db.add(message)
            if demo:
                db.add(
                    Message(
                        patient_id=patient.id,
                        sender_id=nurse.id,
                        created_at=moment + timedelta(minutes=35),
                        body="Thank you for telling us, Maeve. I will look at your check-ins and call you.",
                    )
                )
                message.read_at = moment + timedelta(minutes=30)
        if scenario != "completed" and (demo or rng.random() < 0.6):
            slot = start_of_day(today() + timedelta(days=rng.randint(1, 12))) + timedelta(
                hours=rng.randint(9, 16), minutes=rng.choice([0, 30])
            )
            db.add(
                Appointment(
                    patient_id=patient.id,
                    clinician_id=doctor.id,
                    starts_at=slot,
                    kind=rng.choice(list(AppointmentKind)),
                    location="Outpatient clinic, room 4",
                    reason="Follow-up after discharge",
                )
            )
        db.add(
            ClinicalNote(
                patient_id=patient.id,
                author_id=nurse.id,
                kind=NoteKind.NURSING_OBSERVATION,
                content="First call after discharge. Patient understands the plan and how to check in.",
                created_at=now() - timedelta(days=4),
            )
        )
        if demo:
            db.add(
                FollowUpTask(
                    patient_id=patient.id,
                    title="Call about increasing pain",
                    assignee_id=nurse.id,
                    created_by=nurse.id,
                    due_on=today(),
                )
            )


def get_settings_demo_password() -> str:
    import os

    password = os.environ.get("DEMO_PASSWORD", "")
    if len(password) < 10:
        sys.exit("Set DEMO_PASSWORD (at least 10 characters) in .env first.")
    return password


def read_synthea(folder: Path, limit: int) -> list[dict]:
    """Living adults with their most recent inpatient stay, if any."""

    def rows(name: str):
        with open(folder / name, encoding="utf-8", newline="") as handle:
            yield from csv.DictReader(handle)

    stays: dict[str, tuple[str, str]] = {}
    for row in rows("encounters.csv"):
        reason = row.get("REASONDESCRIPTION") or ""
        if row["ENCOUNTERCLASS"] == "inpatient" and reason and row["START"] > stays.get(row["PATIENT"], ("", ""))[0]:
            stays[row["PATIENT"]] = (row["START"], reason)
    people = []
    for row in rows("patients.csv"):
        born = date.fromisoformat(row["BIRTHDATE"])
        if row.get("DEATHDATE") or born > today() - timedelta(days=18 * 365):
            continue
        clean = "".join(c for c in f"{row['FIRST']} {row['LAST']}" if not c.isdigit())
        people.append(
            {
                "name": clean,
                "born": born,
                "sex": Sex.FEMALE if row["GENDER"] == "F" else Sex.MALE,
                "reason": stays.get(row["Id"], ("", ""))[1].removesuffix(" (disorder)"),
            }
        )
    return sorted(people, key=lambda p: not p["reason"])[:limit]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--patients", type=int, default=150)
    parser.add_argument("--synthea", type=Path)
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    if get_settings().app_env == "production":
        sys.exit("Refusing to add demo data to a production environment.")
    if not 1 <= args.patients <= 500:
        sys.exit("--patients must be between 1 and 500.")
    get_settings_demo_password()
    with SessionLocal() as db:
        real = db.scalar(select(func.count()).select_from(Patient).where(Patient.is_synthetic.is_(False)))
        if db.scalar(select(User.id).limit(1)):
            if not args.reset:
                sys.exit("The database already has accounts. Use --reset to replace the synthetic data.")
            if real:
                sys.exit(f"Refusing to reset: {real} patient(s) are not marked as synthetic.")
            db.commit()
            with engine.begin() as connection:
                connection.execute(text(f"TRUNCATE {', '.join(Base.metadata.tables)} CASCADE"))
        rng = random.Random(args.seed)
        people = read_synthea(args.synthea, args.patients - 1) if args.synthea else []
        seeder = Seeder(db, rng)
        seeder.organisation()
        seeder.patient("increasing_pain", demo=True)
        names, weights = zip(*SCENARIOS.items(), strict=True)
        chosen = [*names, *rng.choices(names, weights, k=max(0, args.patients - 1 - len(names)))][: args.patients - 1]
        for index, scenario in enumerate(chosen):
            seeder.patient(scenario, people[index] if index < len(people) else None)
        db.add(AuditLog(action="seed_synthetic_data", resource="database"))
        db.commit()
        missed = scan_missed_check_ins(db)
        counts = {
            m.__tablename__: db.scalar(select(func.count()).select_from(m))
            for m in (Patient, CheckIn, VitalSign, Alert, AISummary)
        }
    print(f"Synthetic data ready ({len(people)} patients from Synthea). {counts}, missed check-in alerts: {missed}")
    print("Demo accounts: admin, doctor, nurse and patient @careconnect.test. The password is DEMO_PASSWORD in .env.")


if __name__ == "__main__":
    main()
