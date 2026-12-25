"""One test per scenario of openspec/specs/sleep/spec.md."""

from datetime import timedelta

import pytest
from playwright.sync_api import expect

from clock import at
from phone import SHORT_SLEEP
from stand_ins import Night


@pytest.mark.xfail(raises=AssertionError, reason="#4 and #9")
def test_new_night_recorded(phone, google, refresh_sleep):
    phone.at(at("09:00", days_ago=3))
    phone.add_coffee()
    phone.at(at("12:00"))
    phone.connect_google_health()
    asleep = timedelta(hours=7, minutes=20)
    google.nights = [Night(at("23:10", days_ago=1), at("06:55"), asleep)]

    refresh_sleep()

    phone.open_today()
    phone.expect_sleep(asleep)
    phone.at(at("12:00", days_ago=1))
    phone.expect_sleep(None)


@pytest.mark.xfail(raises=AssertionError, reason="#4 and #9")
def test_first_connection(phone, google):
    phone.at(at("09:00", days_ago=40))
    phone.add_coffee()
    google.nights = [
        Night(at("23:10", ago + 1), at("06:55", ago), timedelta(hours=7, minutes=ago))
        for ago in range(40)
    ]

    phone.at(at("12:00"))
    phone.connect_google_health()

    for days_ago in (39, 20, 0):
        phone.at(at("12:00", days_ago))
        phone.expect_sleep(timedelta(hours=7, minutes=days_ago))


@pytest.mark.xfail(raises=AssertionError, reason="#9")
def test_consent_shown(phone):
    phone.ask_google_for_sleep()

    health = [scope for scope in phone.google_scopes if "health" in scope or "fitness" in scope]
    assert health == ["https://www.googleapis.com/auth/googlehealth.sleep.readonly"]


@pytest.mark.xfail(raises=AssertionError, reason="#4 to #7 and #9")
def test_connection_expired(phone, google, refresh_sleep, photo):
    phone.at(at("09:00", days_ago=1))
    phone.add_coffee()
    phone.at(at("12:00"))
    phone.connect_google_health()
    google.refuses_access = True
    refresh_sleep()

    phone.open_today()
    expect(phone.reconnect_google_health).to_be_visible()
    phone.add_coffee()
    phone.add_water()
    phone.rate_symptoms(bloating=1)
    phone.record_measures(weight="83.7", waist="94")
    phone.log_meal(photo, "Lentil soup")


@pytest.mark.xfail(raises=AssertionError, reason="#4, #9 and #10")
def test_tracker_not_worn(phone, google):
    phone.at(at("09:00", days_ago=3))
    phone.add_coffee()
    for days_ago in (2, 1):
        phone.at(at("20:00", days_ago))
        phone.rate_symptoms(bloating=2)
    google.nights = [
        Night(at("01:00", days_ago=2), at("06:00", days_ago=2), timedelta(hours=5)),
    ]
    phone.connect_google_health()

    phone.at(at("20:00", days_ago=1))
    phone.expect_sleep(None)
    phone.open_suspects()
    short_sleep = phone.read_suspect(SHORT_SLEEP)
    assert (short_sleep.with_it, short_sleep.without_it) == ((1, 1), (0, 0))
