"""One test per scenario of openspec/specs/privacy/spec.md."""

import base64
import io
import re
from datetime import timedelta

import httpx
import pytest
from PIL import Image
from playwright.sync_api import Browser, Request, Response, expect

from clock import at
from phone import Phone
from stand_ins import Dish, Night

MEAL = "Lentil soup"
WEIGHT = "83.7"
IMAGE_STARTS = re.compile(rb"\xff\xd8\xff|\x89PNG\r\n|RIFF....WEBP", re.DOTALL)


@pytest.mark.xfail(raises=AssertionError, reason="#7")
def test_signed_out_visitor(phone, browser: Browser, photo):
    phone.log_meal(photo, MEAL)
    addresses = requests_for_health_data(phone)
    phone.edit(phone.entry(MEAL))
    entry_page = phone.page.url

    for request in addresses:
        assert not has_health_data(send_again(request, signed_in=False)), request.url
    with browser.new_context() as visitor:
        page = visitor.new_page()
        page.goto(entry_page)
        expect(page.get_by_role("button", name="Sign in with Google")).to_be_visible()
        expect(page.get_by_text(MEAL)).to_be_hidden()


@pytest.mark.xfail(raises=AssertionError, reason="#8 and #9")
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


@pytest.mark.xfail(raises=AssertionError, reason="#11")
def test_unapproved_connection(address):
    headers = {"Accept": "application/json, text/event-stream"}
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

    response = httpx.post(f"{address}/mcp", json=call, headers=headers)

    assert response.status_code == 401


@pytest.mark.xfail(raises=AssertionError, reason="#11")
def test_access_revoked(phone, assistant):
    assistant.connect(phone)
    assert not assistant.is_refused()

    phone.revoke_assistant("Test assistant")

    assert assistant.is_refused()


@pytest.mark.xfail(raises=AssertionError, reason="#9")
def test_disconnected(phone, google, refresh_sleep):
    google.nights = [Night(at("23:30", days_ago=2), at("06:50", days_ago=1), timedelta(hours=7))]
    phone.connect_google_health()

    phone.disconnect_google_health()

    assert_no_more_sleep(google, refresh_sleep)
    phone.open_today()
    expect(phone.sleep).to_have_text("Unknown")
    # Without the stored access, Google has to ask the user again.
    phone.ask_google_for_sleep()


@pytest.mark.xfail(raises=AssertionError, reason="#12")
def test_data_deleted(phone, google, photo):
    phone.log_meal(photo, MEAL)
    phone.add_coffee()
    phone.rate_symptoms(bloating=2)
    phone.record_measures(weight=WEIGHT, waist="94")
    google.nights = [Night(at("23:30", days_ago=1), at("06:50"), timedelta(hours=7))]
    phone.connect_google_health()
    phone.open_today()
    expect(phone.sleep).to_have_text("7 h 0 min")
    addresses = requests_for_health_data(phone)

    phone.delete_everything()

    for request in addresses:
        assert not has_health_data(send_again(request, signed_in=True)), request.url
    phone.page.goto(phone.address)
    expect(phone.nothing_logged.or_(phone.sign_in)).to_be_visible()
    expect(phone.page.get_by_text("7 h 0 min")).to_be_hidden()


@pytest.mark.xfail(raises=AssertionError, reason="#12")
def test_connections_after_deletion(phone, assistant, google, refresh_sleep):
    phone.connect_google_health()
    assistant.connect(phone)
    assert not assistant.is_refused()

    phone.delete_everything()

    assert_no_more_sleep(google, refresh_sleep)
    assert assistant.is_refused()


def assert_no_more_sleep(google, refresh_sleep) -> None:
    google.nights.append(Night(at("23:30", days_ago=1), at("06:50"), timedelta(hours=7)))
    google.sleep_requests = 0
    refresh_sleep()
    assert google.sleep_requests == 0


def requests_for_health_data(phone: Phone) -> list[Request]:
    """What Today asks for to show the meal and its photo."""
    responses: list[Response] = []
    phone.page.on("response", responses.append)
    phone.open_today()
    photo = phone.photo_of(phone.entry(MEAL))
    expect(photo).not_to_have_js_property("naturalWidth", 0)
    phone.page.remove_listener("response", responses.append)

    found = [r for r in responses if r.url.startswith("http") and has_health_data(r)]
    kinds = {is_image(r) for r in found}
    assert kinds == {True, False}, "expected the photo and the entry among the responses"
    return [r.request for r in found]


def has_health_data(response: Response | httpx.Response) -> bool:
    if not response_ok(response) or "/assets/" in str(response.url):
        return False
    if is_image(response):
        return True
    text = response.text if isinstance(response, httpx.Response) else response.text()
    return MEAL in text or WEIGHT in text


def response_ok(response: Response | httpx.Response) -> bool:
    return response.is_success if isinstance(response, httpx.Response) else response.ok


def is_image(response: Response | httpx.Response) -> bool:
    return response.headers.get("content-type", "").startswith("image/")


def send_again(request: Request, *, signed_in: bool) -> httpx.Response:
    session = () if signed_in else ("authorization", "cookie")
    connection = ("host", "content-length", "accept-encoding")
    headers = {k: v for k, v in request.all_headers().items() if k not in session + connection}
    headers = {k: v for k, v in headers.items() if not k.startswith(":")}
    return httpx.request(
        request.method, request.url, headers=headers, content=request.post_data_buffer
    )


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
