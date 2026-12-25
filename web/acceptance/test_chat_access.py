"""One test per scenario of openspec/specs/chat-access/spec.md."""

from datetime import timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect

from assistant import Entry
from clock import TODAY, at, day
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
    phone.log_meal(photo, "Lentil soup")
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
        Entry("water", at("00:15", days_ago=6)),
        Entry("coffee", at("08:10", days_ago=3)),
        Entry("meal", at("13:20", days_ago=3)),
        Entry("gut check", at("19:30", days_ago=1)),
        Entry("weekly measures", at("07:45")),
    }
    assert log.sleep == {day(ago): timedelta(minutes=400 + ago) for ago in range(7)}


@pytest.mark.xfail(raises=AssertionError, reason="#11")
def test_days_with_nothing_logged(phone, assistant):
    phone.at(at("09:00", days_ago=2))
    phone.rate_symptoms(bloating=0)
    phone.at(at("09:00", days_ago=1))
    phone.add_coffee()
    assistant.connect(phone)

    log = assistant.read_log(day(2), TODAY)

    assert log.symptoms == {day(2): "rated", day(1): "unrated", TODAY: "unrated"}
    assert log.sleep == {day(2): "unknown", day(1): "unknown", TODAY: "unknown"}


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
    phone.take_photo(photo)
    expect(phone.hidden_ingredient("Garlic")).to_be_visible()
    phone.save()
    assistant.connect(phone)

    assert assistant.read_log(TODAY, TODAY).ingredients == {"Garlic": "unconfirmed"}


@pytest.mark.xfail(raises=AssertionError, reason="#11")
def test_available_tools(phone, assistant):
    assistant.connect(phone)

    tools = assistant.tools()

    assert tools
    changing = [t.name for t in tools if not (t.annotations and t.annotations.read_only_hint)]
    assert changing == []


@pytest.mark.xfail(raises=AssertionError, reason="#12")
def test_last_four_weeks_exported(phone, photo):
    phone.at(at("13:20", days_ago=28))
    phone.log_meal(photo, "Too early stew")
    phone.at(at("13:20", days_ago=27))
    phone.log_meal(photo, "Lentil soup", ingredients=("Onion",))
    phone.rate_symptoms(bloating=2)
    phone.at(at("18:45"))
    phone.log_meal(photo, "Mushroom risotto")

    export = phone.export_for_chat(day(27), TODAY)

    assert Path(export.suggested_filename).suffix in (".txt", ".md")
    text = Path(export.path()).read_text(encoding="utf-8")
    for expected in ("Lentil soup", "13:20", "Onion", "Mushroom risotto", "18:45"):
        assert expected in text
    assert "Too early stew" not in text
