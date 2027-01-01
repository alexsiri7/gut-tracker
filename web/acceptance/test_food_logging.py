"""Tests for scenarios of openspec/specs/food-logging/spec.md, and some of saving by hand."""

import io
import re

from PIL import Image
from playwright.sync_api import expect

from clock import at
from stand_ins import Dish

CURRY = Dish("Chicken tikka", foods=("Curry", "Rice", "Milk"), visible=("Onion",))
PASTA = Dish("Pasta al pomodoro", foods=("Spaghetti",), hidden=("Garlic",))


def test_meal_photographed(phone, recognition, photo):
    recognition.sees(CURRY)
    phone.at(at("12:35"))
    phone.take_photo(photo)
    expect(phone.listed("Curry")).to_be_visible()
    phone.save()

    phone.open_today()
    meal = phone.entry("Chicken tikka")
    for shown in ("Curry", "Rice", "Milk", "12:35"):
        expect(meal).to_contain_text(shown)
    expect(phone.photo_of(meal)).not_to_have_js_property("naturalWidth", 0)


def test_earlier_photo_chosen(phone, photo):
    phone.at(at("12:35"))
    phone.choose_photo(photo)
    phone.set_time_eaten(at("08:05"))
    phone.save()

    phone.open_today()
    expect(phone.entries).to_have_count(1)
    expect(phone.entries).to_contain_text("08:05")
    expect(phone.entries).not_to_contain_text("12:35")


def test_several_foods_in_one_photo(phone, recognition, photo):
    recognition.sees(CURRY)
    phone.take_photo(photo)
    for food in ("Curry", "Rice", "Milk"):
        expect(phone.listed(food)).to_be_visible()


def test_wrong_suggestion(phone, recognition, photo):
    recognition.sees(CURRY)
    phone.take_photo(photo)
    phone.remove("Milk")
    phone.remove("Onion")
    phone.save()

    phone.open_today()
    meal = phone.entry("Chicken tikka")
    expect(meal).to_contain_text("Rice")
    expect(meal).not_to_contain_text("Milk")
    expect(meal).not_to_contain_text("Onion")


def test_corrected_later(phone, photo):
    phone.rate_symptoms(bloating=2)
    phone.log_meal(photo, "Soup", foods=("Leek soup",), ingredients=("Onion",))
    phone.open_suspects()
    expect(phone.suspect("Onion")).to_be_visible()

    phone.open_today()
    phone.edit(phone.entry("Soup"))
    phone.remove("Leek soup")
    phone.add_food("Mushroom soup")
    phone.remove("Onion")
    phone.add_ingredient("Cream")
    phone.save()

    phone.open_today()
    meal = phone.entry("Mushroom soup")
    expect(meal).to_contain_text("Cream")
    expect(meal).not_to_contain_text("Leek soup")
    expect(meal).not_to_contain_text("Onion")
    phone.open_suspects()
    expect(phone.suspect("Cream")).to_be_visible()
    expect(phone.suspect("Onion")).to_be_hidden()


def test_saved_before_recognition_ends(phone, recognition, photo):
    recognition.sees(CURRY)
    recognition.hold()
    phone.at(at("12:35"))
    phone.take_photo(photo)
    phone.save()

    phone.open_today()
    meal = phone.entries
    expect(meal).to_have_count(1)
    expect(meal).to_contain_text("12:35")
    expect(phone.photo_of(meal)).not_to_have_js_property("naturalWidth", 0)
    expect(meal).not_to_contain_text("Curry")

    recognition.finish()

    def foods_filled_in():
        for food in ("Curry", "Rice", "Milk"):
            expect(meal).to_contain_text(food)
        expect(phone.not_checked(meal)).to_be_visible()

    phone.eventually(foods_filled_in)


def test_name_and_portion_filled_in_later_are_not_checked(phone, recognition, photo):
    recognition.sees(Dish("Oat bowl", portion="large", foods=("Oats",)))
    recognition.hold()
    phone.take_photo(photo)
    phone.add_food("Oats")
    phone.save()
    recognition.finish()

    meal = phone.entries

    def marked():
        expect(meal).to_contain_text("Oat bowl")
        expect(phone.not_checked(meal)).to_be_visible()

    phone.eventually(marked)

    phone.accept_foods(meal)
    expect(phone.not_checked(meal)).to_be_hidden()
    phone.open_today()
    expect(meal).to_contain_text("Oat bowl")
    expect(phone.not_checked(meal)).to_be_hidden()


def test_edited_before_recognition_ends(phone, recognition, photo):
    recognition.sees(CURRY)

    def edit_during_recognition():
        recognition.hold()
        phone.take_photo(photo)
        phone.add_food("Naan")
        phone.add_food("Rice")
        phone.remove("Rice")

    edit_during_recognition()
    phone.save()
    recognition.finish()

    def saved_edits_kept():
        expect(phone.entries).to_contain_text("Curry")
        expect(phone.entries).to_contain_text("Naan")
        expect(phone.entries).not_to_contain_text("Rice")

    phone.eventually(saved_edits_kept)

    edit_during_recognition()
    recognition.finish()
    expect(phone.listed("Curry")).to_be_visible()
    expect(phone.listed("Naan")).to_be_visible()
    expect(phone.listed("Rice")).to_be_hidden()


def test_shown_and_saved(phone, recognition, photo):
    recognition.sees(CURRY)
    phone.take_photo(photo)
    expect(phone.listed("Curry")).to_be_visible()
    phone.save()

    phone.open_today()
    meal = phone.entry("Chicken tikka")
    expect(meal).to_contain_text("Curry")
    expect(phone.not_checked(meal)).to_be_hidden()


def test_correct_result_accepted_later(phone, recognition, photo):
    recognition.sees(CURRY)
    recognition.hold()
    phone.take_photo(photo)
    phone.save()
    recognition.finish()
    meal = phone.entries
    phone.eventually(lambda: expect(phone.not_checked(meal)).to_be_visible())

    phone.accept_foods(meal)
    expect(phone.not_checked(meal)).to_be_hidden()
    phone.open_today()
    for food in ("Curry", "Rice", "Milk"):
        expect(meal).to_contain_text(food)
    expect(phone.not_checked(meal)).to_be_hidden()


def test_hidden_ingredient_confirmed(phone, recognition, photo):
    recognition.sees(PASTA)
    phone.take_photo(photo)
    phone.confirm("Garlic")
    phone.save()

    phone.open_today()
    meal = phone.entry("Pasta al pomodoro")
    expect(meal).to_contain_text("Garlic")
    expect(phone.unconfirmed(meal, "Garlic")).to_be_hidden()


def test_hidden_ingredient_unanswered(phone, recognition, photo):
    recognition.sees(PASTA)
    phone.take_photo(photo)
    expect(phone.hidden_ingredient("Garlic")).to_be_visible()
    phone.save()

    phone.open_today()
    meal = phone.entry("Pasta al pomodoro")
    expect(phone.unconfirmed(meal, "Garlic")).to_be_visible()


def test_recognised_after_an_outage(phone, recognition, photo):
    recognition.hold()
    phone.take_photo(photo)
    phone.save()
    recognition.finish()
    phone.open_today()
    expect(phone.entries).to_contain_text("Foods not recognised yet")

    recognition.sees(CURRY)
    phone.eventually(lambda: expect(phone.entry("Chicken tikka")).to_contain_text("Curry"))


def test_recognition_fails(phone, photo):
    phone.at(at("12:35"))
    phone.take_photo(photo)
    phone.save()

    phone.open_today()
    meal = phone.entries
    expect(meal).to_have_count(1)
    expect(meal).to_contain_text("12:35")
    expect(phone.photo_of(meal)).not_to_have_js_property("naturalWidth", 0)

    phone.edit(meal)
    phone.add_food("Porridge")
    phone.add_ingredient("Honey")
    phone.save()

    phone.open_today()
    expect(meal).to_contain_text("Porridge")
    expect(meal).to_contain_text("Honey")


def test_recognition_is_off(phone, recognition, photo):
    recognition.sees(CURRY)
    phone.turn_recognition_off()
    phone.open_today()
    sent = []
    phone.page.on("request", lambda request: sent.append(request.url))

    phone.take_photo(photo)
    expect(phone.recognition_is_off).to_be_visible()
    phone.add_food("Porridge")
    phone.save()

    phone.open_today()
    expect(phone.entries).to_contain_text("Porridge")
    expect(phone.photo_of(phone.entries)).not_to_have_js_property("naturalWidth", 0)
    assert recognition.requests == []
    assert not [url for url in sent if url.endswith("/api/recognitions")]


def test_saved_meal_corrected(phone, photo):
    """The part of "Corrected later" that shows in the log."""
    phone.log_meal(photo, "Soup", foods=("Leek soup",), ingredients=("Onion",))
    phone.edit(phone.entry("Soup"))
    phone.remove("Leek soup")
    phone.add_food("Mushroom soup")
    phone.remove("Onion")
    phone.add_ingredient("Cream")
    phone.set_time_eaten(at("08:05"))
    phone.save()

    phone.open_today()
    expect(phone.entries).to_have_count(1)
    for shown in ("Mushroom soup", "Cream", "08:05"):
        expect(phone.entries).to_contain_text(shown)
    for replaced in ("Leek soup", "Onion"):
        expect(phone.entries).not_to_contain_text(replaced)


def test_stored_photo(phone, tmp_path):
    """What is stored of a camera's photo is smaller, and does not say where it was taken."""
    taken = Image.effect_noise((4000, 3000), 60).convert("RGB")
    exif = taken.getexif()
    exif.get_ifd(0x8825).update({1: "N", 2: (51.0, 30.0, 26.0), 3: "W", 4: (0.0, 7.0, 39.0)})
    path = tmp_path / "camera.jpg"
    taken.save(path, exif=exif)
    assert Image.open(path).getexif().get_ifd(0x8825)

    with phone.page.expect_request(re.compile(r"/api/meals/[^/]+/photo$")) as upload:
        phone.log_meal(path, "Soup")
    session = {"Authorization": f"Bearer {phone.access_token}"}
    answer = phone.page.context.request.get(upload.value.url, headers=session)
    stored = Image.open(io.BytesIO(answer.body()))
    assert stored.size == (1600, 1200)
    assert not stored.getexif()


def test_photo_not_stored(phone, photo):
    phone.page.route("**/api/meals/*/photo", lambda route: route.fulfill(status=503))
    phone.take_photo(photo)
    phone.page.get_by_role("textbox", name="Name").fill("Soup")
    phone.page.get_by_role("button", name="Save", exact=True).click()
    expect(phone.page.get_by_role("alert")).to_contain_text("did not confirm")
    expect(phone.page.get_by_role("textbox", name="Name")).to_have_value("Soup")

    phone.open_today()
    expect(phone.nothing_logged).to_be_visible()
