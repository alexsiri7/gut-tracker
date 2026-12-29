from base64 import urlsafe_b64decode
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from limits import Checks


@dataclass
class User:
    id: str
    email: str


async def access_token(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> str:
    if credentials is None:
        raise HTTPException(401)
    return credentials.credentials


AccessToken = Annotated[str, Depends(access_token)]


class Claims(BaseModel):
    sub: str


def claimed_user(token: str) -> str | None:
    """The user id a session token states. Not verified, so it only picks an allowance."""
    try:
        payload = token.split(".")[1]
        padding = "=" * (-len(payload) % 4)
        return Claims.model_validate_json(urlsafe_b64decode(payload + padding)).sub
    except (IndexError, ValueError):
        return None


async def current_user(request: Request, token: AccessToken) -> User:
    """Ask Supabase who the caller is, so a session that signed out is refused at once."""
    supabase: httpx.AsyncClient = request.app.state.supabase
    checks: Checks = request.app.state.checks
    allowance = checks.take(claimed_user(token))
    try:
        response = await supabase.get("/auth/v1/user", headers={"Authorization": f"Bearer {token}"})
    except httpx.RequestError as error:
        raise HTTPException(503) from error
    if response.status_code in (401, 403):
        raise HTTPException(401)
    if response.status_code != 200:
        raise HTTPException(503)
    user = response.json()
    # Absent for an account without an address, such as an anonymous one.
    email = user.get("email") or ""
    # Until the address is confirmed, anyone can have signed up with it.
    confirmed = user.get("email_confirmed_at")
    if not confirmed or not is_allowed(email, request.app.state.allowed_emails):
        raise HTTPException(403)
    checks.let_in(user["id"], allowance)
    return User(id=user["id"], email=email)


def is_allowed(email: str, allowed: list[str]) -> bool:
    """Accounts are shared with other apps, so having one is not enough.

    An entry is an address, or a whole domain such as @example.com.
    """
    email = email.lower()
    return any(email == entry or (entry[0] == "@" and email.endswith(entry)) for entry in allowed)


CurrentUser = Annotated[User, Depends(current_user)]
