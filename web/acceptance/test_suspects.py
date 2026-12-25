"""The scenario spec change #1 adds to openspec/specs/suspects/spec.md."""

from datetime import timedelta

import pytest

from clock import at
from phone import SHORT_SLEEP, Suspect
from stand_ins import Night


@pytest.mark.xfail(raises=AssertionError, reason="#10")
def test_short_nights(phone, google):
    short, long = range(10, 5, -1), range(5, 0, -1)
    unknown = 14
    for days_ago in (unknown, *short, *long):
        phone.at(at("20:00", days_ago))
        phone.rate_symptoms(bloating=0 if days_ago in long else 2)
    google.nights = [
        Night(at("23:00", ago + 1), at("06:30", ago), asleep)
        for days, asleep in [(short, timedelta(hours=5, minutes=59)), (long, timedelta(hours=6))]
        for ago in days
    ]
    phone.connect_google_health()

    phone.open_today()
    phone.open_suspects()

    assert phone.read_suspect(SHORT_SLEEP) == Suspect(
        with_it=(5, 5), without_it=(0, 5), too_few_days=False
    )
