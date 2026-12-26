"""Exploratory trend statistics. Descriptive only: this is not a risk prediction."""

from datetime import datetime, timedelta

import pandas as pd
from scipy.stats import theilslopes

from app.models.enums import Metric
from app.services.rules import LABELS

# Changes per day smaller than this are described as steady.
STEADY = {
    Metric.TEMPERATURE: 0.08,
    Metric.SYSTOLIC: 1.5,
    Metric.DIASTOLIC: 1.0,
    Metric.HEART_RATE: 1.2,
    Metric.OXYGEN: 0.25,
    Metric.PAIN: 0.2,
}

# The newest reading is called out when it is this many "steady" steps away from the ones before it.
JUMP = 10


def _direction(metric: Metric, values: pd.Series, slope: float) -> str:
    """The slope ignores single outliers, so check that the newest reading agrees with it."""
    gap = float(values.iloc[-1] - values.iloc[:-1].median())
    if abs(slope) < STEADY[metric]:
        return "varying" if abs(gap) >= JUMP * STEADY[metric] else "steady"
    if gap * slope < 0:
        return "varying"
    return "rising" if slope > 0 else "falling"


def analyze(readings: list[tuple[Metric, datetime, float]], days: int = 7) -> list[dict]:
    """Robust (Theil-Sen) slope per metric, so one mistyped value cannot create a trend."""
    if not readings:
        return []
    frame = pd.DataFrame(readings, columns=["metric", "at", "value"]).sort_values("at")
    results = []
    for metric in Metric:
        group = frame[frame["metric"] == metric]
        if group.empty:
            continue
        recent = group[group["at"] >= group["at"].max() - timedelta(days=days)]
        earlier = group[group["at"] < recent["at"].min()]
        elapsed = (recent["at"] - recent["at"].min()).dt.total_seconds() / 86400
        direction, slope = "not_enough_data", None
        if len(recent) >= 3 and elapsed.nunique() >= 3:
            slope = float(theilslopes(recent["value"], elapsed)[0])
            direction = _direction(metric, recent["value"], slope)
        label, unit = LABELS[metric]
        results.append(
            {
                "metric": metric.value,
                "label": label,
                "unit": unit,
                "latest": float(group["value"].iloc[-1]),
                "recent_average": round(float(recent["value"].mean()), 2),
                "earlier_average": round(float(earlier["value"].mean()), 2) if len(earlier) else None,
                "slope_per_day": round(slope, 2) if slope is not None else None,
                "direction": direction,
                "readings": int(len(recent)),
            }
        )
    return results
