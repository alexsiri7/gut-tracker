from base64 import urlsafe_b64decode
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel

from database import AccessToken, Db
from limits import Checks


@dataclass
class User:
    id: str
    email: str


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


async def current_user(request: Request, token: AccessToken, db: Db) -> User:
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
    # Accounts are shared with other apps, so having one is not enough.
    if (await db.ask("POST", "rpc/caller_is_allowed", json={})).json() is not True:
        raise HTTPException(403)
    checks.let_in(user["id"], allowance)
    return User(id=user["id"], email=user["email"])


CurrentUser = Annotated[User, Depends(current_user)]
