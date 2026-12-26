from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    DOCTOR = "doctor"
    NURSE = "nurse"
    PATIENT = "patient"


class CodePurpose(StrEnum):
    VERIFY_EMAIL = "verify_email"
    RESET_PASSWORD = "reset_password"  # noqa: S105


class Sex(StrEnum):
    FEMALE = "female"
    MALE = "male"
    OTHER = "other"
    UNDISCLOSED = "undisclosed"


class EpisodeStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"


class Metric(StrEnum):
    TEMPERATURE = "temperature"
    SYSTOLIC = "systolic"
    DIASTOLIC = "diastolic"
    HEART_RATE = "heart_rate"
    OXYGEN = "oxygen_saturation"
    PAIN = "pain"


class Condition(StrEnum):
    BETTER = "better"
    SAME = "same"
    WORSE = "worse"


class Adherence(StrEnum):
    TAKEN = "taken"
    PARTIAL = "partial"
    MISSED = "missed"
    NONE_PRESCRIBED = "none_prescribed"


class SymptomCode(StrEnum):
    SWELLING = "swelling"
    FEVER = "fever"
    DIZZINESS = "dizziness"
    NAUSEA = "nausea"
    SHORTNESS_OF_BREATH = "shortness_of_breath"
    UNUSUAL_BLEEDING = "unusual_bleeding"
    OTHER = "other"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    URGENT = "urgent"


class AlertSource(StrEnum):
    CHECK_IN = "check_in"
    MESSAGE = "message"
    MISSED_CHECK_IN = "missed_check_in"
    ASSISTANCE = "assistance"


class AlertStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    ESCALATED = "escalated"
    RESOLVED = "resolved"


class TaskStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ContactMethod(StrEnum):
    PHONE = "phone"
    MESSAGE = "message"
    VIDEO = "video"
    IN_PERSON = "in_person"


class ContactOutcome(StrEnum):
    REACHED = "reached"
    NO_ANSWER = "no_answer"
    LEFT_MESSAGE = "left_message"


class NoteKind(StrEnum):
    NURSING_OBSERVATION = "nursing_observation"
    CLINICAL_ASSESSMENT = "clinical_assessment"
    CLINICAL_NOTE = "clinical_note"


class AppointmentKind(StrEnum):
    IN_PERSON = "in_person"
    VIDEO = "video"
    PHONE = "phone"


class AppointmentStatus(StrEnum):
    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class MessageCategory(StrEnum):
    SYMPTOM = "symptom"
    MEDICATION = "medication"
    APPOINTMENT = "appointment"
    RECOVERY_QUESTION = "recovery_question"
    OTHER = "other"


class ConsentKind(StrEnum):
    DATA_PROCESSING = "data_processing"
    AI_ANALYSIS = "ai_analysis"
