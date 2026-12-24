from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


@dataclass
class User:
    id: str
    email: str


async def current_user(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> User:
    """Ask Supabase who the caller is, so a session that signed out is refused at once."""
    if credentials is None:
        raise HTTPException(401)
    supabase: httpx.AsyncClient = request.app.state.supabase
    try:
        response = await supabase.get(
            "/auth/v1/user", headers={"Authorization": f"Bearer {credentials.credentials}"}
        )
    except httpx.RequestError as error:
        raise HTTPException(503) from error
    if response.status_code in (401, 403):
        raise HTTPException(401)
    if response.status_code != 200:
        raise HTTPException(503)
    user = response.json()
    return User(id=user["id"], email=user["email"])


CurrentUser = Annotated[User, Depends(current_user)]
