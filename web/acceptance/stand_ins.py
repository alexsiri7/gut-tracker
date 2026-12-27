"""Stand-ins for the services outside the app: AI recognition and Google.

The app under test keeps its real addresses. Its outgoing HTTPS goes through `Internet`, a proxy
that answers as those services do.
"""

import json
import re
import ssl
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import trustme


@dataclass(frozen=True)
class Request:
    method: str
    url: str
    headers: dict[str, str]
    body: bytes


@dataclass(frozen=True)
class Reply:
    status: int
    body: dict


@dataclass(frozen=True)
class Dish:
    """What a photo shows. `hidden` ingredients are likely, but a photo cannot show them."""

    name: str
    foods: tuple[str, ...]
    portion: str = "medium"
    visible: tuple[str, ...] = ()
    hidden: tuple[str, ...] = ()


class Recognition:
    """The AI recognition service. It is unavailable until a test says what the photo shows."""

    def __init__(self) -> None:
        self.requests: list[Request] = []
        self._dish: Dish | None = None
        self._finished = threading.Event()
        self._finished.set()

    def sees(self, dish: Dish) -> None:
        self._dish = dish

    def hold(self) -> None:
        """Keep recognition running until `finish`."""
        self._finished.clear()

    def finish(self) -> None:
        self._finished.set()

    def answer(self, request: Request) -> Reply:
        self.requests.append(request)
        self._finished.wait()
        if self._dish is None:
            return Reply(503, {"error": "unavailable"})
        return self.reply(self._dish)

    def reply(self, dish: Dish) -> Reply:
        """The chat completion of the model that the app asks through Requesty."""
        answer = {
            "name": dish.name,
            "portion": dish.portion,
            "foods": [food for food in dish.foods if food not in ("Coffee", "Water")],
            "coffees": dish.foods.count("Coffee"),
            "glasses_of_water": dish.foods.count("Water"),
            "visible_ingredients": dish.visible,
            "hidden_ingredients": dish.hidden,
        }
        message = {"role": "assistant", "content": json.dumps(answer)}
        return Reply(200, {"choices": [{"message": message, "finish_reason": "stop"}]})


@dataclass(frozen=True)
class Night:
    fell_asleep: datetime
    woke_up: datetime
    asleep: timedelta


# https://developers.google.com/health/data-types/sleep: sleep is filtered by its end only.
# It gives at most this many sessions at once.
PAGE = 25
CLIENT_ID, CLIENT_SECRET = "id", "secret"
NOT_FOUND = {"error": {"code": 404, "status": "NOT_FOUND"}}
BOUND = re.compile(r'sleep\.interval\.(civil_)?end_time\s*(>=|<)\s*"([^"]+)"')


@dataclass
class Google:
    """Google's OAuth token service and the sleep data of the Google Health API."""

    nights: list[Night] = field(default_factory=list)
    refuses_access: bool = False
    # What it answers while something is wrong on its side, or with what the app may read.
    token_status: int = 200
    sleep_status: int = 200
    sleep_requests: int = 0
    revoked: list[str] = field(default_factory=list)
    # Users of other tests stay connected, with tokens this one does not know. For them Google is
    # unavailable for now: refusing them would end the connection of a test that still runs.
    access_token: str = field(default_factory=lambda: uuid.uuid4().hex)
    refresh_token: str = field(default_factory=lambda: uuid.uuid4().hex)

    def answer(self, request: Request) -> Reply:
        url = urlsplit(request.url)
        if (url.hostname, url.path) == ("oauth2.googleapis.com", "/revoke"):
            self.revoked += parse_qs(request.body.decode())["token"]
            return Reply(200, {})
        if (url.hostname, url.path) == ("oauth2.googleapis.com", "/token"):
            sent = parse_qs(request.body.decode())
            if sent.get("refresh_token", [self.refresh_token]) != [self.refresh_token]:
                return Reply(503, {"error": "temporarily_unavailable"})
            if self.token_status != 200:
                return Reply(self.token_status, {"error": "temporarily_unavailable"})
            if (sent["client_id"], sent["client_secret"]) != ([CLIENT_ID], [CLIENT_SECRET]):
                return Reply(401, {"error": "invalid_client"})
            if self.refuses_access:
                return Reply(400, {"error": "invalid_grant"})
            tokens = {"access_token": self.access_token, "refresh_token": self.refresh_token}
            return Reply(200, {**tokens, "expires_in": 3599, "token_type": "Bearer"})
        sleep = "/v4/users/me/dataTypes/sleep/dataPoints"
        if url.hostname == "health.googleapis.com" and url.path in (sleep, f"{sleep}:reconcile"):
            if request.headers.get("authorization") != f"Bearer {self.access_token}":
                return Reply(503, {"error": {"code": 503, "status": "UNAVAILABLE"}})
            self.sleep_requests += 1
            status = 401 if self.refuses_access else self.sleep_status
            if status != 200:
                return Reply(status, {"error": {"code": status}})
            return self._sleep(**{name: values[0] for name, values in parse_qs(url.query).items()})
        return Reply(404, NOT_FOUND)

    def _sleep(self, filter: str = "", pageSize: str = "25", pageToken: str = "0") -> Reply:
        if re.sub(r"\s+AND\s+|\s+", "", BOUND.sub("", filter)):
            return Reply(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT"}})
        bounds = BOUND.findall(filter)
        nights = [night for night in self.nights if all(within(night, *bound) for bound in bounds)]
        start = int(pageToken)
        end = start + min(int(pageSize), PAGE)
        page = {"dataPoints": [data_point(night) for night in nights[start:end]]}
        if end < len(nights):
            page["nextPageToken"] = str(end)
        return Reply(200, page)


def within(night: Night, civil: str, comparison: str, value: str) -> bool:
    bound = datetime.fromisoformat(value)
    end = night.woke_up.replace(tzinfo=None) if civil else night.woke_up
    return end >= bound if comparison == ">=" else end < bound


def data_point(night: Night) -> dict:
    name = f"users/me/dataTypes/sleep/dataPoints/{night.woke_up:%Y%m%d}"
    in_bed = night.woke_up - night.fell_asleep
    return {
        "name": name,
        "dataPointName": name,
        "sleep": {
            "interval": {
                "startTime": night.fell_asleep.isoformat(),
                "startUtcOffset": utc_offset(night.fell_asleep),
                "endTime": night.woke_up.isoformat(),
                "endUtcOffset": utc_offset(night.woke_up),
            },
            "type": "STAGES",
            "metadata": {"processed": True, "mainSleep": True, "stagesStatus": "SUCCEEDED"},
            "summary": {
                "minutesInSleepPeriod": minutes(in_bed),
                "minutesAsleep": minutes(night.asleep),
                "minutesAwake": minutes(in_bed - night.asleep),
            },
        },
    }


def minutes(duration: timedelta) -> str:
    return str(duration // timedelta(minutes=1))


def utc_offset(time: datetime) -> str:
    return f"{time.utcoffset().total_seconds():.0f}s"


class Internet:
    """An HTTPS proxy that sends Google's traffic to `google` and all other to `recognition`."""

    def __init__(self, folder: Path) -> None:
        self.google = Google()
        self.recognition = Recognition()
        self.errors: list[Exception] = []
        authority = trustme.CA()
        self.certificate = folder / "internet.pem"
        authority.cert_pem.write_to_path(self.certificate)
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), proxy_handler(authority, self.answer))
        self.address = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def reset(self) -> None:
        self.recognition.finish()
        self.google = Google()
        self.recognition = Recognition()
        self.errors = []

    def close(self) -> None:
        self._server.shutdown()

    def answer(self, request: Request) -> Reply:
        google = ("oauth2.googleapis.com", "health.googleapis.com")
        service = self.google if urlsplit(request.url).hostname in google else self.recognition
        try:
            return service.answer(request)
        except Exception as error:  # noqa: BLE001 - raised again when the test ends
            self.errors.append(error)
            return Reply(500, {"error": "the stand-in failed"})


def proxy_handler(
    authority: trustme.CA, answer: Callable[[Request], Reply]
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_CONNECT(self) -> None:
            host = self.path.rpartition(":")[0]
            self.send_response(200)
            self.end_headers()
            context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            authority.issue_cert(host).configure_cert(context)
            self.request = context.wrap_socket(self.request, server_side=True)
            self.origin = f"https://{host}"
            self.setup()
            self.close_connection = False

        def respond(self) -> None:
            body = self.read_body()
            headers = {name.lower(): value for name, value in self.headers.items()}
            reply = answer(Request(self.command, f"{self.origin}{self.path}", headers, body))
            content = json.dumps(reply.body).encode()
            self.send_response(reply.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def read_body(self) -> bytes:
            if self.headers.get("Transfer-Encoding", "").lower() != "chunked":
                return self.rfile.read(int(self.headers.get("Content-Length", 0)))
            body = b""
            while size := int(self.rfile.readline(), 16):
                body += self.rfile.read(size)
                self.rfile.readline()
            self.rfile.readline()
            return body

        do_GET = do_POST = do_PUT = respond

        def log_message(self, format: str, *args: object) -> None:
            pass

    return Handler
