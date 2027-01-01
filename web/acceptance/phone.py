"""The user's phone: the web app, used through what it shows.

The spec does not say what buttons and labels are called, or how the app and its export word things,
so this file chooses. If the app does it differently, change it here, not in the tests.
"""

import html
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import Locator, Page, Route, expect

GOOGLE_CONSENT = re.compile(r"^https://accounts\.google\.com/")
SHORT_SLEEP = "Short sleep"
# How the export words a drink.
COFFEE = "Coffee"
WATER = "Water"


@dataclass(frozen=True)
class Suspect:
    """Counts are (bad days, days)."""

    with_it: tuple[int, int]
    without_it: tuple[int, int]
    too_few_days: bool


@dataclass(frozen=True)
class Export:
    """The file for a chat."""

    filename: str
    text: str

    def read_suspect(self, name: str) -> Suspect:
        """Reads a line worded as on the Suspects screen, such as "- Onion: 5 of 7 days with, …"."""
        line = re.search(rf"^\W*{name}\b.*days with.*$", self.text, re.MULTILINE)
        assert line, f"the export has no suspect {name}"
        return suspect_in(line[0])


def sleep_text(asleep: timedelta) -> str:
    minutes = asleep // timedelta(minutes=1)
    return f"{minutes // 60} h {minutes % 60} min"


def bloating_text(rating: int) -> str:
    """How the export words a rating."""
    return f"Bloating {rating}"


def sign_in_button(page: Page) -> Locator:
    return page.get_by_role("button", name="Sign in with Google")


def tap(control: Locator) -> None:
    expect(control).to_be_enabled()
    control.click()


def fill(field: Locator, value: str) -> None:
    expect(field).to_be_editable()
    field.fill(value)


class Phone:
    def __init__(
        self, page: Page, address: str, user_id: str, email: str, access_token: str
    ) -> None:
        self.page = page
        self.address = address
        self.user_id = user_id
        self.email = email
        self.access_token = access_token
        self.google_scopes: list[str] = []
        page.context.route(GOOGLE_CONSENT, self._google_consent)

    def at(self, now: datetime) -> None:
        """Open the Today screen with the phone's clock at this time."""
        self.page.clock.set_fixed_time(now)
        self.open_today()

    def open_today(self) -> None:
        self.page.goto(self.address)
        expect(self.page.get_by_role("heading", name="Today")).to_be_visible()
        expect(self.nothing_logged.or_(self.entries).first).to_be_visible()

    def eventually(self, check: Callable[[], None]) -> None:
        """Reopen Today until the check holds, for what the app does in the background."""
        deadline = time.monotonic() + 20
        while True:
            self.open_today()
            try:
                return check()
            except AssertionError:
                if time.monotonic() > deadline:
                    raise

    # Today

    @property
    def photo_notice(self) -> Locator:
        return self.page.get_by_text("Meal photos go to an outside AI service")

    def open_photo_settings(self) -> None:
        """From the notice."""
        tap(self.page.get_by_role("link", name="Photo recognition settings"))
        expect(self._turn_off_recognition).to_be_visible()

    @property
    def nothing_logged(self) -> Locator:
        return self.page.get_by_text("Nothing logged yet.")

    @property
    def entries(self) -> Locator:
        return self.page.get_by_role("article")

    def entry(self, name: str) -> Locator:
        return self.entries.filter(has_text=name)

    @property
    def coffees(self) -> Locator:
        """The day's number of coffees."""
        return self.page.get_by_role("status", name="Coffees")

    @property
    def water(self) -> Locator:
        """The day's litres of water."""
        return self.page.get_by_role("status", name="Water")

    def expect_sleep(self, asleep: timedelta | None) -> None:
        """Expect this time asleep in the night that ended this day. None is unknown."""
        text = "Unknown" if asleep is None else sleep_text(asleep)
        expect(self.page.get_by_role("status", name="Sleep")).to_have_text(text)

    @property
    def reconnect_google_health(self) -> Locator:
        return self.page.get_by_role("button", name="Reconnect Google Health")

    def add_coffee(self) -> None:
        with self._one_more_entry():
            tap(self.page.get_by_role("button", name="Add coffee"))

    def add_water(self) -> None:
        with self._one_more_entry():
            tap(self.page.get_by_role("button", name="Add water"))

    def undo_coffee(self) -> None:
        self._undo("Undo coffee")

    def undo_water(self) -> None:
        self._undo("Undo water")

    def _undo(self, label: str) -> None:
        button = self.page.get_by_role("button", name=label)
        tap(button)
        # It is disabled until the log shows the result.
        expect(button).to_be_enabled()

    def rate_symptoms(self, *, bloating: int) -> None:
        with self._one_more_entry():
            self.open_gut_check()
            for symptom, rating in {"Pain": 0, "Bloating": bloating, "Urgency": 0}.items():
                self.rate(symptom, rating)
            self.save()

    def open_gut_check(self) -> None:
        tap(self.page.get_by_role("link", name="Gut check"))
        expect(self.page.get_by_role("heading", name="Gut check")).to_be_visible()

    def rate(self, symptom: str, rating: int) -> None:
        ratings = self.page.get_by_role("radiogroup", name=symptom)
        tap(ratings.get_by_role("radio", name=str(rating)))

    def pick_stool_type(self, stool_type: int) -> None:
        types = self.page.get_by_role("radiogroup", name="Bowel movement")
        tap(types.get_by_role("radio", name=f"Type {stool_type}"))

    def open_gp_page(self) -> None:
        """From the gut check."""
        tap(self.page.get_by_role("link", name="When to see a GP"))
        expect(self.page.get_by_role("heading", name="When to see a GP")).to_be_visible()

    @property
    def check_in_due(self) -> Locator:
        return self.page.get_by_role("link", name="Weekly check-in due")

    def open_check_in(self) -> None:
        tap(self.page.get_by_role("link", name="Weekly check-in"))
        expect(self.page.get_by_role("heading", name="Weekly check-in")).to_be_visible()

    def record_measures(self, *, weight: str, waist: str | None) -> None:
        """A waist of None is skipped."""
        with self._one_more_entry():
            self.open_check_in()
            fill(self.weight, weight)
            if waist is None:
                tap(self.page.get_by_role("button", name="Skip waist"))
            else:
                fill(self.waist, waist)
            self.save()

    # The weekly check-in

    @property
    def weight(self) -> Locator:
        return self.page.get_by_role("spinbutton", name="Weight")

    @property
    def waist(self) -> Locator:
        return self.page.get_by_role("spinbutton", name="Waist")

    def trend(self, measure: str) -> Locator:
        """The line of a measure, whose label lists its dates and values."""
        return self.page.get_by_role("img", name=measure)

    def trend_date(self, day: date) -> str:
        """A date as this browser words it: Python and browsers shorten September differently."""
        return self.page.evaluate(
            "day => new Date(day).toLocaleDateString('en-GB',"
            " {day: 'numeric', month: 'short', timeZone: 'UTC'})",
            day.isoformat(),
        )

    @property
    def gp_suggestion(self) -> Locator:
        return self.page.get_by_text("contact a GP")

    def log_meal(
        self,
        photo: Path,
        name: str,
        *,
        foods: tuple[str, ...] = (),
        ingredients: tuple[str, ...] = (),
    ) -> None:
        """Log a meal by hand, as when recognition is unavailable."""
        with self._one_more_entry():
            self.take_photo(photo)
            fill(self.page.get_by_role("textbox", name="Name"), name)
            for food in foods:
                self.add_food(food)
            for ingredient in ingredients:
                self.add_ingredient(ingredient)
            self.save()

    @contextmanager
    def _one_more_entry(self) -> Iterator[None]:
        """Do what logs one entry from the Today screen, and wait until the log shows it."""
        before = self.entries.count()
        yield
        expect(self.entries).to_have_count(before + 1)

    # The form of a meal, new or saved

    def take_photo(self, photo: Path) -> None:
        self._pick("Take photo", photo)

    def choose_photo(self, photo: Path) -> None:
        self._pick("Choose photo", photo)

    def _pick(self, label: str, photo: Path) -> None:
        picker = self.page.get_by_label(label)
        expect(picker).to_be_attached()
        picker.set_input_files(photo)

    def edit(self, entry: Locator) -> None:
        tap(entry.get_by_role("button", name="Edit"))
        expect(self._save_button).to_be_visible()

    def listed(self, item: str) -> Locator:
        """A food or ingredient in the form, by the button that removes it."""
        return self.page.get_by_role("button", name=f"Remove {item}", exact=True)

    def add_food(self, food: str) -> None:
        self._add("Add food", food)

    def add_ingredient(self, ingredient: str) -> None:
        self._add("Add ingredient", ingredient)

    def _add(self, label: str, item: str) -> None:
        field = self.page.get_by_role("textbox", name=label)
        fill(field, item)
        field.press("Enter")
        expect(self.listed(item)).to_be_visible()

    def remove(self, item: str) -> None:
        tap(self.listed(item))
        expect(self.listed(item)).to_be_hidden()

    def set_time_eaten(self, eaten: datetime) -> None:
        fill(self.page.get_by_label("Eaten at"), f"{eaten:%Y-%m-%dT%H:%M}")

    def hidden_ingredient(self, ingredient: str) -> Locator:
        """The question whether the meal contains an ingredient the photo cannot show."""
        return self.page.get_by_role("group", name=f"{ingredient}?")

    def confirm(self, ingredient: str) -> None:
        tap(self.hidden_ingredient(ingredient).get_by_role("button", name="Yes"))

    @property
    def _save_button(self) -> Locator:
        return self.page.get_by_role("button", name="Save", exact=True)

    def save(self) -> None:
        """Save the form, which returns to Today."""
        tap(self._save_button)
        expect(self.page.get_by_role("heading", name="Today")).to_be_visible()

    @property
    def recognition_is_off(self) -> Locator:
        """In the form of a new meal, and in Settings."""
        return self.page.get_by_text("Photo recognition is off. Add foods by hand.")

    # A saved meal in the log

    @staticmethod
    def photo_of(entry: Locator) -> Locator:
        return entry.get_by_role("img")

    @staticmethod
    def not_checked(entry: Locator) -> Locator:
        return entry.get_by_text("Not checked")

    @staticmethod
    def unconfirmed(entry: Locator, ingredient: str) -> Locator:
        return entry.get_by_text(f"{ingredient} (unconfirmed)", exact=True)

    @staticmethod
    def accept_foods(entry: Locator) -> None:
        tap(entry.get_by_role("button", name="Looks right"))

    # Suspects

    def open_suspects(self) -> None:
        tap(self.page.get_by_role("link", name="Suspects"))
        expect(self.page.get_by_role("heading", name="Suspects")).to_be_visible()

    def suspect(self, name: str) -> Locator:
        return self.page.get_by_role("article", name=name, exact=True)

    def read_suspect(self, name: str) -> Suspect:
        """Reads "Onion: 5 of 7 days with, 5 of 21 days without", and whether days are too few."""
        suspect = self.suspect(name)
        expect(suspect).to_contain_text(re.compile(r"\d+ of \d+ days with(?!out)"))
        return suspect_in(suspect.inner_text())

    # Settings

    def open_settings(self) -> None:
        self.open_today()
        tap(self.page.get_by_role("link", name="Settings", exact=True))
        expect(self.page.get_by_role("heading", name="Settings")).to_be_visible()

    def turn_recognition_off(self) -> None:
        self.open_settings()
        tap(self._turn_off_recognition)
        expect(self._turn_on_recognition).to_be_enabled()

    def turn_recognition_on(self) -> None:
        self.open_settings()
        tap(self._turn_on_recognition)
        expect(self._turn_off_recognition).to_be_enabled()

    @property
    def _turn_off_recognition(self) -> Locator:
        return self.page.get_by_role("button", name="Turn off photo recognition")

    @property
    def _turn_on_recognition(self) -> Locator:
        return self.page.get_by_role("button", name="Turn on photo recognition")

    def ask_google_for_sleep(self) -> None:
        """Go as far as Google's consent screen."""
        self.open_settings()
        tap(self._connect_button)
        expect(self.page.get_by_role("heading", name="Google consent")).to_be_visible()

    def connect_google_health(self) -> None:
        self.ask_google_for_sleep()
        self.allow_google_health()

    def allow_google_health(self) -> None:
        tap(self.page.get_by_role("link", name="Allow"))
        expect(self._disconnect_button).to_be_visible()

    def disconnect_google_health(self) -> None:
        self.open_settings()
        tap(self._disconnect_button)
        expect(self._connect_button).to_be_visible()

    @property
    def _connect_button(self) -> Locator:
        return self.page.get_by_role("button", name="Connect Google Health", exact=True)

    @property
    def _disconnect_button(self) -> Locator:
        return self.page.get_by_role("button", name="Disconnect Google Health")

    def _google_consent(self, route: Route) -> None:
        """Stands in for Google's consent screen, which returns to the app with a code."""
        asked = parse_qs(urlsplit(route.request.url).query)
        self.google_scopes = asked["scope"][0].split()
        answer = {"code": "google-code", "scope": asked["scope"][0]}
        if "state" in asked:
            answer["state"] = asked["state"][0]
        back = f"{asked['redirect_uri'][0]}?{urlencode(answer)}"
        page = f'<h1>Google consent</h1><a href="{html.escape(back)}">Allow</a>'
        route.fulfill(content_type="text/html", body=page)

    def approve_assistant(self, consent_url: str) -> None:
        self.page.goto(consent_url)
        tap(self.page.get_by_role("button", name="Approve"))

    def revoke_assistant(self, name: str) -> None:
        self.open_settings()
        revoke = self.page.get_by_role("button", name=f"Revoke {name}")
        tap(revoke)
        expect(revoke).to_be_hidden()

    def export_for_chat(self, first: date, last: date) -> Export:
        self.open_settings()
        fill(self.page.get_by_label("From"), first.isoformat())
        fill(self.page.get_by_label("To", exact=True), last.isoformat())
        export = self.page.get_by_role("button", name="Export for chat")
        expect(export).to_be_enabled()
        with self.page.expect_download() as download:
            export.click()
        file = download.value
        return Export(file.suggested_filename, Path(file.path()).read_text(encoding="utf-8"))

    def delete_everything(self) -> None:
        self.open_settings()
        delete = self.page.get_by_role("button", name="Delete everything")
        tap(delete)
        tap(self.page.get_by_role("dialog").get_by_role("button", name="Delete everything"))
        expect(self.page.get_by_text("Everything was deleted.")).to_be_visible(timeout=20_000)


def suspect_in(text: str) -> Suspect:
    return Suspect(
        with_it=counts(text, "with(?!out)"),
        without_it=counts(text, "without"),
        too_few_days="too few days" in text.lower(),
    )


def counts(text: str, side: str) -> tuple[int, int]:
    bad, days = re.search(rf"(\d+) of (\d+) days {side}", text).groups()
    return int(bad), int(days)
