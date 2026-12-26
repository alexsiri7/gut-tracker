"""The scenarios of openspec/specs/sleep/spec.md, reconnecting, and connecting before any entry."""

from datetime import timedelta

import pytest
from playwright.sync_api import expect

from clock import at
from phone import SHORT_SLEEP, tap
from stand_ins import Night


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


def test_first_connection(phone, google):
    phone.at(at("09:00", days_ago=40))
    phone.add_coffee()
    google.nights = [
        Night(at("23:10", ago + 1), at("06:55", ago), timedelta(hours=7, minutes=ago))
        for ago in range(43)
    ]

    phone.at(at("12:00"))
    phone.connect_google_health()

    for days_ago in (39, 20, 0):
        phone.at(at("12:00", days_ago))
        phone.expect_sleep(timedelta(hours=7, minutes=days_ago))
    # The night before the first day with an entry.
    phone.at(at("12:00", days_ago=41))
    phone.expect_sleep(None)


def test_night_that_reaches_google_late(phone, google, refresh_sleep):
    phone.at(at("09:00", days_ago=20))
    phone.add_coffee()
    phone.at(at("12:00"))
    google.nights = [Night(at("23:10", days_ago=1), at("06:55"), timedelta(hours=7))]
    phone.connect_google_health()

    late = Night(at("23:10", days_ago=11), at("06:55", days_ago=10), timedelta(hours=6))
    google.nights.append(late)
    refresh_sleep()

    phone.at(at("12:00", days_ago=10))
    phone.expect_sleep(late.asleep)


def test_consent_shown(phone):
    phone.ask_google_for_sleep()

    health = [scope for scope in phone.google_scopes if "health" in scope or "fitness" in scope]
    assert health == ["https://www.googleapis.com/auth/googlehealth.sleep.readonly"]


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


@pytest.mark.parametrize("status", [401, 403])
def test_sleep_refused(phone, google, refresh_sleep, status):
    """Google still renews the access, but no longer lets it read sleep."""
    phone.add_coffee()
    phone.connect_google_health()
    google.sleep_status = status
    refresh_sleep()

    phone.open_today()
    expect(phone.reconnect_google_health).to_be_visible()


def test_google_unavailable(phone, google, refresh_sleep):
    phone.add_coffee()
    phone.connect_google_health()
    google.nights = [Night(at("23:10", days_ago=1), at("06:55"), timedelta(hours=7))]
    for broken in ("token_status", "sleep_status"):
        setattr(google, broken, 503)
        refresh_sleep()
        setattr(google, broken, 200)
        phone.open_today()
        phone.expect_sleep(None)
        expect(phone.reconnect_google_health).to_be_hidden()

    refresh_sleep()

    phone.open_today()
    phone.expect_sleep(timedelta(hours=7))


def test_reconnect(phone, google, refresh_sleep):
    phone.at(at("09:00", days_ago=1))
    phone.add_coffee()
    phone.at(at("12:00"))
    phone.connect_google_health()
    google.refuses_access = True
    refresh_sleep()
    phone.open_today()
    expect(phone.reconnect_google_health).to_be_visible()
    phone.add_coffee()

    google.refuses_access = False
    google.nights = [Night(at("23:10", days_ago=1), at("06:55"), timedelta(hours=7))]
    tap(phone.reconnect_google_health)
    phone.allow_google_health()

    phone.open_today()
    phone.expect_sleep(timedelta(hours=7))
    expect(phone.reconnect_google_health).to_be_hidden()


def test_connected_before_the_first_log_entry(phone, google, refresh_sleep):
    google.nights = [
        Night(at("23:10", ago + 1), at("06:55", ago), timedelta(hours=7, minutes=ago))
        for ago in range(40)
    ]
    phone.connect_google_health()
    refresh_sleep()
    phone.open_today()
    phone.expect_sleep(None)

    phone.at(at("06:00", days_ago=39))
    phone.add_coffee()
    refresh_sleep()

    for days_ago in (39, 0):
        phone.at(at("12:00", days_ago))
        phone.expect_sleep(timedelta(hours=7, minutes=days_ago))


@pytest.mark.xfail(raises=AssertionError, reason="#10")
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
