"""The scenarios of openspec/specs/drink-logging/spec.md, and the day a drink counts on."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import expect

from clock import at, day
from stand_ins import Dish


def test_coffee_added(phone):
    phone.at(at("08:10"))
    expect(phone.coffees).to_have_text("0")
    phone.add_coffee()
    expect(phone.coffees).to_have_text("1")
    expect(phone.entry("Coffee")).to_contain_text("08:10")


def test_water_added(phone):
    expect(phone.water).to_have_text("0 L")
    phone.add_water()
    expect(phone.water).to_have_text("0.25 L")
    phone.undo_water()
    expect(phone.water).to_have_text("0 L")


def test_mistaken_tap(phone):
    phone.at(at("08:10"))
    phone.add_coffee()
    phone.at(at("10:25"))
    phone.add_coffee()
    phone.at(at("11:00"))
    phone.add_water()
    phone.undo_coffee()
    expect(phone.coffees).to_have_text("1")
    expect(phone.entry("Coffee")).to_contain_text("08:10")
    expect(phone.entry("Water")).to_contain_text("11:00")


def test_nothing_to_remove(phone):
    phone.at(at("09:00", days_ago=1))
    phone.add_coffee()
    phone.at(at("12:00"))
    phone.undo_coffee()
    expect(phone.coffees).to_have_text("0")
    phone.at(at("20:00", days_ago=1))
    expect(phone.coffees).to_have_text("1")


def test_day_is_the_phones(new_phone):
    """Just after midnight in Auckland it is still the day before in UTC."""
    auckland = ZoneInfo("Pacific/Auckland")
    phone = new_phone(time_zone=auckland)
    phone.at(datetime.combine(day(1), time(0, 15), auckland))
    phone.add_coffee()
    expect(phone.entry("Coffee")).to_contain_text("00:15")
    phone.at(datetime.combine(day(1), time(20), auckland))
    expect(phone.coffees).to_have_text("1")
    phone.at(datetime.combine(day(2), time(20), auckland))
    expect(phone.coffees).to_have_text("0")


@pytest.mark.xfail(raises=AssertionError, reason="#8")
def test_coffee_photographed(phone, recognition, photo):
    phone.at(at("10:00", days_ago=1))
    phone.add_coffee()
    recognition.sees(Dish("Cup of coffee", foods=("Coffee",)))
    phone.at(at("12:00"))
    phone.choose_photo(photo)
    phone.set_time_eaten(at("15:30", days_ago=1))
    expect(phone.listed("Coffee")).to_be_visible()
    phone.save()

    phone.open_today()
    expect(phone.coffees).to_have_text("0")
    phone.at(at("20:00", days_ago=1))
    expect(phone.coffees).to_have_text("2")

    phone.edit(phone.entry("Cup of coffee"))
    phone.remove("Coffee")
    phone.save()
    expect(phone.coffees).to_have_text("1")
