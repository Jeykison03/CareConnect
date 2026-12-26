"""Admissions, discharge, care plans and medication. Only doctors may change these."""

import re
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from app.core.clock import now, today
from app.core.deps import DB, DoctorUser, RecordUser, authorize_patient, visible_patient_ids
from app.core.errors import AppError, conflict, not_found
from app.models import (
    Admission,
    CarePlan,
    Department,
    DischargeRecord,
    Episode,
    EpisodeStatus,
    Medication,
    Metric,
    MonitoringRule,
    Role,
    User,
)
from app.schemas import Input, LongText, OptionalText, Short
from app.services import accounts, audit, monitoring, notify, rules, settings_store, views

admissions = APIRouter(prefix="/admissions", tags=["Admissions"])
discharge = APIRouter(prefix="/discharge", tags=["Discharge"])
care_plans = APIRouter(prefix="/care-plans", tags=["Care plans"])
medications = APIRouter(prefix="/medications", tags=["Medications"])


class AdmissionIn(Input):
    patient_id: UUID
    department_id: UUID | None = None
    admitted_on: date
    reason: LongText

    @field_validator("admitted_on")
    @classmethod
    def not_future(cls, value: date) -> date:
        if value > today():
            raise ValueError("The admission date cannot be in the future.")
        return value


class RuleIn(Input):
    metric: Metric
    required: bool = True
    low: float | None = None
    high: float | None = None
    critical_low: float | None = None
    critical_high: float | None = None
    trend_change: float | None = Field(None, gt=0)

    @model_validator(mode="after")
    def in_order(self):
        floor, ceiling = rules.PLAUSIBLE[self.metric]
        limits = [v for v in (self.critical_low, self.low, self.high, self.critical_high) if v is not None]
        if limits != sorted(limits) or len(set(limits)) != len(limits):
            raise ValueError("Limits must increase: urgent low, low, high, urgent high.")
        if any(not floor <= v <= ceiling for v in limits):
            raise ValueError(f"Limits must be between {floor} and {ceiling}.")
        return self


class PlanIn(Input):
    title: Short
    goals: list[Short] = Field(default_factory=list, max_length=8)
    instructions: LongText
    rules: list[RuleIn] = Field(min_length=1, max_length=6)

    @field_validator("rules")
    @classmethod
    def one_rule_per_metric(cls, value: list[RuleIn]) -> list[RuleIn]:
        if len({r.metric for r in value}) != len(value):
            raise ValueError("Each measurement can only appear once.")
        return value


class PlanVersionIn(PlanIn):
    episode_id: UUID
    change_reason: LongText


class MedicationBase(Input):
    name: Short
    dosage: Short
    times: list[str] = Field(min_length=1, max_length=8)
    instructions: OptionalText = None
    ends_on: date | None = None

    @field_validator("times")
    @classmethod
    def clock_times(cls, value: list[str]) -> list[str]:
        if any(not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in value):
            raise ValueError("Use times such as 08:00.")
        return sorted(set(value))


class MedicationIn(MedicationBase):
    patient_id: UUID


class StopIn(Input):
    reason: LongText


class DischargeIn(Input):
    admission_id: UUID
    discharged_on: date
    diagnosis: LongText
    instructions: LongText
    medication_instructions: OptionalText = None
    recommendations: OptionalText = None
    monitoring_requirements: OptionalText = None
    follow_up_on: date | None = None
    nurse_id: UUID | None = None
    monitoring_days: int | None = Field(None, ge=1, le=180)
    care_plan: PlanIn
    medications: list[MedicationBase] = Field(default_factory=list, max_length=20)


class CloseIn(Input):
    outcome: LongText


def admission_out(a: Admission) -> dict:
    return {
        "id": a.id,
        "admitted_on": a.admitted_on,
        "discharged_on": a.discharged_on,
        "reason": a.reason,
        "department": a.department.name if a.department else None,
    }


def plan_out(plan: CarePlan) -> dict:
    return {
        "id": plan.id,
        "episode_id": plan.episode_id,
        "version": plan.version,
        "title": plan.title,
        "goals": plan.goals,
        "instructions": plan.instructions,
        "change_reason": plan.change_reason,
        "created_at": plan.created_at,
        "author": views.person(plan.author),
        "rules": [
            {
                "metric": r.metric,
                "required": r.required,
                "low": r.low,
                "high": r.high,
                "critical_low": r.critical_low,
                "critical_high": r.critical_high,
                "trend_change": r.trend_change,
            }
            for r in plan.rules
        ],
    }


def medication_out(m: Medication) -> dict:
    ended = m.stopped_at is not None or (m.ends_on is not None and m.ends_on < today())
    return {
        "id": m.id,
        "name": m.name,
        "dosage": m.dosage,
        "times": m.times,
        "instructions": m.instructions,
        "starts_on": m.starts_on,
        "ends_on": m.ends_on,
        "active": not ended,
        "stop_reason": m.stop_reason,
    }


def require_active_episode(db: DB, patient_id: UUID) -> Episode:
    episode = monitoring.active_episode(db, patient_id)
    if not episode:
        raise conflict("This patient has no active monitoring episode.")
    return episode


@admissions.get("")
def list_admissions(patient_id: UUID, db: DB, user: RecordUser, request: Request):
    authorize_patient(db, user, patient_id, "view_admissions", request)
    return [
        admission_out(a)
        for a in db.scalars(
            select(Admission)
            .options(joinedload(Admission.department))
            .where(Admission.patient_id == patient_id)
            .order_by(Admission.admitted_on.desc())
        )
    ]


@admissions.post("", status_code=201)
def create_admission(body: AdmissionIn, db: DB, user: DoctorUser, request: Request):
    patient = authorize_patient(db, user, body.patient_id, "create_admission", request)
    if body.department_id:
        department = db.get(Department, body.department_id)
        if not department or department.hospital_id != patient.hospital_id:
            raise AppError(400, "wrong_department", "Choose a department of the patient's hospital.")
    if db.scalar(
        select(Admission.id).where(Admission.patient_id == patient.id, Admission.discharged_on.is_(None)).limit(1)
    ):
        raise conflict("This patient already has an open admission.")
    admission = Admission(hospital_id=patient.hospital_id, **body.model_dump())
    db.add(admission)
    db.flush()
    audit.record(db, user, "create", "admission", admission.id, patient.id, request=request)
    db.commit()
    return admission_out(admission)


@discharge.get("")
def list_discharges(patient_id: UUID, db: DB, user: RecordUser, request: Request):
    authorize_patient(db, user, patient_id, "view_discharge", request)
    records = db.scalars(
        select(DischargeRecord)
        .options(
            joinedload(DischargeRecord.admission).joinedload(Admission.department),
            joinedload(DischargeRecord.doctor),
            joinedload(DischargeRecord.nurse),
        )
        .where(DischargeRecord.patient_id == patient_id)
        .order_by(DischargeRecord.created_at.desc())
    )
    return [
        {
            "id": r.id,
            "admission": admission_out(r.admission),
            "diagnosis": r.diagnosis,
            "instructions": r.instructions,
            "medication_instructions": r.medication_instructions,
            "recommendations": r.recommendations,
            "monitoring_requirements": r.monitoring_requirements,
            "follow_up_on": r.follow_up_on,
            "doctor": views.person(r.doctor),
            "nurse": views.person(r.nurse),
            "created_at": r.created_at,
        }
        for r in records
    ]


def add_plan(db: DB, episode: Episode, body: PlanIn, author: User, version: int, reason: str | None) -> CarePlan:
    plan = CarePlan(
        patient_id=episode.patient_id,
        episode_id=episode.id,
        version=version,
        title=body.title,
        goals=list(body.goals),
        instructions=body.instructions,
        change_reason=reason,
        author_id=author.id,
    )
    db.add(plan)
    db.flush()
    db.add_all(MonitoringRule(care_plan_id=plan.id, **r.model_dump()) for r in body.rules)
    return plan


@discharge.post("", status_code=201)
def create_discharge(body: DischargeIn, db: DB, user: DoctorUser, request: Request):
    """Records the discharge and starts monitoring, all or nothing."""
    admission = db.scalar(
        select(Admission).where(
            Admission.id == body.admission_id, Admission.patient_id.in_(visible_patient_ids(db, user))
        )
    )
    if not admission:
        raise not_found("Admission")
    patient = authorize_patient(db, user, admission.patient_id, "create_discharge", request)
    if db.scalar(select(DischargeRecord.id).where(DischargeRecord.admission_id == admission.id)):
        raise conflict("This admission already has a discharge record.")
    if monitoring.active_episode(db, patient.id):
        raise conflict("Close the current monitoring episode before starting another.")
    if not admission.admitted_on <= body.discharged_on <= today():
        raise AppError(422, "invalid_date", "The discharge date must fall between admission and today.")
    if body.follow_up_on and body.follow_up_on < body.discharged_on:
        raise AppError(422, "invalid_date", "The follow-up date must be after discharge.")
    if body.nurse_id and body.nurse_id not in {m.id for m in notify.team(db, patient.id, Role.NURSE)}:
        nurse = db.get(User, body.nurse_id)
        if not nurse or nurse.role is not Role.NURSE:
            raise AppError(400, "invalid_staff", "Choose an active nurse.")
        accounts.assign(db, patient, nurse, user.id)
        audit.record(db, user, "assign", "care_team", nurse.id, patient.id, request=request)
    admission.discharged_on = body.discharged_on
    record = DischargeRecord(
        patient_id=patient.id,
        doctor_id=user.id,
        **body.model_dump(
            include={
                "admission_id",
                "diagnosis",
                "instructions",
                "medication_instructions",
                "recommendations",
                "monitoring_requirements",
                "follow_up_on",
                "nurse_id",
            }
        ),
    )
    db.add(record)
    db.flush()
    days = body.monitoring_days or settings_store.get_all(db)["monitoring_days_default"]
    episode = Episode(
        patient_id=patient.id,
        discharge_id=record.id,
        starts_on=body.discharged_on,
        ends_on=date.fromordinal(body.discharged_on.toordinal() + days - 1),
    )
    db.add(episode)
    db.flush()
    add_plan(db, episode, body.care_plan, user, 1, None)
    db.add_all(
        Medication(
            patient_id=patient.id,
            episode_id=episode.id,
            prescriber_id=user.id,
            starts_on=body.discharged_on,
            **m.model_dump(),
        )
        for m in body.medications
    )
    notify.send(
        db,
        [patient.user_id],
        "Your recovery plan is ready",
        "Your doctor has shared your discharge information and recovery plan.",
        "/recovery",
    )
    audit.record(db, user, "create", "discharge_record", record.id, patient.id, request=request)
    db.commit()
    return {"id": record.id, "episode": views.episode_out(episode)}


@care_plans.get("/rule-template")
def rule_template(_: DoctorUser):
    return {
        "rules": rules.RULE_TEMPLATE,
        "notice": "Illustrative starting values. They are not clinically validated; review each one.",
    }


@care_plans.get("")
def list_plans(patient_id: UUID, db: DB, user: RecordUser, request: Request):
    """Newest first. Every earlier version stays available."""
    authorize_patient(db, user, patient_id, "view_care_plan", request)
    return [
        plan_out(p)
        for p in db.scalars(
            select(CarePlan)
            .options(selectinload(CarePlan.rules), joinedload(CarePlan.author))
            .where(CarePlan.patient_id == patient_id)
            .order_by(CarePlan.created_at.desc(), CarePlan.version.desc())
        )
    ]


@care_plans.post("", status_code=201)
def new_plan_version(body: PlanVersionIn, db: DB, user: DoctorUser, request: Request):
    episode = db.scalar(
        select(Episode)
        .where(Episode.id == body.episode_id, Episode.patient_id.in_(visible_patient_ids(db, user)))
        .with_for_update()
    )
    if not episode:
        raise not_found("Monitoring episode")
    if episode.status is not EpisodeStatus.ACTIVE:
        raise conflict("This monitoring episode is closed.")
    latest = db.scalar(select(func.max(CarePlan.version)).where(CarePlan.episode_id == episode.id)) or 0
    plan = add_plan(db, episode, body, user, latest + 1, body.change_reason)
    notify.send(
        db,
        [episode.patient.user_id],
        "Your recovery plan was updated",
        "Open your recovery plan to see what changed.",
        "/recovery",
    )
    audit.record(db, user, "create_version", "care_plan", plan.id, episode.patient_id, request=request)
    db.commit()
    db.refresh(plan)
    return plan_out(plan)


@care_plans.get("/episodes")
def list_episodes(patient_id: UUID, db: DB, user: RecordUser, request: Request):
    authorize_patient(db, user, patient_id, "view_episodes", request)
    return [
        views.episode_out(e)
        for e in db.scalars(select(Episode).where(Episode.patient_id == patient_id).order_by(Episode.created_at.desc()))
    ]


@care_plans.post("/episodes/{episode_id}/close")
def close_episode(episode_id: UUID, body: CloseIn, db: DB, user: DoctorUser, request: Request):
    episode = db.scalar(
        select(Episode)
        .where(Episode.id == episode_id, Episode.patient_id.in_(visible_patient_ids(db, user)))
        .with_for_update()
    )
    if not episode:
        raise not_found("Monitoring episode")
    if episode.status is not EpisodeStatus.ACTIVE:
        raise conflict("This monitoring episode is already closed.")
    if db.scalar(views.open_alerts().where(views.Alert.patient_id == episode.patient_id)):
        raise conflict("Resolve the open alerts before closing monitoring.")
    episode.status, episode.outcome = EpisodeStatus.COMPLETED, body.outcome
    episode.closed_at, episode.closed_by = now(), user.id
    notify.send(
        db,
        [episode.patient.user_id],
        "Monitoring completed",
        "Your doctor has completed your recovery monitoring. Your records stay available here.",
        "/recovery",
    )
    audit.record(db, user, "close", "monitoring_episode", episode.id, episode.patient_id, request=request)
    db.commit()
    return views.episode_out(episode)


@medications.get("")
def list_medications(patient_id: UUID, db: DB, user: RecordUser, request: Request):
    authorize_patient(db, user, patient_id, "view_medications", request)
    rows = db.scalars(
        select(Medication)
        .where(Medication.patient_id == patient_id)
        .order_by(Medication.starts_on.desc(), Medication.name)
    )
    return sorted((medication_out(m) for m in rows), key=lambda m: not m["active"])


@medications.post("", status_code=201)
def add_medication(body: MedicationIn, db: DB, user: DoctorUser, request: Request):
    patient = authorize_patient(db, user, body.patient_id, "add_medication", request)
    episode = require_active_episode(db, patient.id)
    if body.ends_on and body.ends_on < today():
        raise AppError(422, "invalid_date", "The end date cannot be in the past.")
    medication = Medication(episode_id=episode.id, prescriber_id=user.id, starts_on=today(), **body.model_dump())
    db.add(medication)
    db.flush()
    notify.send(
        db,
        [patient.user_id],
        "Your medication schedule changed",
        "Your doctor added a medication to your schedule.",
        "/medication",
    )
    audit.record(db, user, "create", "medication", medication.id, patient.id, request=request)
    db.commit()
    return medication_out(medication)


@medications.post("/{medication_id}/stop")
def stop_medication(medication_id: UUID, body: StopIn, db: DB, user: DoctorUser, request: Request):
    medication = db.scalar(
        select(Medication).where(
            Medication.id == medication_id, Medication.patient_id.in_(visible_patient_ids(db, user))
        )
    )
    if not medication:
        raise not_found("Medication")
    if medication.stopped_at:
        raise conflict("This medication was already stopped.")
    medication.stopped_at, medication.stop_reason = now(), body.reason
    patient_user = db.scalar(select(User.id).join(User.patient).where(User.patient.has(id=medication.patient_id)))
    notify.send(
        db,
        [patient_user],
        "Your medication schedule changed",
        "Your doctor stopped a medication on your schedule.",
        "/medication",
    )
    audit.record(db, user, "stop", "medication", medication.id, medication.patient_id, request=request)
    db.commit()
    return medication_out(medication)
