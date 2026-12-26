"""The monitoring rules engine.

Pure functions with no database and no AI. Everything that decides whether a person must
look at a patient happens here, so it can be read, tested and explained.
"""

from dataclasses import asdict, dataclass

from app.models.enums import Adherence, Condition, Metric, Severity

LABELS = {
    Metric.TEMPERATURE: ("Temperature", "°C"),
    Metric.SYSTOLIC: ("Systolic blood pressure", "mmHg"),
    Metric.DIASTOLIC: ("Diastolic blood pressure", "mmHg"),
    Metric.HEART_RATE: ("Heart rate", "bpm"),
    Metric.OXYGEN: ("Oxygen saturation", "%"),
    Metric.PAIN: ("Pain level", "/10"),
}
# Physically plausible limits, used to reject typing mistakes. These are not clinical thresholds.
PLAUSIBLE = {
    Metric.TEMPERATURE: (30, 45),
    Metric.SYSTOLIC: (50, 260),
    Metric.DIASTOLIC: (30, 160),
    Metric.HEART_RATE: (25, 230),
    Metric.OXYGEN: (50, 100),
    Metric.PAIN: (0, 10),
}
# Starting values offered to the doctor. Illustrative only, not clinically validated.
RULE_TEMPLATE = [
    {
        "metric": "pain",
        "required": True,
        "low": None,
        "high": 6,
        "critical_low": None,
        "critical_high": 9,
        "trend_change": 3,
    },
    {
        "metric": "temperature",
        "required": True,
        "low": 35.5,
        "high": 37.8,
        "critical_low": 34.5,
        "critical_high": 39,
        "trend_change": 1,
    },
    {
        "metric": "systolic",
        "required": True,
        "low": 95,
        "high": 160,
        "critical_low": 80,
        "critical_high": 185,
        "trend_change": 25,
    },
    {
        "metric": "diastolic",
        "required": True,
        "low": 55,
        "high": 100,
        "critical_low": 45,
        "critical_high": 115,
        "trend_change": 20,
    },
    {
        "metric": "heart_rate",
        "required": True,
        "low": 50,
        "high": 110,
        "critical_low": 40,
        "critical_high": 135,
        "trend_change": 25,
    },
    {
        "metric": "oxygen_saturation",
        "required": False,
        "low": 94,
        "high": None,
        "critical_low": 90,
        "critical_high": None,
        "trend_change": None,
    },
]
TREND_POINTS = 3
RANK = {Severity.INFO: 0, Severity.WARNING: 1, Severity.URGENT: 2}


@dataclass(frozen=True)
class Rule:
    metric: Metric
    required: bool = False
    low: float | None = None
    high: float | None = None
    critical_low: float | None = None
    critical_high: float | None = None
    trend_change: float | None = None


@dataclass(frozen=True)
class Finding:
    code: str
    severity: Severity
    text: str

    def as_dict(self) -> dict:
        return asdict(self) | {"severity": self.severity.value}


def show(value: float) -> str:
    return f"{value:g}"


def check_threshold(rule: Rule, value: float) -> Finding | None:
    label, unit = LABELS[rule.metric]
    reading = f"{label} {show(value)}{'' if unit in ('/10', '%') else ' '}{unit}"
    if rule.critical_high is not None and value >= rule.critical_high:
        return Finding(
            f"{rule.metric}_critical_high",
            Severity.URGENT,
            f"{reading} has reached the urgent limit of {show(rule.critical_high)}.",
        )
    if rule.critical_low is not None and value <= rule.critical_low:
        return Finding(
            f"{rule.metric}_critical_low",
            Severity.URGENT,
            f"{reading} has reached the urgent limit of {show(rule.critical_low)}.",
        )
    if rule.high is not None and value > rule.high:
        return Finding(
            f"{rule.metric}_high", Severity.WARNING, f"{reading} is above this patient's limit of {show(rule.high)}."
        )
    if rule.low is not None and value < rule.low:
        return Finding(
            f"{rule.metric}_low", Severity.WARNING, f"{reading} is below this patient's limit of {show(rule.low)}."
        )
    return None


def check_trend(rule: Rule, series: list[float]) -> Finding | None:
    """Flag a steady move over the last three readings that adds up to at least trend_change."""
    recent = series[-TREND_POINTS:]
    if rule.trend_change is None or len(recent) < TREND_POINTS:
        return None
    steps = [b - a for a, b in zip(recent, recent[1:], strict=False)]
    change = round(recent[-1] - recent[0], 2)
    if abs(change) < rule.trend_change:
        return None
    label, unit = LABELS[rule.metric]
    path = " → ".join(show(v) for v in recent)
    if all(step > 0 for step in steps):
        return Finding(
            f"{rule.metric}_rising",
            Severity.WARNING,
            f"{label} has risen over the last three check-ins ({path} {unit}).",
        )
    if all(step < 0 for step in steps) and rule.metric is not Metric.PAIN:
        return Finding(
            f"{rule.metric}_falling",
            Severity.WARNING,
            f"{label} has fallen over the last three check-ins ({path} {unit}).",
        )
    return None


def evaluate(
    *,
    rules: list[Rule],
    values: dict[Metric, float],
    history: dict[Metric, list[float]],
    symptoms: list[str],
    condition: Condition,
    adherence: Adherence,
    contact_requested: bool,
    symptom_severity: dict[str, str],
) -> list[Finding]:
    """history holds earlier readings, oldest first, without the current one."""
    findings: list[Finding] = []
    for rule in rules:
        value = values.get(rule.metric)
        if value is None:
            if rule.required:
                findings.append(
                    Finding(
                        f"{rule.metric}_missing",
                        Severity.INFO,
                        f"{LABELS[rule.metric][0]} was requested but not provided.",
                    )
                )
            continue
        findings += filter(
            None,
            [
                check_threshold(rule, value),
                check_trend(rule, [*history.get(rule.metric, []), value]),
            ],
        )
    for code in symptoms:
        name = code.replace("_", " ")
        findings.append(
            Finding(
                f"symptom_{code}",
                Severity(symptom_severity.get(code, "warning")),
                f"Patient reported {name if code != 'other' else 'another symptom'}.",
            )
        )
    if condition is Condition.WORSE:
        findings.append(Finding("feeling_worse", Severity.WARNING, "Patient reports feeling worse."))
    if adherence is Adherence.MISSED:
        findings.append(Finding("medication_missed", Severity.WARNING, "Patient missed their medication."))
    elif adherence is Adherence.PARTIAL:
        findings.append(Finding("medication_partial", Severity.INFO, "Medication was only partly taken."))
    if contact_requested:
        findings.append(
            Finding("contact_requested", Severity.WARNING, "Patient asked to be contacted by the care team.")
        )
    return sorted(findings, key=lambda f: -RANK[f.severity])


def overall(findings: list[Finding]) -> Severity | None:
    return max((f.severity for f in findings), key=RANK.__getitem__, default=None)


# Fixed phrases checked before any AI runs. Deliberately over-inclusive: a false alarm
# costs a glance, a missed emergency could cost far more.
URGENT_PHRASES = {
    "chest pain": [
        "chest pain",
        "chest pressure",
        "chest tightness",
        "pain in my chest",
        "tight chest",
        "chest hurts",
        "chest is tight",
        "crushing",
    ],
    "difficulty breathing": [
        "can't breathe",
        "cannot breathe",
        "cant breathe",
        "short of breath",
        "shortness of breath",
        "struggling to breathe",
        "trouble breathing",
        "difficulty breathing",
        "hard to breathe",
        "breathless",
    ],
    "heavy bleeding": [
        "bleeding heavily",
        "heavy bleeding",
        "won't stop bleeding",
        "wont stop bleeding",
        "bleeding a lot",
        "lots of blood",
        "vomiting blood",
        "coughing blood",
        "coughing up blood",
        "keeps bleeding",
        "soaked with blood",
    ],
    "loss of consciousness": ["passed out", "fainted", "unconscious", "blacked out", "collapsed"],
    "possible stroke signs": [
        "face drooping",
        "slurred speech",
        "can't move my",
        "cannot move my",
        "numb on one side",
        "one side of my",
    ],
    "seizure": ["seizure", "convulsion"],
    "severe allergic reaction": ["throat is swelling", "throat swelling", "tongue is swelling", "face is swelling"],
    "thoughts of self-harm": [
        "suicid",
        "kill myself",
        "end my life",
        "harm myself",
        "hurt myself",
        "don't want to live",
        "dont want to live",
    ],
}


def urgent_concerns(text: str) -> list[str]:
    plain = " ".join(text.lower().replace("’", "'").split())
    return [name for name, phrases in URGENT_PHRASES.items() if any(p in plain for p in phrases)]
