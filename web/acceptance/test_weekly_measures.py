"""One test per scenario of openspec/specs/weekly-measures/spec.md."""

import re

from playwright.sync_api import expect

from clock import at, day


def test_both_recorded(phone):
    phone.at(at("08:00", days_ago=7))
    phone.record_measures(weight="84", waist="94")

    phone.at(at("08:00"))
    expect(phone.check_in_due).to_be_visible()
    phone.open_check_in()
    expect(phone.weight).to_have_value("84")
    expect(phone.waist).to_have_value("94")
    phone.page.get_by_role("button", name="Lower weight").click()
    phone.page.get_by_role("button", name="Raise waist").click()
    phone.save()

    expect(phone.entries).to_have_text(re.compile(r"^Weight 83\.9 kg, waist 94\.5 cm\s*08:00$"))
    expect(phone.check_in_due).to_be_hidden()


def test_only_weight_recorded(phone):
    phone.at(at("08:00", days_ago=7))
    phone.record_measures(weight="84", waist="94")

    phone.at(at("08:00"))
    phone.record_measures(weight="83.7", waist=None)
    expect(phone.entries).to_have_text(re.compile(r"^Weight 83\.7 kg\s*08:00$"))


def test_a_week_has_passed(phone):
    phone.at(at("20:00", days_ago=7))
    phone.record_measures(weight="83.7", waist="94")
    phone.at(at("20:00", days_ago=1))
    expect(phone.check_in_due).to_be_hidden()
    phone.at(at("07:00"))
    expect(phone.check_in_due).to_be_visible()


def test_trend_viewed(phone):
    weeks = range(6, -1, -1)
    for weeks_ago in weeks:
        phone.at(at("08:00", days_ago=7 * weeks_ago))
        phone.record_measures(weight=f"{80 + weeks_ago}.5", waist=f"{90 + weeks_ago}")

    phone.open_check_in()
    dates = [phone.trend_date(day(7 * weeks_ago)) for weeks_ago in weeks][1:]
    weights = ["85.5", "84.5", "83.5", "82.5", "81.5", "80.5"]
    waists = ["95", "94", "93", "92", "91", "90"]
    for measure, unit, values in (("Weight", "kg", weights), ("Waist", "cm", waists)):
        listed = ", ".join(f"{d} {v} {unit}" for d, v in zip(dates, values, strict=True))
        expect(phone.trend(measure)).to_have_accessible_name(f"{measure}: {listed}")


def test_marked_loss(phone):
    phone.at(at("08:00", days_ago=14))
    phone.record_measures(weight="84", waist=None)
    phone.at(at("08:00", days_ago=7))
    phone.record_measures(weight="79.9", waist=None)
    expect(phone.gp_suggestion).to_be_hidden()

    phone.at(at("08:00"))
    phone.record_measures(weight="79.8", waist=None)
    expect(phone.gp_suggestion).to_be_visible()
    phone.open_check_in()
    expect(phone.gp_suggestion).to_be_visible()
