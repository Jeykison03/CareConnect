"""The safety rules, tested without a database."""

from datetime import UTC, datetime, timedelta

import pytest

from app.models.enums import Adherence, Condition, Metric, Severity
from app.services import rules, settings_store, trends
from app.services.ai import guard
from app.services.ai.providers import LOCAL

pytestmark = pytest.mark.unit
TEMP = rules.Rule(Metric.TEMPERATURE, True, 35.5, 37.8, 34.5, 39, 1)
PAIN = rules.Rule(Metric.PAIN, True, None, 6, None, 9, 3)


def run(**changes):
    return rules.evaluate(
        **(
            {
                "rules": [TEMP, PAIN],
                "values": {Metric.TEMPERATURE: 36.8, Metric.PAIN: 2.0},
                "history": {},
                "symptoms": [],
                "condition": Condition.BETTER,
                "adherence": Adherence.TAKEN,
                "contact_requested": False,
                "symptom_severity": settings_store.DEFAULTS["symptom_severity"],
            }
            | changes
        )
    )


def codes(findings):
    return {f.code for f in findings}


def test_normal_recovery_raises_nothing():
    assert run() == []


@pytest.mark.parametrize(
    ("value", "code", "severity"),
    [
        (37.8, None, None),
        (37.9, "temperature_high", Severity.WARNING),
        (38.9, "temperature_high", Severity.WARNING),
        (39.0, "temperature_critical_high", Severity.URGENT),
        (35.4, "temperature_low", Severity.WARNING),
        (34.5, "temperature_critical_low", Severity.URGENT),
    ],
)
def test_threshold_boundaries(value, code, severity):
    finding = rules.check_threshold(TEMP, value)
    assert (finding.code, finding.severity) == (code, severity) if code else finding is None


def test_example_from_the_specification():
    """Day 1-4: pain 3, 4, 6, 7 and temperature 36.8, 37.0, 37.8, 38.2."""
    findings = run(
        values={Metric.TEMPERATURE: 38.2, Metric.PAIN: 7.0},
        history={Metric.TEMPERATURE: [36.8, 37.0, 37.8], Metric.PAIN: [3, 4, 6]},
    )
    assert codes(findings) == {"temperature_high", "temperature_rising", "pain_high", "pain_rising"}


def test_trend_needs_three_steady_readings():
    assert rules.check_trend(PAIN, [1, 8]) is None
    assert rules.check_trend(PAIN, [2, 6, 5]) is None
    assert rules.check_trend(PAIN, [2, 3, 5]).code == "pain_rising"
    assert rules.check_trend(PAIN, [8, 5, 2]) is None, "falling pain is good news"


def test_missing_required_measurement_is_information_only():
    findings = run(values={Metric.PAIN: 1.0})
    assert codes(findings) == {"temperature_missing"}
    assert rules.overall(findings) is Severity.INFO


def test_red_flag_symptom_is_urgent_and_listed_first():
    findings = run(symptoms=["swelling", "shortness_of_breath"], condition=Condition.WORSE)
    assert findings[0].code == "symptom_shortness_of_breath"
    assert rules.overall(findings) is Severity.URGENT


def test_medication_and_contact_requests():
    assert codes(run(adherence=Adherence.MISSED, contact_requested=True)) == {"medication_missed", "contact_requested"}
    assert rules.overall(run(adherence=Adherence.PARTIAL)) is Severity.INFO


@pytest.mark.parametrize(
    "text",
    [
        "I have chest pain since this morning",
        "I CAN’T   breathe properly",
        "I think I passed out",
        "the wound keeps bleeding",
        "I feel suicidal",
    ],
)
def test_urgent_phrases_are_caught(text):
    assert rules.urgent_concerns(text)


@pytest.mark.parametrize(
    "text", ["I am experiencing more pain today and have difficulty walking.", "When can I shower?"]
)
def test_ordinary_messages_are_not_urgent(text):
    assert rules.urgent_concerns(text) == []


def test_red_flags_cannot_be_downgraded():
    levels = settings_store.DEFAULTS["symptom_severity"]
    assert settings_store.validate("symptom_severity", levels) is None
    assert settings_store.validate("symptom_severity", levels | {"unusual_bleeding": "info"})
    assert settings_store.validate("missed_check_in_days", 0)
    assert settings_store.validate("missed_check_in_days", True)


def readings(values, metric=Metric.PAIN):
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return [(metric, start + timedelta(days=i), float(v)) for i, v in enumerate(values)]


def test_trend_statistics():
    assert trends.analyze([]) == []
    assert trends.analyze(readings([3, 4]))[0]["direction"] == "not_enough_data"
    assert trends.analyze(readings([3, 4, 6, 7]))[0]["direction"] == "rising"
    assert trends.analyze(readings([7, 6, 4, 3]))[0]["direction"] == "falling"
    # one mistyped reading does not create a trend
    assert trends.analyze(readings([3, 3, 3, 9, 3, 3]))[0]["direction"] == "steady"


def test_a_sudden_latest_reading_is_never_described_as_the_opposite_trend():
    heart = trends.analyze(readings([79, 74, 73, 72, 69, 96], Metric.HEART_RATE))[0]
    assert heart["direction"] == "varying" and heart["latest"] == 96
    assert trends.analyze(readings([70, 71, 70, 71, 95], Metric.HEART_RATE))[0]["direction"] == "varying"


FACTS = {
    "check_ins": [
        {"condition": "same", "pain_level": 3, "symptoms": [], "medication": "taken", "measurements": {}},
        {
            "condition": "worse",
            "pain_level": 7,
            "symptoms": ["swelling"],
            "medication": "missed",
            "measurements": {"temperature": 38.2},
        },
    ],
    "trends": [{"label": "Pain level", "unit": "/10", "latest": 7.0, "direction": "rising"}],
    "rule_findings": [{"code": "pain_high", "severity": "warning", "text": "Pain level 7/10 is above the limit."}],
}


def test_local_summary_uses_the_facts_and_passes_its_own_guard():
    text = LOCAL.summarize(FACTS).summary
    assert "feeling worse" in text and "7/10" in text and "Swelling was reported" in text
    assert "reviewed by the assigned healthcare professional" in text
    assert guard.problem_with_summary(text, FACTS) is None


@pytest.mark.parametrize(
    "text",
    [
        "The patient most likely has a wound infection after the operation.",
        "Temperature reached 39.5 °C in the latest check-in from the patient.",
        "The patient reported pain and also dizziness in the latest check-in.",
        "The patient is stable and there is nothing to worry about today.",
        "Pain.",
    ],
)
def test_unsupported_ai_text_is_rejected(text):
    assert guard.problem_with_summary(text, FACTS)


def test_identifiers_are_removed_from_free_text():
    text = guard.redact("Mary Byrne here, CC-12345678, call +353 87 123 4567 or mary@mail.ie", ["Mary Byrne"])
    assert not any(part in text for part in ("Mary", "Byrne", "12345678", "4567", "mail.ie"))


def test_feeling_worse_is_a_warning():
    assert [(f.code, f.severity) for f in run(condition=Condition.WORSE)] == [("feeling_worse", Severity.WARNING)]
