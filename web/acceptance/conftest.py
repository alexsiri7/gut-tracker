import contextlib
import json
import os
import socket
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import psycopg
import pytest
from PIL import Image
from playwright.sync_api import Browser, ConsoleMessage, expect, sync_playwright

from assistant import Assistant
from clock import TIME_ZONE, at
from phone import Phone
from stand_ins import CLIENT_ID, CLIENT_SECRET, NOT_FOUND, Google, Internet, Recognition

WEB = Path(__file__).parents[1]
BACKEND = WEB / "backend"
FRONTEND = WEB / "frontend/dist"
START_APP = """
import socket
import sys
from pathlib import Path
import uvicorn
from main import create_app
server = uvicorn.Server(uvicorn.Config(create_app(Path(sys.argv[1])), log_level="warning"))
server.run(sockets=[socket.socket(fileno=int(sys.argv[2]))])
"""

expect.set_options(timeout=5_000)


@pytest.fixture(scope="session")
def supabase() -> Iterator[httpx.Client]:
    """The local Supabase stack (see README.md)."""
    headers = {"apikey": os.environ["PUBLISHABLE_KEY"]}
    with httpx.Client(base_url=os.environ["API_URL"], headers=headers, timeout=60) as client:
        yield client


@pytest.fixture(scope="session")
def all_internet(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Internet]:
    internet = Internet(tmp_path_factory.mktemp("internet"))
    yield internet
    internet.close()


@pytest.fixture(autouse=True)
def internet(all_internet: Internet) -> Iterator[Internet]:
    yield all_internet
    errors = all_internet.errors
    all_internet.reset()
    if errors:
        raise ExceptionGroup("a stand-in failed", errors)


@pytest.fixture
def google(internet: Internet) -> Google:
    return internet.google


@pytest.fixture
def recognition(internet: Internet) -> Recognition:
    return internet.recognition


@pytest.fixture(scope="session")
def address(all_internet: Internet) -> Iterator[str]:
    """The app, as its image runs it. What it needs to know of outside services goes in here."""
    if not FRONTEND.is_dir():
        pytest.exit("Build the frontend first: npm run build in web/frontend", returncode=1)
    environment = {
        **os.environ,
        "SUPABASE_URL": os.environ["API_URL"],
        "SUPABASE_PUBLISHABLE_KEY": os.environ["PUBLISHABLE_KEY"],
        "GOOGLE_HEALTH_CLIENT_ID": CLIENT_ID,
        "GOOGLE_HEALTH_CLIENT_SECRET": CLIENT_SECRET,
        "REQUESTY_API_KEY": "key",
        "ALLOWED_EMAILS": "@example.com",
        "HTTPS_PROXY": all_internet.address,
        "SSL_CERT_FILE": str(all_internet.certificate),
    }
    # The app inherits the socket, so no other worker can take the port in between.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        app = subprocess.Popen(
            [BACKEND / ".venv/bin/python", "-c", START_APP, FRONTEND, str(listener.fileno())],
            cwd=BACKEND,
            env=environment,
            pass_fds=[listener.fileno()],
        )
    address = f"http://127.0.0.1:{port}"
    try:
        wait_until_up(app, address)
        yield address
    finally:
        app.terminate()
        try:
            app.wait(timeout=10)
        except subprocess.TimeoutExpired:
            app.kill()
            app.wait()


def wait_until_up(app: subprocess.Popen, address: str) -> None:
    deadline = time.monotonic() + 30
    while True:
        try:
            httpx.get(f"{address}/healthz").raise_for_status()
            return
        except httpx.HTTPError:
            if app.poll() is not None or time.monotonic() > deadline:
                raise
            time.sleep(0.1)


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        yield browser


@pytest.fixture
def new_phone(browser: Browser, address: str, supabase: httpx.Client) -> Iterator[Callable]:
    """Makes the phone of a new user, signed in, on the Today screen at noon.

    Given the email of an earlier user, that user signs in again. As with Google sign-in, that makes
    a new account if theirs is gone.
    """
    contexts = []
    blocked = []

    def note_blocked(message: ConsoleMessage) -> None:
        if "Content Security Policy" in message.text:
            blocked.append(message.text)

    def make(email: str | None = None, time_zone: ZoneInfo = TIME_ZONE) -> Phone:
        email = email or f"{uuid.uuid4()}@example.com"
        account = {"email": email, "password": "password-1"}
        response = supabase.post("/auth/v1/signup", json=account)
        if response.status_code == 422:  # The account exists.
            response = supabase.post("/auth/v1/token?grant_type=password", json=account)
        session = response.raise_for_status()
        # Google sign-in needs a real Google account, so the session goes where Supabase keeps it.
        stored = {"name": f"sb-{supabase.base_url.host.split('.')[0]}-auth-token"}
        stored["value"] = session.text
        context = browser.new_context(
            locale="en-GB",
            timezone_id=str(time_zone),
            storage_state={
                "cookies": [],
                "origins": [{"origin": address, "localStorage": [stored]}],
            },
        )
        context.on("console", note_blocked)
        contexts.append(context)
        user_id, access_token = session.json()["user"]["id"], session.json()["access_token"]
        phone = Phone(context.new_page(), address, user_id, email, access_token)
        try:
            phone.at(at("12:00"))
        except AssertionError as error:
            # This works today, so it must not count as an expected failure.
            raise RuntimeError("the app does not open on Today for a signed-in user") from error
        return phone

    yield make
    for context in contexts:
        context.close()
    # The app may show nothing wrong when the browser refuses it something.
    assert not blocked


@pytest.fixture
def phone(new_phone: Callable[[], Phone]) -> Phone:
    return new_phone()


@pytest.fixture
def assistant(address: str) -> Assistant:
    return Assistant(address)


@pytest.fixture(scope="session")
def refresh_job() -> str:
    """The command that Postgres runs every hour, with the secrets it needs."""
    secrets = {
        "gut-tracker-google-health-client-id": CLIENT_ID,
        "gut-tracker-google-health-client-secret": CLIENT_SECRET,
    }
    with psycopg.connect(os.environ["DB_URL"]) as db:
        # The tests run the command. The stack's own runs would call the real Google.
        jobs = db.execute(
            "select command, cron.alter_job(jobid, active := false) from cron.job"
            " where jobname = 'gut-tracker-refresh-sleep'"
        ).fetchall()
    for name, value in secrets.items():
        with (
            # Another worker, or an earlier run, may have stored it.
            contextlib.suppress(psycopg.errors.UniqueViolation),
            psycopg.connect(os.environ["DB_URL"]) as db,
        ):
            db.execute("select vault.create_secret(%s, %s)", (value, name))
    [(command, _)] = jobs
    return command


@pytest.fixture
def refresh_sleep(all_internet: Internet, refresh_job: str) -> Callable[[], None]:
    """Runs the app's hourly sleep refresh to its end, without the user opening the app."""

    def refresh() -> None:
        with psycopg.connect(os.environ["DB_URL"], autocommit=True) as db:
            # Version 1.6 of the extension ignores `set http.curlopt_proxy`.
            db.execute(
                "select extensions.http_set_curlopt('CURLOPT_PROXY', %s),"
                " extensions.http_set_curlopt('CURLOPT_CAINFO', %s)",
                (all_internet.address, str(all_internet.certificate)),
            )
            unknown = "https://health.googleapis.com/none"
            query = "select content from extensions.http_get(%s)"
            if db.execute(query, (unknown,)).fetchone() != (json.dumps(NOT_FOUND),):
                raise RuntimeError("the refresh would call the real Google")
            db.execute(refresh_job)

    return refresh


@pytest.fixture(scope="session")
def photo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A photo as a phone takes it, with the place in its EXIF data."""
    image = Image.effect_noise((640, 480), 60).convert("RGB")
    exif = image.getexif()
    gps = exif.get_ifd(0x8825)
    gps.update({1: "N", 2: (51.0, 30.0, 26.0), 3: "W", 4: (0.0, 7.0, 39.0)})
    path = tmp_path_factory.mktemp("photos") / "meal.jpg"
    image.save(path, exif=exif)
    if not Image.open(path).getexif().get_ifd(0x8825):
        raise RuntimeError("the photo does not say where it was taken")
    return path
