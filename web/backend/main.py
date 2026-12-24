import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from auth import CurrentUser, User, current_user

HERE = Path(__file__).parent

# Every route that returns a user's data belongs on this router.
signed_in = APIRouter(prefix="/api", dependencies=[Depends(current_user)])


@signed_in.get("/me")
async def me(user: CurrentUser) -> User:
    return user


class WebApp(StaticFiles):
    """The built frontend. Unknown pages get the app, which routes them itself."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        top = Path(path).parts[:1]
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or top in [("api",), (".well-known",), ("assets",)]:
                raise
            response = await super().get_response("index.html", scope)
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if top == ("assets",) else "no-cache"
        )
        return response


def create_app(
    static: Path = HERE / "static", transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    supabase_url = os.environ["SUPABASE_URL"]
    publishable_key = os.environ["SUPABASE_PUBLISHABLE_KEY"]
    version_file = HERE / "VERSION"
    version = version_file.read_text().strip() if version_file.exists() else "dev"

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with httpx.AsyncClient(
            base_url=supabase_url, headers={"apikey": publishable_key}, transport=transport
        ) as client:
            app.state.supabase = client
            yield

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": version}

    @app.get("/api/config")
    async def config() -> dict[str, str]:
        return {"supabaseUrl": supabase_url, "supabasePublishableKey": publishable_key}

    app.include_router(signed_in)
    # In development Vite serves the frontend and there is no build here.
    if static.is_dir():
        app.mount("/", WebApp(directory=static))
    return app
