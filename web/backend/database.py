import logging
from typing import Annotated, Any

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

logger = logging.getLogger(__name__)

# The Supabase projects are shared with other apps. This one's tables are here.
SCHEMA = "gut_tracker"
IN_SCHEMA = {"Accept-Profile": SCHEMA, "Content-Profile": SCHEMA}


class DatabaseError(Exception):
    """Supabase refused the call or could not answer."""


class SessionRefused(DatabaseError):
    """Supabase refused the caller's session token."""


class DatabaseUnavailable(DatabaseError):
    """Supabase could not be reached or did not succeed."""


async def access_token(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> str:
    if credentials is None:
        raise HTTPException(401)
    return credentials.credentials


AccessToken = Annotated[str, Depends(access_token)]


class Database:
    """The tables, asked as the caller, so their policies decide what they reach."""

    def __init__(self, request: Request, token: AccessToken) -> None:
        self.supabase: httpx.AsyncClient = request.app.state.supabase
        self.headers = {"Authorization": f"Bearer {token}", **IN_SCHEMA}

    async def ask(
        self, method: str, table: str, headers: dict[str, str] | None = None, **options: Any
    ) -> httpx.Response:
        headers = {**(headers or {}), **self.headers}
        return await ask_supabase(self.supabase, method, table, headers=headers, **options)


Db = Annotated[Database, Depends()]


async def call_without_user(
    supabase: httpx.AsyncClient,
    function: str,
    arguments: dict[str, str],
    params: dict[str, str] | None = None,
) -> Any:
    """What one of the few functions answers that decide for themselves what a caller may have."""
    response = await ask_supabase(
        supabase, "POST", f"rpc/{function}", headers=IN_SCHEMA, json=arguments, params=params
    )
    return response.json()


async def ask_supabase(
    supabase: httpx.AsyncClient, method: str, path: str, **options: Any
) -> httpx.Response:
    try:
        response = await supabase.request(method, f"/rest/v1/{path}", **options)
    except httpx.RequestError as error:
        logger.warning("Supabase did not answer %s %s: %r", method, path, error)
        raise DatabaseUnavailable from error
    if response.status_code == 401:
        raise SessionRefused
    if not response.is_success:
        # Not the body or what was sent, which can hold health data or an assistant's token.
        logger.warning(
            "Supabase answered %s to %s %s: %s",
            response.status_code,
            method,
            path,
            response.headers.get("Proxy-Status"),
        )
        raise DatabaseUnavailable
    return response
