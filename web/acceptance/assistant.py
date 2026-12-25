"""An AI assistant that uses the app's MCP server.

The spec does not say what the tools and their fields are called, so this file chooses. If the app
calls one differently, change it here, not in the tests.
"""

import asyncio
import queue
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import httpx
from mcp import Client
from mcp.client.oauth import BrowserAuth, OAuthError
from mcp.types import Tool

from phone import Phone, Suspect

NAME = "Test assistant"


class AccessRefused(Exception):
    """The server asked an assistant that was approved before to get approval again."""


@dataclass(frozen=True)
class Entry:
    kind: str
    at: datetime


@dataclass(frozen=True)
class Log:
    entries: set[Entry]
    ingredients: dict[str, str]
    """The status of each ingredient: "present" or "unconfirmed"."""
    symptoms: dict[date, str]
    """"rated" or "unrated" for each day."""
    sleep: dict[date, timedelta | str]
    """The time asleep in the night that ended each day, or "unknown"."""


class Assistant:
    def __init__(self, address: str) -> None:
        self._url = f"{address}/mcp"
        self._consent_urls: queue.Queue[str] = queue.Queue()
        self._approved = False
        self._refused = False
        self._auth = BrowserAuth(NAME, open_url=self._ask_for_consent)

    def connect(self, phone: Phone) -> None:
        """Ask for access, which the user approves on the phone."""
        assert httpx.post(self._url).status_code == 401, "the app offers no MCP server"
        with ThreadPoolExecutor() as background:
            connection = background.submit(self._ask, Client.list_tools)
            while not connection.done():
                try:
                    phone.approve_assistant(self._consent_urls.get(timeout=0.1))
                    break
                except queue.Empty:
                    continue
            connection.result()
        self._approved = True

    async def _ask_for_consent(self, url: str) -> None:
        if self._approved:
            self._refused = True
            raise AccessRefused
        self._consent_urls.put(url)

    def is_refused(self) -> bool:
        """Whether the server refuses this approved assistant's next request."""
        try:
            self.tools()
        except AccessRefused:
            return True
        return False

    def tools(self) -> list[Tool]:
        return self._ask(Client.list_tools).tools

    def read_log(self, first: date, last: date) -> Log:
        span = {"first_day": first.isoformat(), "last_day": last.isoformat()}
        log = self._call("read_log", span)
        return Log(
            entries={
                Entry(entry["kind"], datetime.fromisoformat(entry["at"]))
                for entry in log["entries"]
            },
            ingredients={
                ingredient["name"]: ingredient["status"]
                for entry in log["entries"]
                for ingredient in entry.get("ingredients", [])
            },
            symptoms={date.fromisoformat(day["date"]): day["symptoms"] for day in log["days"]},
            sleep={date.fromisoformat(day["date"]): time_asleep(day) for day in log["days"]},
        )

    def read_suspects(self) -> dict[str, Suspect]:
        return {
            suspect["name"]: Suspect(
                with_it=(suspect["with"]["bad_days"], suspect["with"]["days"]),
                without_it=(suspect["without"]["bad_days"], suspect["without"]["days"]),
                too_few_days=suspect["too_few_days"],
            )
            for suspect in self._call("read_suspects", {})["suspects"]
        }

    def _call(self, tool: str, arguments: dict[str, str]) -> dict:
        result = self._ask(lambda client: client.call_tool(tool, arguments))
        assert not result.is_error, result.content
        return result.structured_content

    def _ask[T](self, request: Callable[[Client], Awaitable[T]]) -> T:
        async def ask() -> T:
            async with asyncio.timeout(30), Client(self._url, auth=self._auth) as client:
                return await request(client)

        # Playwright runs an event loop in the main thread.
        with ThreadPoolExecutor() as background:
            try:
                return background.submit(asyncio.run, ask()).result()
            except OAuthError as error:
                if self._refused:
                    raise AccessRefused from error
                raise


def time_asleep(day: dict) -> timedelta | str:
    sleep = day["sleep"]
    return sleep if isinstance(sleep, str) else timedelta(minutes=sleep["minutes_asleep"])
