"""Checks around the AI: what goes out, and what may come back."""

import re

SAFE_NUMBER = re.compile(r"\d+(?:\.\d+)?")
FORBIDDEN = re.compile(
    r"\b(diagnos\w*|prescri(?:be|bes|bing|ption)\w*|you should (?:take|stop)|increase the dose|"
    r"reduce the dose|stop taking|start taking|medically safe|no need to worry|nothing to worry|"
    r"is (?:safe|stable|fine)|infection|sepsis|thrombosis|embolism|pneumonia|heart attack|stroke)\b",
    re.I,
)
SYMPTOM_WORDS = {
    "swelling": r"swell\w*|swollen",
    "fever": r"fever\w*",
    "dizziness": r"dizz\w*",
    "nausea": r"nause\w*",
    "shortness_of_breath": r"breath\w*",
    "unusual_bleeding": r"bleed\w*",
}


def redact(text: str, names: list[str]) -> str:
    """Best effort removal of identifiers. It cannot catch everything, which is why
    sending free text to an external provider is off by default."""
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", text)
    text = re.sub(r"https?://\S+", "[link]", text)
    text = re.sub(r"\bCC-?\w{4,}\b", "[id]", text)
    text = re.sub(r"\+?\d[\d\s().-]{6,}\d", "[number]", text)
    # Names last: replacing them first would break up email addresses and hide them from the rule above.
    for name in names:
        for part in name.split():
            if len(part) > 1:
                text = re.sub(rf"\b{re.escape(part)}\b", "[name]", text, flags=re.I)
    return text


def problem_with_summary(summary: str, facts: dict) -> str | None:
    """Reject a summary that says something the facts do not support."""
    if not 20 <= len(summary) <= 1500:
        return "unexpected length"
    if match := FORBIDDEN.search(summary):
        return f"used clinical wording ({match.group(0).lower()})"
    known = {float(n) for n in SAFE_NUMBER.findall(str(facts))}
    if any(float(n) not in known for n in SAFE_NUMBER.findall(summary)):
        return "contained a number that is not in the record"
    reported = {code for day in facts["check_ins"] for code in day["symptoms"]}
    reported_text = str(facts).lower()
    for code, pattern in SYMPTOM_WORDS.items():
        if (
            code not in reported
            and re.search(rf"\b(?:{pattern})", summary, re.I)
            and not re.search(rf"\b(?:{pattern})", reported_text)
        ):
            return f"mentioned a symptom that was not reported ({code.replace('_', ' ')})"
    return None
