"""AI features: recovery summaries and message sorting. Alerts never depend on this package."""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.clock import now
from app.core.config import get_settings
from app.models import AISummary, CheckIn, ConsentKind, ConsentRecord, Message, MessageCategory, Patient
from app.services import trends
from app.services.ai import guard, providers
from app.services.readings import patient_readings

log = logging.getLogger("careconnect.ai")
RECENT = 7


def has_consent(db: Session, patient_id: UUID, kind: ConsentKind) -> bool:
    latest = db.scalar(
        select(ConsentRecord.granted)
        .where(ConsentRecord.patient_id == patient_id, ConsentRecord.kind == kind)
        .order_by(ConsentRecord.created_at.desc())
        .limit(1)
    )
    return bool(latest)


def build_facts(db: Session, patient_id: UUID) -> dict | None:
    """De-identified, structured facts. No names, dates, record numbers or free text."""
    rows = list(
        db.scalars(
            select(CheckIn)
            .where(CheckIn.patient_id == patient_id)
            .options(selectinload(CheckIn.vitals), selectinload(CheckIn.symptoms))
            .order_by(CheckIn.submitted_at.desc())
            .limit(RECENT)
        )
    )[::-1]
    if not rows:
        return None
    newest = rows[-1].submitted_at
    return {
        "check_ins": [
            {
                "days_ago": (newest.date() - row.submitted_at.date()).days,
                "condition": row.condition.value,
                "pain_level": row.pain_level,
                "measurements": {v.metric.value: v.value for v in row.vitals},
                "symptoms": sorted(s.code.value for s in row.symptoms),
                "medication": row.adherence.value,
            }
            for row in rows
        ],
        "trends": trends.analyze(patient_readings(db, patient_id)),
        "rule_findings": rows[-1].findings,
    }


def create_summary(db: Session, patient_id: UUID, check_in_id: UUID | None) -> AISummary | None:
    facts = build_facts(db, patient_id)
    if facts is None:
        return None
    provider, note, text = providers.get_provider(), None, None
    if provider is not providers.LOCAL and not has_consent(db, patient_id, ConsentKind.AI_ANALYSIS):
        provider, note = providers.LOCAL, "Patient has not agreed to external AI, so local templates were used."
    try:
        text = provider.summarize(facts).summary.strip()
        if provider is not providers.LOCAL and (problem := guard.problem_with_summary(text, facts)):
            log.warning("AI summary rejected: %s", problem)
            note, text = "The AI text failed a safety check, so local templates were used.", None
    except providers.AIUnavailable as error:
        log.warning("AI provider unavailable: %s", error)
        note = "The AI service was unavailable, so local templates were used."
    if text is None:
        provider = providers.LOCAL
        text = provider.summarize(facts).summary
    summary = AISummary(
        patient_id=patient_id,
        check_in_id=check_in_id,
        content=text,
        provider=provider.name,
        model=provider.model,
        note=note,
        created_at=now(),
    )
    db.add(summary)
    return summary


def analyze_message(db: Session, message: Message, patient: Patient) -> None:
    provider = providers.LOCAL
    text = message.body
    if get_settings().ai_send_free_text and has_consent(db, patient.id, ConsentKind.AI_ANALYSIS):
        provider = providers.get_provider()
        if provider is not providers.LOCAL:
            names = [patient.user.full_name, patient.emergency_contact_name or ""]
            text = guard.redact(text, names)
    try:
        result = provider.analyze_message(text)
        if (
            provider is not providers.LOCAL
            and guard.FORBIDDEN.search(f"{result.concern} {result.summary}")
            and not guard.FORBIDDEN.search(message.body)
        ):
            raise providers.AIUnavailable("clinical wording added")
    except providers.AIUnavailable as error:
        log.warning("AI message analysis fell back to local rules: %s", error)
        provider = providers.LOCAL
        result = provider.analyze_message(message.body)
    message.category = MessageCategory(result.category)
    message.concern = result.concern[:200]
    message.summary = result.summary[:1000]
    message.analyzed_by = provider.name
