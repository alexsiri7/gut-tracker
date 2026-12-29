"""What the app's answers tell the browser (excluding framework 413/500), so routes cannot forget."""

import httpx
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def page_policy(supabase_url: str) -> str:
    """What the app's pages may load and connect to. The session is within reach of any script."""
    supabase = httpx.URL(supabase_url)
    return "; ".join(
        [
            "default-src 'none'",
            "script-src 'self'",
            "style-src 'self'",
            # Photos are shown from memory.
            "img-src 'self' blob:",
            "manifest-src 'self'",
            f"connect-src 'self' {supabase.scheme}://{supabase.netloc.decode()}",
            "base-uri 'none'",
            "form-action 'none'",
            # Otherwise another site could put the Approve button under the user's finger.
            "frame-ancestors 'none'",
        ]
    )


class ResponseHeaders:
    def __init__(self, app: ASGIApp, supabase_url: str) -> None:
        self.app = app
        self.always = {
            "Content-Security-Policy": page_policy(supabase_url),
            "Referrer-Policy": "no-referrer",
            "Strict-Transport-Security": "max-age=31536000",
            "X-Content-Type-Options": "nosniff",
        }

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(self.always)
                headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await self.app(scope, receive, send_with_headers)
