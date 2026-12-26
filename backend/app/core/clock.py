from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from app.core.config import get_settings


def now() -> datetime:
    return datetime.now(UTC)


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().app_timezone)


def today() -> date:
    return now().astimezone(tz()).date()


def local_date(moment: datetime) -> date:
    return moment.astimezone(tz()).date()


def start_of_day(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=tz())
