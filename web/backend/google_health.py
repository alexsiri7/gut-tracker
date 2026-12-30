"""Google's OAuth and sleep data. The hourly refresh asks the same in supabase/migrations/."""

import logging
import re
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any

import httpx
from fastapi import Depends, Request

logger = logging.getLogger(__name__)

SLEEP = "https://health.googleapis.com/v4/users/me/dataTypes/sleep/dataPoints:reconcile"
ERROR_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")


def _error_codes(response: httpx.Response) -> list[str]:
    """Keep in sync with gut_tracker.refresh_sleep_of in supabase/migrations/."""
    try:
        body = response.json()
    except ValueError:
        return []
    if not isinstance(body, dict):
        return []
    error = body.get("error")
    if not isinstance(error, dict):
        return []
    codes: list[str] = []
    status = error.get("status")
    if isinstance(status, str) and ERROR_CODE.fullmatch(status):
        codes.append(status)
    details = error.get("details")
    if isinstance(details, list):
        for item in details:
            if isinstance(item, dict):
                reason = item.get("reason")
                if isinstance(reason, str) and ERROR_CODE.fullmatch(reason) and reason not in codes:
                    codes.append(reason)
    return codes


class AccessRefused(Exception):
    """Google no longer lets the app read this user's sleep."""


class ConsentRefused(Exception):
    """Google refused the user's consent code or gave no refresh token."""


class GoogleUnavailable(Exception):
    """Google could not be reached or did not answer cleanly."""


@dataclass
class Tokens:
    access: str
    refresh: str


@dataclass
class GoogleHealth:
    client: httpx.AsyncClient
    # None until the operator has set up the Google Cloud project (see README.md).
    client_id: str | None
    client_secret: str | None

    @property
    def is_set_up(self) -> bool:
        return bool(self.client_id and self.client_secret)

    async def exchange_code(self, code: str, redirect_uri: str) -> Tokens:
        try:
            response = await self.client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                },
            )
        except httpx.RequestError as error:
            raise GoogleUnavailable(repr(error)) from error
        if not response.is_success:
            logger.warning("Google answered %s to a consent code", response.status_code)
            raise ConsentRefused
        tokens = response.json()
        if "refresh_token" not in tokens:
            logger.warning("Google gave no refresh token for a consent code")
            raise ConsentRefused
        return Tokens(access=tokens["access_token"], refresh=tokens["refresh_token"])

    async def sleep_since(self, access_token: str, start: date) -> list[dict[str, Any]]:
        """Google's data points of all sleep that ended on or after a day."""
        query = {"pageSize": "25", "filter": f'sleep.interval.civil_end_time >= "{start}"'}
        headers = {"Authorization": f"Bearer {access_token}"}
        points: list[dict[str, Any]] = []
        while True:
            try:
                response = await self.client.get(SLEEP, params=query, headers=headers)
                if response.status_code in (401, 403):
                    codes = _error_codes(response)
                    detail = f" ({', '.join(codes)})" if codes else ""
                    logger.warning(
                        "Google refused access to sleep with %s%s", response.status_code, detail
                    )
                    raise AccessRefused
                page = response.raise_for_status().json()
            except httpx.HTTPError as error:
                raise GoogleUnavailable(repr(error)) from error
            points += page.get("dataPoints", [])
            if not page.get("nextPageToken"):
                return points
            query["pageToken"] = page["nextPageToken"]

    async def revoke(self, refresh_token: str) -> None:
        """Best effort: the app has already forgotten the token when it asks this."""
        try:
            response = await self.client.post(
                "https://oauth2.googleapis.com/revoke", data={"token": refresh_token}
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            logger.warning("Google did not revoke a token: %r", error)


def google_health(request: Request) -> GoogleHealth:
    return request.app.state.google_health


Google = Annotated[GoogleHealth, Depends(google_health)]
