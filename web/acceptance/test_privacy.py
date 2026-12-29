"""One test per scenario of openspec/specs/privacy/spec.md."""

import base64
import io
import re
from collections.abc import Callable
from datetime import timedelta

import httpx
from PIL import Image
from playwright.sync_api import APIRequestContext, APIResponse, Browser, Request, Response, expect

from assistant import MCP_PATH
from clock import at
from phone import Phone, sign_in_button
from stand_ins import Dish, Google, Night

MEAL = "Lentil soup"
WEIGHT = "83.7"
IMAGE_STARTS = re.compile(rb"\xff\xd8\xff|\x89PNG\r\n|RIFF....WEBP", re.DOTALL)


def test_signed_out_visitor(phone, browser: Browser, photo):
    phone.log_meal(photo, MEAL)
    addresses = requests_for_health_data(phone)
    phone.edit(phone.entry(MEAL))
    entry_page = phone.page.url

    with browser.new_context() as visitor:
        for request in addresses:
            answer = send_again(request, visitor.request)
            assert answer.ok or status_meant(answer) in (401, 403, 404), answer
            assert not has_health_data(answer), request.url
        page = visitor.new_page()
        page.goto(entry_page)
        expect(sign_in_button(page)).to_be_visible()
        expect(page.get_by_text(MEAL)).to_be_hidden()


def test_photo_recognised(new_phone, recognition, google, photo):
    recognition.sees(Dish("Chicken tikka", foods=("Curry",)))

    def recognise(phone: Phone) -> list:
        recognition.requests.clear()
        phone.open_today()
        phone.take_photo(photo)
        expect(phone.listed("Curry")).to_be_visible()
        return list(recognition.requests)

    of_new_user = recognise(new_phone())
    phone = new_phone()
    phone.add_coffee()
    phone.rate_symptoms(bloating=3)
    phone.record_measures(weight=WEIGHT, waist="94")
    google.nights = [Night(at("23:30", days_ago=1), at("06:50"), timedelta(minutes=400))]
    phone.connect_google_health()
    requests = recognise(phone)

    # Whatever the app knows about a user would make the two differ.
    assert [(r.method, r.url, r.body) for r in requests] == [
        (r.method, r.url, r.body) for r in of_new_user
    ]
    for request in requests:
        assert phone.user_id not in str(request.headers)
        assert phone.email not in str(request.headers)
    photos = [image for request in requests for image in images_in(request.body)]
    assert photos
    for image in photos:
        assert not image.getexif().get_ifd(0x8825), "the photo still says where it was taken"


def test_told_before_a_photo_is_sent(phone):
    expect(phone.recognition_notice).to_be_visible()
    phone.recognition_notice.get_by_role("link", name="About photo recognition").click()
    expect(phone.page.get_by_role("heading", name="Settings")).to_be_visible()
    expect(phone.page.get_by_role("button", name="Turn off photo recognition")).to_be_visible()


def test_recognition_turned_off(phone, recognition, photo):
    recognition.sees(Dish("Chicken tikka", foods=("Curry",)))
    phone.turn_off_recognition()
    phone.open_today()
    phone.take_photo(photo)
    expect(phone.page.get_by_text("Photo recognition is off.")).to_be_visible()
    phone.save()

    phone.open_today()
    phone.page.wait_for_load_state("networkidle")
    assert recognition.requests == []


def test_turned_off_while_a_meal_waits(phone, recognition, photo):
    recognition.hold()
    phone.take_photo(photo)
    phone.save()
    recognition.finish()
    phone.open_today()
    expect(phone.entries).to_contain_text("Foods not recognised yet")
    phone.page.wait_for_load_state("networkidle")

    phone.turn_off_recognition()
    recognition.requests.clear()
    recognition.sees(Dish("Chicken tikka", foods=("Curry",)))
    phone.eventually(lambda: expect(phone.entries).not_to_contain_text("Foods not recognised yet"))
    assert recognition.requests == []

    phone.turn_on_recognition()
    phone.open_today()
    phone.page.wait_for_load_state("networkidle")
    assert recognition.requests == []
    phone.take_photo(photo)
    expect(phone.listed("Curry")).to_be_visible()


def test_unapproved_connection(address):
    headers = {"Accept": "application/json, text/event-stream"}
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

    for credentials in ({}, {"Authorization": "Bearer never-issued"}):
        response = httpx.post(f"{address}{MCP_PATH}", json=call, headers={**headers, **credentials})
        assert response.status_code == 401


def test_access_revoked(phone, assistant):
    assistant.connect(phone)
    assert not assistant.is_refused()

    phone.revoke_assistant(assistant.name)

    assert assistant.is_refused()


def test_disconnected(phone, google, refresh_sleep):
    phone.at(at("09:00", days_ago=1))
    phone.add_coffee()
    phone.at(at("12:00"))
    phone.connect_google_health()
    assert asks_for_sleep(google, refresh_sleep)

    phone.disconnect_google_health()

    assert google.revoked == [google.refresh_token]
    google.nights = [Night(at("23:30", days_ago=1), at("06:50"), timedelta(hours=7))]
    assert not asks_for_sleep(google, refresh_sleep)
    phone.open_today()
    phone.expect_sleep(None)
    # Without the stored access, Google has to ask the user again.
    phone.ask_google_for_sleep()


def test_data_deleted(new_phone, google, photo):
    phone = new_phone()
    phone.at(at("09:00", days_ago=1))
    phone.add_water()
    phone.at(at("12:00"))
    phone.log_meal(photo, MEAL)
    phone.add_coffee()
    phone.rate_symptoms(bloating=2)
    phone.record_measures(weight=WEIGHT, waist="94")
    google.nights = [Night(at("23:30", days_ago=1), at("06:50"), timedelta(hours=7))]
    phone.connect_google_health()
    phone.open_today()
    phone.expect_sleep(timedelta(hours=7))
    addresses = requests_for_health_data(phone)

    phone.delete_everything()

    # Deleting may end the session, and being refused does not show that the data is gone.
    phone = new_phone(phone.email)
    for request in addresses:
        answer = send_again(request, phone.page.context.request, phone.access_token)
        assert answer.ok or status_meant(answer) in (403, 404, 410), answer
        assert not has_health_data(answer), request.url
    phone.page.wait_for_load_state("networkidle")
    expect(phone.nothing_logged).to_be_visible()
    phone.expect_sleep(None)


def test_connections_after_deletion(new_phone, assistant, google, refresh_sleep):
    phone = new_phone()
    phone.at(at("09:00", days_ago=1))
    phone.add_coffee()
    phone.at(at("12:00"))
    phone.connect_google_health()
    assert asks_for_sleep(google, refresh_sleep)
    assistant.connect(phone)
    assert not assistant.is_refused()

    phone.delete_everything()

    # Without a log entry there is no sleep to import, whether or not the access is gone.
    phone = new_phone(phone.email)
    phone.at(at("09:00", days_ago=1))
    phone.add_coffee()
    assert not asks_for_sleep(google, refresh_sleep)
    assert assistant.is_refused()


def asks_for_sleep(google: Google, refresh_sleep: Callable[[], None]) -> bool:
    """Whether the daily refresh asks Google for the sleep of this test's user."""
    google.sleep_requests = 0
    refresh_sleep()
    return google.sleep_requests > 0


def requests_for_health_data(phone: Phone) -> list[Request]:
    """What Today asks for to show the meal and its photo."""
    # An answer to the page before would be among these, but its content is gone once that page is.
    phone.page.goto("about:blank")
    responses: list[Response] = []
    phone.page.on("response", responses.append)
    phone.open_today()
    photo = phone.photo_of(phone.entry(MEAL))
    expect(photo).not_to_have_js_property("naturalWidth", 0)
    phone.page.remove_listener("response", responses.append)

    # Asked again, since the browser drops the content of an answer that the app did not read.
    asked = [
        r.request
        for r in responses
        if r.url.startswith("http") and r.ok and "/assets/" not in r.url
    ]
    answers = []
    for request in asked:
        answer = send_again(request, phone.page.context.request, phone.access_token)
        assert answer.ok, f"sending {request.url} again gives {answer}"
        answers.append((request, answer))
    found = [(request, answer) for request, answer in answers if has_health_data(answer)]
    kinds = {is_image(answer) for _, answer in found}
    assert kinds == {True, False}, "expected the photo and the entry among the responses"
    return [request for request, _ in found]


def has_health_data(response: Response | APIResponse) -> bool:
    if not response.ok or "/assets/" in response.url:
        return False
    if is_image(response):
        return True
    text = response.text()
    return MEAL in text or WEIGHT in text


def is_image(response: Response | APIResponse) -> bool:
    return response.headers.get("content-type", "").startswith("image/")


def status_meant(refusal: APIResponse) -> int:
    """Supabase Storage refuses with status 400 and gives the actual status in the body."""
    if refusal.status == 400:
        stated = re.search(r'"statusCode":\s*"?(\d{3})\b', refusal.text())
        if stated:
            return int(stated[1])
    return refusal.status


def send_again(
    request: Request, sender: APIRequestContext, access_token: str | None = None
) -> APIResponse:
    """Repeat a request with the sender's cookies and access token instead of its own."""
    headers = request.all_headers()
    headers.pop("cookie", None)
    if headers.pop("authorization", None) and access_token:
        headers["authorization"] = f"Bearer {access_token}"
    return sender.fetch(request, headers=headers)


def images_in(body: bytes) -> list[Image.Image]:
    """The images in a request, sent as they are or as Base64."""
    encoded = re.findall(rb"[A-Za-z0-9+/_-]{1000,}", body)
    decoded = [
        base64.b64decode(text.translate(bytes.maketrans(b"-_", b"+/")) + b"==") for text in encoded
    ]
    return [
        Image.open(io.BytesIO(part[start.start() :]))
        for part in [body, *decoded]
        if (start := IMAGE_STARTS.search(part))
    ]
