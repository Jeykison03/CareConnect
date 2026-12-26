"""Settings an administrator can change at runtime."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppSetting, Severity, SymptomCode

SEVERITIES = [s.value for s in Severity]
DEFAULTS: dict = {
    "monitoring_days_default": 14,
    "missed_check_in_days": 2,
    # Illustrative values for a prototype. They have not been clinically validated.
    "symptom_severity": {
        "swelling": "warning",
        "fever": "warning",
        "dizziness": "info",
        "nausea": "info",
        "shortness_of_breath": "urgent",
        "unusual_bleeding": "urgent",
        "other": "info",
    },
}
# These two always count as urgent, whatever an administrator chooses.
ALWAYS_URGENT = {"shortness_of_breath", "unusual_bleeding"}


def get_all(db: Session) -> dict:
    return DEFAULTS | {row.key: row.value for row in db.scalars(select(AppSetting)) if row.key in DEFAULTS}


def validate(key: str, value) -> str | None:
    """Return a problem description, or None when the value is acceptable."""
    if key not in DEFAULTS:
        return "Unknown setting."
    if key == "symptom_severity":
        if not isinstance(value, dict) or set(value) != {s.value for s in SymptomCode}:
            return "Provide a severity for every symptom."
        if any(level not in SEVERITIES for level in value.values()):
            return "Severity must be info, warning or urgent."
        if any(value[code] != "urgent" for code in ALWAYS_URGENT):
            return "Shortness of breath and unusual bleeding must stay urgent."
        return None
    limits = {"monitoring_days_default": (1, 180), "missed_check_in_days": (1, 14)}[key]
    if isinstance(value, bool) or not isinstance(value, int) or not limits[0] <= value <= limits[1]:
        return f"Enter a whole number from {limits[0]} to {limits[1]}."
    return None
