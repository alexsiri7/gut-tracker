"""One test per scenario of openspec/specs/gut-check/spec.md."""

import re

from playwright.sync_api import expect

from clock import at


def test_symptoms_saved(phone):
    phone.at(at("08:10"))
    phone.open_gut_check()
    phone.rate("Bloating", 2)
    phone.save()
    expect(phone.entries).to_have_text(re.compile(r"^Moderate bloating\s*08:10$"))


def test_type_recorded(phone):
    phone.at(at("08:10"))
    phone.open_gut_check()
    phone.pick_stool_type(4)
    phone.save()
    expect(phone.entries).to_have_text(
        re.compile(r"^Type 4 bowel movement: smooth and soft, like a sausage or snake\s*08:10$")
    )


def test_type_skipped(phone):
    phone.rate_symptoms(bloating=1)
    expect(phone.entries).to_contain_text("No pain, mild bloating, no urgency")
    expect(phone.entries).not_to_contain_text("bowel movement")


def test_page_opened(phone):
    phone.open_gut_check()
    phone.open_gp_page()
    page = phone.page.get_by_role("main")
    expect(page).to_contain_text("Contact a GP")
    for sign in ("blood in your stool", "weight loss", "a lasting change in your bowel habit"):
        expect(page.get_by_role("listitem").filter(has_text=sign)).to_be_visible()
