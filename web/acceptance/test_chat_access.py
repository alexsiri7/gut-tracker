"""One test per scenario of openspec/specs/chat-access/spec.md."""

from datetime import timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect

from assistant import Entry, Kind
from clock import TODAY, at, day
from phone import COFFEE, WATER, bloating_text, sleep_text
from stand_ins import Dish, Night


@pytest.mark.xfail(raises=AssertionError, reason="#11")
def test_assistant_reads_a_week(phone, assistant, google, photo):
    phone.at(at("21:00", days_ago=7))
    phone.add_coffee()
    phone.at(at("00:15", days_ago=6))
    phone.add_water()
    phone.at(at("08:10", days_ago=3))
    phone.add_coffee()
    phone.at(at("13:20", days_ago=3))
    phone.log_meal(photo, "Lentil soup", foods=("Lentils",))
    phone.at(at("19:30", days_ago=1))
    phone.rate_symptoms(bloating=1)
    phone.at(at("07:45"))
    phone.record_measures(weight="83.7", waist="94")
    google.nights = [
        Night(at("23:30", ago + 1), at("06:50", ago), timedelta(minutes=400 + ago))
        for ago in range(7)
    ]
    phone.connect_google_health()
    assistant.connect(phone)

    log = assistant.read_log(day(6), TODAY)

    assert log.entries == {
        Entry(Kind.WATER, at("00:15", days_ago=6)),
        Entry(Kind.COFFEE, at("08:10", days_ago=3)),
        Entry(Kind.MEAL, at("13:20", days_ago=3), name="Lentil soup"),
        Entry(Kind.GUT_CHECK, at("19:30", days_ago=1), ratings=(0, 1, 0)),
        Entry(Kind.WEEKLY_MEASURES, at("07:45"), weight=83.7, waist=94),
    }
    assert log.foods == {"Lentils": True}
    assert log.sleep == {day(ago): timedelta(minutes=400 + ago) for ago in range(7)}


@pytest.mark.xfail(raises=AssertionError, reason="#11")
def test_days_with_nothing_logged(phone, assistant):
    phone.at(at("09:00", days_ago=2))
    phone.rate_symptoms(bloating=0)
    phone.at(at("09:00", days_ago=1))
    phone.add_coffee()
    assistant.connect(phone)

    log = assistant.read_log(day(2), TODAY)

    assert log.rated == {day(2): True, day(1): False, TODAY: False}
    assert log.sleep == {day(2): None, day(1): None, TODAY: None}


@pytest.mark.xfail(raises=AssertionError, reason="#11")
def test_assistant_asks_about_onion(phone, assistant, photo):
    for days_ago, ingredients, bloating in [(9, ("Onion",), 2), (6, ("Onion",), 0), (3, (), 0)]:
        phone.at(at("13:00", days_ago))
        phone.log_meal(photo, "Lunch", ingredients=ingredients)
        phone.rate_symptoms(bloating=bloating)
    phone.open_suspects()
    on_screen = phone.read_suspect("Onion")
    assistant.connect(phone)

    assert assistant.read_suspects()["Onion"] == on_screen


@pytest.mark.xfail(raises=AssertionError, reason="#8 and #11")
def test_unconfirmed_garlic(phone, assistant, recognition, photo):
    recognition.sees(Dish("Pasta al pomodoro", foods=("Spaghetti",), hidden=("Garlic",)))
    recognition.hold()
    phone.take_photo(photo)
    phone.save()
    recognition.finish()
    phone.eventually(lambda: expect(phone.not_checked(phone.entries)).to_be_visible())
    assistant.connect(phone)

    log = assistant.read_log(TODAY, TODAY)

    assert log.ingredients == {"Garlic": False}
    assert log.foods == {"Spaghetti": False}


@pytest.mark.xfail(raises=AssertionError, reason="#11")
def test_available_tools(phone, assistant):
    assistant.connect(phone)

    tools = assistant.tools()

    assert tools
    changing = [t.name for t in tools if not (t.annotations and t.annotations.read_only_hint)]
    assert changing == []


@pytest.mark.xfail(raises=AssertionError, reason="#12")
def test_last_four_weeks_exported(phone, google, photo):
    phone.at(at("13:20", days_ago=28))
    phone.log_meal(photo, "Too early stew")
    phone.at(at("13:20", days_ago=27))
    phone.log_meal(photo, "Lentil soup", ingredients=("Onion",))
    phone.at(at("21:05", days_ago=27))
    phone.rate_symptoms(bloating=2)
    phone.at(at("08:10", days_ago=1))
    phone.add_coffee()
    phone.at(at("10:25", days_ago=1))
    phone.add_water()
    phone.at(at("07:45"))
    phone.record_measures(weight="83.7", waist="94.5")
    phone.at(at("18:45"))
    phone.log_meal(photo, "Mushroom risotto")
    asleep = timedelta(hours=6, minutes=40)
    google.nights = [Night(at("23:30", days_ago=1), at("06:50"), asleep)]
    phone.connect_google_health()
    phone.open_today()
    phone.open_suspects()
    on_screen = phone.read_suspect("Onion")

    export = phone.export_for_chat(day(27), TODAY)

    assert Path(export.filename).suffix in (".txt", ".md")
    for expected in (
        *("13:20", "Lentil soup", "Onion"),
        *("21:05", bloating_text(2)),
        *("08:10", COFFEE),
        *("10:25", WATER),
        *("07:45", "83.7", "94.5"),
        *("18:45", "Mushroom risotto"),
        sleep_text(asleep),
    ):
        assert expected.lower() in export.text.lower()
    assert export.read_suspect("Onion") == on_screen
    assert "Too early stew" not in export.text
