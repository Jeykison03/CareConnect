from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CheckIn, Metric, VitalSign


def patient_readings(
    db: Session, patient_id: UUID, since: datetime | None = None, before: datetime | None = None
) -> list[tuple[Metric, datetime, float]]:
    """All readings including pain, oldest first."""
    vitals = select(VitalSign.metric, VitalSign.recorded_at, VitalSign.value).where(VitalSign.patient_id == patient_id)
    pain = select(CheckIn.submitted_at, CheckIn.pain_level).where(
        CheckIn.patient_id == patient_id, CheckIn.pain_level.is_not(None)
    )
    if since:
        vitals, pain = vitals.where(VitalSign.recorded_at >= since), pain.where(CheckIn.submitted_at >= since)
    if before:
        vitals, pain = vitals.where(VitalSign.recorded_at < before), pain.where(CheckIn.submitted_at < before)
    rows = [(m, at, float(v)) for m, at, v in db.execute(vitals)]
    rows += [(Metric.PAIN, at, float(p)) for at, p in db.execute(pain)]
    return sorted(rows, key=lambda row: row[1])
