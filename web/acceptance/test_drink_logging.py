"""The scenario spec change #1 adds to openspec/specs/drink-logging/spec.md."""

import pytest
from playwright.sync_api import expect

from clock import at
from stand_ins import Dish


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
