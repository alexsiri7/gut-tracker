"""The days of a test, in the phone's time zone.

"Today" is the real yesterday. So a phone set to any time of it is never ahead of the server.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TIME_ZONE = ZoneInfo("Europe/London")
TODAY = datetime.now(TIME_ZONE).date() - timedelta(days=1)


def day(days_ago: int) -> date:
    return TODAY - timedelta(days=days_ago)


def at(clock: str, days_ago: int = 0) -> datetime:
    return datetime.combine(day(days_ago), time.fromisoformat(clock), TIME_ZONE)
