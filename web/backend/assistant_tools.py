"""What an approved assistant can ask for over MCP. No tool may change anything."""

from datetime import date
from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

import suspects
from database import DatabaseUnavailable, SessionRefused, call_without_user
from log_model import Log, as_log

MOST_DAYS = 366

server = MCPServer(
    "gut-tracker",
    instructions="The user's own log of food, drinks, gut symptoms, weekly measures and sleep, kept"
    " to find what may set off their IBS. It can be read but not changed.",
    # Leaves logging as the app has it.
    log_level=None,
)
READS_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def session_manager() -> StreamableHTTPSessionManager:
    """A new one for each app, since it can run only once."""
    server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        # Otherwise only requests to localhost are answered. The check is for servers that trust
        # whoever can connect. Here each request needs a token, which no web page can add by itself.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return server.session_manager


class Count(BaseModel):
    bad_days: int
    days: int


class Suspect(BaseModel):
    name: str
    with_it: Annotated[Count, Field(alias="with")]
    without_it: Annotated[Count, Field(alias="without")]
    too_few_days: bool


class Suspects(BaseModel):
    suspects: list[Suspect]


async def ask(context: Context, function: str, **options: Any) -> Any:
    """Calls a read function with the token the request came with."""
    request = context.request_context.request
    arguments = {"token": request.state.assistant_token, **options.pop("arguments", {})}
    try:
        return await call_without_user(request.app.state.supabase, function, arguments, **options)
    except (DatabaseUnavailable, SessionRefused) as error:
        raise ToolError("The log cannot be read right now. Try again later.") from error


@server.tool(annotations=READS_ONLY)
async def read_log(first_day: date, last_day: date, context: Context) -> Log:
    """Read everything the user logged from first_day to last_day, and how they slept.

    At most 366 days at a time. Times are in the user's local time where they were then.

    entries, oldest first:
    - meal: a food is "checked" by the user, or "unchecked": recognised in the photo, and perhaps
      wrong. An ingredient is "present", "unchecked", or "unconfirmed": often in such a dish, but
      nobody knows whether it was in this one, so do not treat it as eaten.
    - coffee, water: one cup or glass.
    - gut check: pain, bloating and urgency from 0 (none) to 3 (worst). stool_type is the Bristol
      type, 1 to 7. null means not rated or no bowel movement. It does not mean 0.
    - weekly measures: null means not measured.

    days, one for each day asked for:
    - symptoms: "unrated" means the user rated no symptom. It does not mean a good day.
    - sleep: the night that ended on that day. "unknown" means no data, not a short night.
    """
    count = (last_day - first_day).days + 1
    if not 1 <= count <= MOST_DAYS:
        raise ToolError(f"Ask for 1 to {MOST_DAYS} days at a time, with first_day first.")
    span = {"first_day": first_day.isoformat(), "last_day": last_day.isoformat()}
    return as_log(await ask(context, "read_log", arguments=span), first_day, last_day)


@server.tool(annotations=READS_ONLY)
async def read_suspects(context: Context) -> Suspects:
    """Read how often days were bad with and without each food, drink or short night.

    These are the counts and the order that the user sees in the app. "with" and "without" give the
    bad days among all days with and without the suspect. Only days with a rated symptom count. A day
    is bad if the user rated a symptom 2 or 3 on it or on the day after.

    too_few_days marks a suspect with too few days to compare: weak evidence, whatever its counts.
    The counts show what tends to come before bad days, not what causes them.
    """
    rows = await ask(context, "read_suspects", params=suspects.QUERY)
    return Suspects(
        suspects=[
            Suspect.model_validate(
                {
                    "name": suspect.name,
                    "with": {"bad_days": suspect.bad_days_with, "days": suspect.days_with},
                    "without": {"bad_days": suspect.bad_days_without, "days": suspect.days_without},
                    "too_few_days": suspect.too_few_days,
                }
            )
            for suspect in suspects.most_suspect_first(rows)
        ]
    )
