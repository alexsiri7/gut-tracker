from typing import Annotated, Any

import httpx
from fastapi import Depends, HTTPException, Request

from auth import AccessToken

# The Supabase projects are shared with other apps. This one's tables are here.
SCHEMA = "gut_tracker"
IN_SCHEMA = {"Accept-Profile": SCHEMA, "Content-Profile": SCHEMA}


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
        raise HTTPException(503) from error
    if response.status_code == 401:
        raise HTTPException(401)
    if not response.is_success:
        raise HTTPException(503)
    return response
