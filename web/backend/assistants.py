"""How an AI assistant gets access to the log, and the MCP address it then reads it at.

It asks as OAuth 2.1 describes, for a public client with PKCE. The user approves it in the app, which
gives it a code to exchange for its token. What the token reaches is decided in Postgres.
"""

import json
from base64 import urlsafe_b64decode, urlsafe_b64encode
from hashlib import sha256
from typing import Annotated, Any, Self
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import APIRouter, FastAPI, Form, Request, Response
from fastapi.responses import JSONResponse
from pydantic import (
    AfterValidator,
    AnyHttpUrl,
    BaseModel,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)
from starlette.types import Receive, Scope, Send

import assistant_tools
from auth import is_allowed
from database import call_without_user
from limits import Checks

MCP_PATH = "/mcp"
RESOURCE_METADATA = f"/.well-known/oauth-protected-resource{MCP_PATH}"
MOST_REGISTRATION_BYTES = 16 * 1024
NO_STORE = {"Cache-Control": "no-store"}

# None of these addresses returns a user's data.
oauth = APIRouter()


def base64url(data: bytes) -> str:
    return urlsafe_b64encode(data).decode().rstrip("=")


def parsed_redirect(uri: str) -> AnyHttpUrl:
    """The address as a browser reads it, which urllib does not always do."""
    return AnyHttpUrl(uri)


def check_redirect(uri: str) -> str:
    """The app sends the user there with a code, so it must be a page nobody can listen in on."""
    url = parsed_redirect(uri)
    on_this_device = url.host in ("localhost", "127.0.0.1", "[::1]")
    if url.scheme != "https" and not on_this_device:
        raise ValueError("must use https, or be on the user's own device")
    if url.fragment is not None:
        raise ValueError("must have no fragment")
    return uri


RedirectUri = Annotated[str, Field(max_length=500), AfterValidator(check_redirect)]


class Client(BaseModel):
    """An assistant, as it describes itself. Anyone may, so this proves nothing about it.

    Its client id is this description, so that strangers cannot fill a table with theirs.
    """

    client_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ] = "Unnamed assistant"
    redirect_uris: Annotated[list[RedirectUri], Field(min_length=1, max_length=10)]

    @property
    def id(self) -> str:
        return base64url(self.model_dump_json().encode())

    @classmethod
    def of(cls, client_id: str) -> Self:
        padding = "=" * (-len(client_id) % 4)
        return cls.model_validate_json(urlsafe_b64decode(client_id + padding))


class AccessRequest(BaseModel):
    """What an assistant sends the user to /approve-assistant with."""

    client_id: str
    redirect_uri: str
    code_challenge: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]
    state: str | None = None

    @model_validator(mode="after")
    def check_client(self) -> Self:
        if self.redirect_uri not in self.client.redirect_uris:
            raise ValueError("the assistant did not register this redirect_uri")
        return self

    @property
    def client(self) -> Client:
        return Client.of(self.client_id)

    @property
    def returns_to(self) -> str:
        """The host that gets the code, for the user to judge."""
        return parsed_redirect(self.redirect_uri).host or ""

    @property
    def return_address(self) -> str:
        """All of the address that gets the code, for the user to judge.

        Without a user name, which can pose as the host: "https://claude.ai@evil.example".
        """
        address = urlsplit(str(parsed_redirect(self.redirect_uri)))
        return address._replace(netloc=address.netloc.rpartition("@")[2]).geturl()

    def approval(self, code: str) -> dict[str, str]:
        """The row of gut_tracker.assistants that this code can be exchanged for access with."""
        proof = provable(code, self.client_id, self.redirect_uri, self.code_challenge)
        # PostgREST takes bytes in this notation.
        code_hash = f"\\x{sha256(proof.encode()).hexdigest()}"
        return {"name": self.client.client_name, "code_hash": code_hash}

    def answer(self, code: str) -> str:
        query = {"code": code} if self.state is None else {"code": code, "state": self.state}
        # Not as the assistant wrote it: the browser would take "https:host" for a page of this app.
        address = str(parsed_redirect(self.redirect_uri))
        separator = "&" if "?" in address else "?"
        return f"{address}{separator}{urlencode(query)}"


def provable(code: str, client_id: str, redirect_uri: str, code_challenge: str) -> str:
    """Stored as the code, so that finding it also proves the rest unchanged since the approval."""
    return json.dumps([code, client_id, redirect_uri, code_challenge])


def own_address(request: Request) -> str:
    """The app's own address.

    A release knows its address; only local runs take it from the request, which a client can choose.
    """
    return request.app.state.address or str(request.base_url).rstrip("/")


@oauth.get(RESOURCE_METADATA)
async def describe_resource(request: Request, response: Response) -> dict[str, Any]:
    response.headers.update(NO_STORE)
    app = own_address(request)
    return {
        "resource": f"{app}{MCP_PATH}",
        "resource_name": "gut-tracker",
        "authorization_servers": [app],
        "bearer_methods_supported": ["header"],
    }


@oauth.get("/.well-known/oauth-authorization-server")
async def describe_authorization(request: Request, response: Response) -> dict[str, Any]:
    response.headers.update(NO_STORE)
    app = own_address(request)
    return {
        "issuer": app,
        "authorization_endpoint": f"{app}/approve-assistant",
        "token_endpoint": f"{app}/oauth/token",
        "registration_endpoint": f"{app}/oauth/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "token_endpoint_auth_methods_supported": ["none"],
        "code_challenge_methods_supported": ["S256"],
    }


def oauth_error(error: str) -> JSONResponse:
    return JSONResponse({"error": error}, 400)


@oauth.post("/oauth/register", max_body_size=MOST_REGISTRATION_BYTES)
async def register(request: Request) -> JSONResponse:
    try:
        client = Client.model_validate_json(await request.body())
    except ValidationError as error:
        about_redirects = any(e["loc"][:1] == ("redirect_uris",) for e in error.errors())
        return oauth_error("invalid_redirect_uri" if about_redirects else "invalid_client_metadata")
    registered = {
        **client.model_dump(),
        "client_id": client.id,
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code"],
        "response_types": ["code"],
    }
    return JSONResponse(registered, 201)


# Kept on the app's default limit: a client id is longer than the registration it encodes.
@oauth.post("/oauth/token")
async def exchange_code(
    request: Request,
    grant_type: Annotated[str, Form()] = "",
    code: Annotated[str, Form()] = "",
    client_id: Annotated[str, Form()] = "",
    redirect_uri: Annotated[str, Form()] = "",
    code_verifier: Annotated[str, Form()] = "",
) -> JSONResponse:
    if grant_type != "authorization_code":
        return oauth_error("unsupported_grant_type")
    code_challenge = base64url(sha256(code_verifier.encode()).digest())
    checks: Checks = request.app.state.checks
    allowance = checks.take()
    token = await call_without_user(
        request.app.state.supabase,
        "connect_assistant",
        {"code": provable(code, client_id, redirect_uri, code_challenge)},
    )
    if token is None:
        return oauth_error("invalid_grant")
    allowance.give_back()
    return JSONResponse({"access_token": token, "token_type": "Bearer"}, headers=NO_STORE)


class McpEndpoint:
    """Lets only assistants through to the tools that an allowed user approved and did not revoke."""

    def __init__(self) -> None:
        self.sessions = assistant_tools.session_manager()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope, receive)
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer":
            token = ""
        if token and await has_access(request.app, token):
            request.state.assistant_token = token
            await self.sessions.handle_request(scope, receive, send)
            return
        challenge = f'Bearer resource_metadata="{own_address(request)}{RESOURCE_METADATA}"'
        if token:
            challenge += ', error="invalid_token"'
        refusal = JSONResponse(
            {"error": "unauthorized"}, 401, headers={"WWW-Authenticate": challenge, **NO_STORE}
        )
        await refusal(scope, receive, send)


async def has_access(app: FastAPI, token: str) -> bool:
    supabase: httpx.AsyncClient = app.state.supabase
    checks: Checks = app.state.checks
    # Not the token itself, so that no list of tokens is kept.
    assistant = sha256(token.encode()).hexdigest()
    allowance = checks.take(assistant)
    owners = await call_without_user(supabase, "assistant_owner", {"token": token})
    if not any(is_allowed(owner["email"], app.state.allowed_emails) for owner in owners):
        return False
    checks.let_in(assistant, allowance)
    return True
